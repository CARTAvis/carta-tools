# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "fits2zarr.py"
sys.path.insert(0, str(SCRIPT.parent))

import fits2zarr

# carta-zarr-bench from a carta-zarr build with -DCARTA_ZARR_BUILD_BENCH=ON. The tests that read the
# output through carta-zarr are skipped without it.
BENCH = os.environ.get("CARTA_ZARR_BENCH")
needs_bench = pytest.mark.skipif(not BENCH, reason="CARTA_ZARR_BENCH is not set")


def header(*axes: tuple[str, int], bitpix: int = -32) -> fits.Header:
    result = fits.Header()
    result["BITPIX"] = bitpix
    result["NAXIS"] = len(axes)
    for index, (ctype, length) in enumerate(axes, start=1):
        result[f"NAXIS{index}"] = length
        result[f"CTYPE{index}"] = ctype
    return result


def write_fits(path: Path, data: np.ndarray, spectral: str = "FREQ") -> np.ndarray:
    """Writes `data`, in FITS order (stokes, spectral, m, l), as a FITS image with a SIN projection.
    A 2D `data` has only m and l."""
    hdu = fits.PrimaryHDU(data.astype(np.float32))
    h = hdu.header
    h.update({"CTYPE1": "RA---SIN", "CRPIX1": data.shape[-1] / 2, "CRVAL1": 150.0, "CDELT1": -1e-4, "CUNIT1": "deg"})
    h.update({"CTYPE2": "DEC--SIN", "CRPIX2": data.shape[-2] / 2, "CRVAL2": 2.0, "CDELT2": 1e-4, "CUNIT2": "deg"})
    if data.ndim >= 3:
        if spectral == "FREQ":
            h.update({"CTYPE3": "FREQ", "CRPIX3": 1, "CRVAL3": 1e9, "CDELT3": 1e6, "CUNIT3": "Hz"})
        else:
            h.update({"CTYPE3": spectral, "CRPIX3": 1, "CRVAL3": 0.0, "CDELT3": 1e3, "CUNIT3": "m/s"})
            h["RESTFRQ"] = 1.42040575e9
        h["SPECSYS"] = "LSRK"
    if data.ndim == 4:
        h.update({"CTYPE4": "STOKES", "CRPIX4": 1, "CRVAL4": 1, "CDELT4": 1})
    h.update({"BUNIT": "Jy/beam", "BMAJ": 1e-3, "BMIN": 1e-3, "BPA": 0.0})
    h.update({"RADESYS": "FK5", "EQUINOX": 2000.0, "DATE-OBS": "2026-01-01T00:00:00"})
    hdu.writeto(path)
    return data.astype(np.float32)


def convert(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), *arguments], check=False, capture_output=True, text=True)


def node(store: Path, name: str) -> dict:
    return json.loads((store / name / "zarr.json").read_text())


def cube(seed: int = 0, shape=(1, 8, 48, 64)) -> np.ndarray:
    return np.random.default_rng(seed).normal(size=shape).astype(np.float32)


# Unit tests


def test_check_header_reads_the_pixel_size():
    assert fits2zarr.check_header(header(("RA---SIN", 64), ("DEC--SIN", 48), ("FREQ", 8))) == 4
    assert fits2zarr.check_header(header(("RA---SIN", 64), ("DEC--SIN", 48), bitpix=16)) == 2


def test_check_header_refuses_what_the_read_blocks_cannot_handle():
    with pytest.raises(SystemExit, match="first FITS axis must be RA"):
        fits2zarr.check_header(header(("DEC--SIN", 4), ("RA---SIN", 4)))
    with pytest.raises(SystemExit, match="extension"):
        fits2zarr.check_header(header())


def test_output_path_always_ends_in_img_zarr(tmp_path):
    source = tmp_path / "cube.fits"
    (tmp_path / "existing").mkdir()
    cases = {
        None: tmp_path / "cube.img.zarr",
        "my_zarr": tmp_path / "my_zarr.img.zarr",
        "name.IMG.ZARR": tmp_path / "name.IMG.ZARR",
        "name.img.zarr": tmp_path / "name.img.zarr",
        "out/": tmp_path / "out" / "cube.img.zarr",
        "existing": tmp_path / "existing" / "cube.img.zarr",
    }
    for requested, expected in cases.items():
        argument = None if requested is None else str(tmp_path) + "/" + requested
        assert fits2zarr.output_path(source, argument) == expected, requested
    with pytest.raises(SystemExit, match="must end in .img.zarr.*name.img.zarr"):
        fits2zarr.output_path(source, str(tmp_path / "name.zarr"))
    assert fits2zarr.partial_path(tmp_path / "cube.img.zarr") == tmp_path / "cube.partial.img.zarr"


def test_read_chunks_grows_a_small_block_along_m_first():
    lengths = {"time": 1, "frequency": 256, "polarization": 1, "l": 1024, "m": 1024}
    chunks = fits2zarr.parse_lengths("0,4,0,256,256")
    # One chunk deep is 1024 x 256 x 4 x 4 B = 4 MiB, so it grows to the whole of m (16 MiB).
    block = fits2zarr.read_chunks(lengths, 4, chunks, None, 16 * 2**20, workers=4)
    assert block == {"m": 1024, "frequency": 4, "polarization": 1, "time": 1}


def test_read_chunks_keeps_whole_shards_and_two_blocks_per_worker():
    lengths = {"time": 1, "frequency": 64, "polarization": 1, "l": 512, "m": 512}
    chunks = fits2zarr.parse_lengths("0,1,0,128,128")
    shards = fits2zarr.parse_lengths("0,4,0,512,512")
    block = fits2zarr.read_chunks(lengths, 4, chunks, shards, 2**40, workers=8)
    assert block["m"] == 512 and block["frequency"] % 4 == 0
    blocks = lengths["frequency"] // block["frequency"]
    assert blocks >= 2 * 8 or block["frequency"] == 4


def test_make_compressor_validates_the_name_and_level():
    assert fits2zarr.make_compressor("none", 5) is None
    assert fits2zarr.make_compressor("blosc-zstd", 5).to_dict()["configuration"]["cname"] == "zstd"
    assert fits2zarr.make_compressor("zstd", 3).level == 3
    with pytest.raises(SystemExit, match="must be one of"):
        fits2zarr.make_compressor("blosc", 5)
    with pytest.raises(SystemExit, match="0 to 9"):
        fits2zarr.make_compressor("blosc-lz4", 12)


# Conversions


def test_converts_a_cube_with_the_chunks_asked_for(tmp_path):
    expected = write_fits(tmp_path / "cube.fits", cube())
    result = convert(str(tmp_path / "cube.fits"), "--chunks", "0,4,0,32,16", "--workers", "2")
    assert result.returncode == 0, result.stderr

    store = tmp_path / "cube.img.zarr"
    root = node(store, ".")
    assert root["attributes"]["schema_version"] == "0.0.2"
    assert root["attributes"]["converted_by"] == {"tool": "fits2zarr", "version": fits2zarr.VERSION, "xradio": "1.3.0"}
    sky = node(store, "SKY")
    assert sky["shape"] == [1, 8, 1, 64, 48]
    assert not (store / "FLAG_SKY").exists()
    assert not (store / "right_ascension").exists()

    from xradio.image import open_image

    xds = open_image(str(store))
    stored = xds["SKY"].transpose("time", "polarization", "frequency", "m", "l").values[0]
    np.testing.assert_array_equal(stored, expected)


def test_writes_a_flag_and_shards(tmp_path):
    data = cube(1)
    data[0, 2, 10:20, 5:15] = np.nan
    write_fits(tmp_path / "cube.fits", data)
    result = convert(
        str(tmp_path / "cube.fits"),
        "--output",
        str(tmp_path / "out"),
        "--chunks",
        "0,1,0,16,16",
        "--shards",
        "0,4,0,64,48",
        "--compute_mask",
        "--compressor",
        "zstd",
    )
    assert result.returncode == 0, result.stderr
    store = tmp_path / "out.img.zarr"
    assert (store / "FLAG_SKY").exists()
    codecs = node(store, "SKY")["codecs"]
    assert codecs[0]["name"] == "sharding_indexed"


@pytest.mark.parametrize("shape", [(48, 64), (1, 8, 48, 64)], ids=["2d", "4d-one-stokes"])
def test_converts_other_shapes(tmp_path, shape):
    write_fits(tmp_path / "image.fits", cube(2, shape))
    result = convert(str(tmp_path / "image.fits"), "--workers", "2")
    assert result.returncode == 0, result.stderr
    assert node(tmp_path / "image.img.zarr", ".")["attributes"]["schema_version"] == "0.0.2"


def test_converts_a_velocity_axis(tmp_path):
    write_fits(tmp_path / "vrad.fits", cube(3), spectral="VRAD")
    result = convert(str(tmp_path / "vrad.fits"), "--workers", "2")
    assert result.returncode == 0, result.stderr


def test_writes_sky_coordinates_only_when_asked(tmp_path):
    write_fits(tmp_path / "cube.fits", cube())
    result = convert(str(tmp_path / "cube.fits"), "--sky_coords", "--workers", "2")
    assert result.returncode == 0, result.stderr
    assert node(tmp_path / "cube.img.zarr", "right_ascension")["shape"] == [64, 48]
    assert node(tmp_path / "cube.img.zarr", "declination")["shape"] == [64, 48]


def test_refuses_what_xradio_cannot_convert(tmp_path):
    write_fits(tmp_path / "galactic.fits", cube())
    with fits.open(tmp_path / "galactic.fits", mode="update") as hdul:
        hdul[0].header["CTYPE1"], hdul[0].header["CTYPE2"] = "GLON-CAR", "GLAT-CAR"
    result = convert(str(tmp_path / "galactic.fits"))
    assert result.returncode != 0 and "XRADIO cannot convert" in result.stderr, result.stderr
    assert "Traceback" not in result.stderr
    assert not list(tmp_path.glob("*zarr*"))


def test_refuses_to_replace_an_output_without_overwrite(tmp_path):
    write_fits(tmp_path / "cube.fits", cube())
    (tmp_path / "cube.img.zarr").mkdir()
    (tmp_path / "cube.img.zarr" / "keep").write_text("")
    result = convert(str(tmp_path / "cube.fits"))
    assert result.returncode != 0 and "--overwrite" in result.stderr
    assert (tmp_path / "cube.img.zarr" / "keep").exists()

    result = convert(str(tmp_path / "cube.fits"), "--overwrite", "--workers", "2")
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "cube.img.zarr" / "keep").exists()
    assert not list(tmp_path.glob("*.partial*"))


# Read through carta-zarr, as carta-backend would


@needs_bench
@pytest.mark.parametrize("flag", [False, True], ids=["no-flag", "flag"])
def test_carta_zarr_reads_the_pixels(tmp_path, flag):
    data = cube(4)
    data[0, 3, 0:5, 0:5] = np.nan
    expected = write_fits(tmp_path / "cube.fits", data)
    arguments = [str(tmp_path / "cube.fits"), "--chunks", "0,2,0,32,16", "--workers", "2"]
    result = convert(*arguments, *(["--compute_mask"] if flag else []))
    assert result.returncode == 0, result.stderr
    store = str(tmp_path / "cube.img.zarr")

    probe = json.loads(subprocess.run([BENCH, "probe", store], capture_output=True, text=True, check=True).stdout)
    assert probe["ok"] and probe["schema"]["version"] == "0.0.2"
    assert probe["image"]["has_pixel_mask"] == flag

    pixels = subprocess.run([BENCH, "pixels", store, "--channels", "0:8"], capture_output=True, check=True).stdout
    # carta-zarr-bench writes polarization, frequency, m, l.
    stored = np.frombuffer(pixels, dtype=np.float32).reshape(1, 8, 48, 64)
    np.testing.assert_array_equal(stored, expected)
