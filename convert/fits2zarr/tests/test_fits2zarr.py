# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

import json
import os
import subprocess
import sys
from importlib.metadata import version as package_version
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


def write_fits(path: Path, data: np.ndarray, spectral: str = "FREQ", stokes_first: bool = False) -> np.ndarray:
    """Writes `data` as a FITS image with a SIN projection, in FITS order: (stokes, spectral, m, l), or
    (spectral, stokes, m, l) with `stokes_first`. A 2D `data` has only m and l."""
    hdu = fits.PrimaryHDU(data.astype(np.float32))
    h = hdu.header
    h.update({"CTYPE1": "RA---SIN", "CRPIX1": data.shape[-1] / 2, "CRVAL1": 150.0, "CDELT1": -1e-4, "CUNIT1": "deg"})
    h.update({"CTYPE2": "DEC--SIN", "CRPIX2": data.shape[-2] / 2, "CRVAL2": 2.0, "CDELT2": 1e-4, "CUNIT2": "deg"})
    spectral_axis, stokes_axis = (4, 3) if stokes_first else (3, 4)
    if data.ndim >= 3:
        n = spectral_axis
        if spectral == "FREQ":
            h.update({f"CTYPE{n}": "FREQ", f"CRPIX{n}": 1, f"CRVAL{n}": 1e9, f"CDELT{n}": 1e6, f"CUNIT{n}": "Hz"})
        else:
            h.update({f"CTYPE{n}": spectral, f"CRPIX{n}": 1, f"CRVAL{n}": 0.0, f"CDELT{n}": 1e3, f"CUNIT{n}": "m/s"})
            h["RESTFRQ"] = 1.42040575e9
        h["SPECSYS"] = "LSRK"
    if data.ndim == 4:
        n = stokes_axis
        h.update({f"CTYPE{n}": "STOKES", f"CRPIX{n}": 1, f"CRVAL{n}": 1, f"CDELT{n}": 1})
    h.update({"BUNIT": "Jy/beam", "BMAJ": 1e-3, "BMIN": 1e-3, "BPA": 0.0})
    h.update({"RADESYS": "FK5", "EQUINOX": 2000.0, "DATE-OBS": "2026-01-01T00:00:00"})
    hdu.writeto(path)
    return data.astype(np.float32)


def cube(seed: int = 0, shape=(1, 8, 48, 64)) -> np.ndarray:
    return np.random.default_rng(seed).normal(size=shape).astype(np.float32)


def run(*arguments) -> None:
    """Runs fits2zarr in this process. It raises SystemExit when it refuses."""
    fits2zarr.main([str(argument) for argument in arguments] + ["--workers", "2"])


def run_script(*arguments) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, arguments)], check=False, capture_output=True, text=True
    )


def node(store: Path, name: str = ".") -> dict:
    return json.loads((store / name / "zarr.json").read_text())


def sky(store: Path, name: str = "SKY") -> np.ndarray:
    """Returns a data variable of the store as (polarization, frequency, m, l), the order of the FITS cube."""
    from xradio.image import open_image

    return open_image(str(store))[name].transpose("time", "polarization", "frequency", "m", "l").values[0]


def refusal(*arguments) -> str:
    with pytest.raises(SystemExit) as raised:
        run(*arguments)
    return str(raised.value)


# Arguments


@pytest.mark.parametrize(
    "arguments",
    [
        ["--chunks", "a,4,0,5,5"],
        ["--chunks", "0,4,0,5"],
        ["--shards", "0,-4,0,5,5"],
        ["--read-chunks", "0,x,0,0"],
        ["--read-chunks", "0,-2,0,0"],
        ["--workers", "-3"],
        ["--workers", "0"],
        ["--read-block-mib", "0"],
    ],
)
def test_parse_args_refuses_bad_values(arguments):
    with pytest.raises(SystemExit) as raised:
        fits2zarr.parse_args(["cube.fits", *arguments])
    assert raised.value.code == 2


def test_parse_args_takes_both_spellings():
    kebab = fits2zarr.parse_args(["c.fits", "--compute-mask", "--sky-coords", "--dry-run", "--read-chunks", "AUTO"])
    snake = fits2zarr.parse_args(["c.fits", "--compute_mask", "--sky_coords", "--dry_run", "--read_chunks", "auto"])
    assert vars(kebab) == vars(snake)
    assert kebab.compute_mask and kebab.sky_coords and kebab.dry_run and kebab.read_chunks is None
    assert kebab.chunks == {"time": 0, "frequency": 4, "polarization": 0, "l": 512, "m": 512}


def test_version_prints_both_versions():
    result = run_script("--version")
    assert result.stdout.strip() == f"fits2zarr {fits2zarr.VERSION}, xradio {package_version('xradio')}"


# Planning


def test_check_header_reads_the_pixel_size():
    assert fits2zarr.check_header(header(("RA---SIN", 64), ("DEC--SIN", 48), ("FREQ", 8))) == 4
    assert fits2zarr.check_header(header(("RA---SIN", 64), ("DEC--SIN", 48), bitpix=16)) == 2


def test_check_header_refuses_what_the_read_blocks_cannot_handle():
    with pytest.raises(SystemExit, match="first FITS axis must be RA"):
        fits2zarr.check_header(header(("DEC--SIN", 4), ("RA---SIN", 4)))


def test_resolve_takes_whole_axes_and_caps_lengths():
    lengths = {"time": 1, "frequency": 8, "polarization": 1, "l": 64, "m": 48}
    given = {"time": 0, "frequency": 100, "polarization": 0, "l": 32, "m": 0}
    assert fits2zarr.resolve(given, lengths) == {"time": 1, "frequency": 8, "polarization": 1, "l": 32, "m": 48}


def test_resolve_shards_rounds_whole_axes_up_to_whole_chunks():
    lengths = {"time": 1, "frequency": 8, "polarization": 1, "l": 64, "m": 48}
    chunks = {"time": 1, "frequency": 3, "polarization": 1, "l": 32, "m": 32}
    given = {"time": 0, "frequency": 0, "polarization": 0, "l": 64, "m": 64}
    shards = fits2zarr.resolve_shards(given, chunks, lengths)
    assert shards == {"time": 1, "frequency": 9, "polarization": 1, "l": 64, "m": 64}
    with pytest.raises(SystemExit, match="shard along l \\(48\\) is not a whole number of chunks \\(32\\)"):
        fits2zarr.resolve_shards({**given, "l": 48}, chunks, lengths)


def test_read_chunks_grows_a_small_block_along_m_first():
    lengths = {"time": 1, "frequency": 256, "polarization": 1, "l": 1024, "m": 1024}
    written = {"time": 1, "frequency": 4, "polarization": 1, "l": 256, "m": 256}
    # One chunk deep is 1024 x 256 x 4 x 4 B = 4 MiB, so it grows to the whole of m (16 MiB).
    block = fits2zarr.read_chunks(lengths, 4, written, 16 * 2**20, workers=4)
    assert block == {"time": 1, "frequency": 4, "polarization": 1, "m": 1024}


def test_read_chunks_keeps_whole_shards():
    lengths = {"time": 1, "frequency": 64, "polarization": 1, "l": 512, "m": 512}
    shards = {"time": 1, "frequency": 4, "polarization": 1, "l": 512, "m": 512}
    block = fits2zarr.read_chunks(lengths, 4, shards, 2**40, workers=8)
    assert block["m"] == 512 and block["frequency"] % 4 == 0


def test_make_compressor_validates_the_name_and_level():
    assert fits2zarr.make_compressor("none", 5) is None
    assert fits2zarr.make_compressor("blosc-zstd", 5).to_dict()["configuration"]["cname"] == "zstd"
    assert fits2zarr.make_compressor("zstd", 3).level == 3
    with pytest.raises(SystemExit, match="must be one of"):
        fits2zarr.make_compressor("blosc", 5)
    with pytest.raises(SystemExit, match="0 to 9"):
        fits2zarr.make_compressor("blosc-lz4", 12)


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
        "dir.zarr/": tmp_path / "dir.zarr" / "cube.img.zarr",
    }
    for requested, expected in cases.items():
        argument = None if requested is None else str(tmp_path) + "/" + requested
        assert fits2zarr.output_path(source, argument) == expected, requested
    with pytest.raises(SystemExit, match="must end in .img.zarr.*name.img.zarr"):
        fits2zarr.output_path(source, str(tmp_path / "name.zarr"))
    assert fits2zarr.partial_path(tmp_path / "cube.img.zarr") == tmp_path / "cube.partial.img.zarr"
    assert fits2zarr.partial_path(tmp_path / "UP.IMG.ZARR") == tmp_path / "UP.partial.img.zarr"


def test_check_replaceable_replaces_only_a_zarr_store_with_overwrite(tmp_path):
    fits2zarr.check_replaceable(tmp_path / "missing.img.zarr", overwrite=False)
    (tmp_path / "file.img.zarr").write_text("")
    (tmp_path / "link.img.zarr").symlink_to(tmp_path / "elsewhere")
    (tmp_path / "plain.img.zarr").mkdir()
    (tmp_path / "store.img.zarr").mkdir()
    (tmp_path / "store.img.zarr" / "zarr.json").write_text("{}")
    with pytest.raises(SystemExit, match="not a directory"):
        fits2zarr.check_replaceable(tmp_path / "file.img.zarr", overwrite=True)
    with pytest.raises(SystemExit, match="symbolic link"):
        fits2zarr.check_replaceable(tmp_path / "link.img.zarr", overwrite=True)
    with pytest.raises(SystemExit, match="not a Zarr store"):
        fits2zarr.check_replaceable(tmp_path / "plain.img.zarr", overwrite=True)
    with pytest.raises(SystemExit, match="--overwrite"):
        fits2zarr.check_replaceable(tmp_path / "store.img.zarr", overwrite=False)
    fits2zarr.check_replaceable(tmp_path / "store.img.zarr", overwrite=True)


def test_plan_refuses_shards_that_are_not_whole_chunks(tmp_path):
    write_fits(tmp_path / "cube.fits", cube())
    # A chunk of 0 is the whole frequency axis, 8 channels, so a shard of 4 is not whole chunks.
    message = refusal(tmp_path / "cube.fits", "--chunks", "0,0,0,0,0", "--shards", "0,4,0,0,0")
    assert "shard along frequency (4) is not a whole number of chunks (8)" in message


def test_plan_refuses_read_blocks_that_are_not_whole_chunks(tmp_path):
    write_fits(tmp_path / "cube.fits", cube())
    message = refusal(tmp_path / "cube.fits", "--chunks", "0,4,0,32,16", "--read-chunks", "0,3,0,0")
    assert "read block along frequency (3)" in message


def test_plan_caps_read_blocks_and_reads_no_pixels(tmp_path, capsys):
    write_fits(tmp_path / "cube.fits", cube())
    (tmp_path / "cube.img.zarr").mkdir()  # an existing output does not stop a dry run
    run(tmp_path / "cube.fits", "--chunks", "0,4,0,32,16", "--read-chunks", "0,100,0,1000", "--dry-run")
    printed = capsys.readouterr().err
    assert "m=48, frequency=8, polarization=1, time=1: 1 blocks of 0.1 MiB" in printed
    assert not list((tmp_path / "cube.img.zarr").iterdir())


def test_plan_refuses_a_directory_as_input(tmp_path):
    assert "is a directory" in refusal(tmp_path)


def test_refuses_what_xradio_cannot_convert(tmp_path):
    write_fits(tmp_path / "galactic.fits", cube())
    with fits.open(tmp_path / "galactic.fits", mode="update") as hdul:
        hdul[0].header["CTYPE1"], hdul[0].header["CTYPE2"] = "GLON-CAR", "GLAT-CAR"
    result = run_script(tmp_path / "galactic.fits")
    assert result.returncode != 0 and "XRADIO cannot convert" in result.stderr, result.stderr
    assert "Traceback" not in result.stderr
    assert not list(tmp_path.glob("*zarr*"))


# Conversions


def test_converts_a_cube_in_the_chunks_asked_for(tmp_path):
    expected = write_fits(tmp_path / "cube.fits", cube())
    run(tmp_path / "cube.fits", "--chunks", "0,4,0,32,16")

    store = tmp_path / "cube.img.zarr"
    attributes = node(store)["attributes"]
    assert attributes["schema_version"] == fits2zarr.SCHEMA_VERSION
    assert attributes["converted_by"] == {
        "tool": "fits2zarr",
        "version": fits2zarr.VERSION,
        "xradio": package_version("xradio"),
    }
    array = node(store, "SKY")
    assert array["shape"] == [1, 8, 1, 64, 48]
    assert array["chunk_grid"]["configuration"]["chunk_shape"] == [1, 4, 1, 32, 16]
    assert not (store / "FLAG_SKY").exists()
    assert not (store / "right_ascension").exists()
    np.testing.assert_array_equal(sky(store), expected)
    assert not list(tmp_path.glob("*partial*")) and not list(tmp_path.glob(".*.writing"))


def test_writes_a_flag_and_shards_with_zstd(tmp_path):
    data = cube(1)
    data[0, 2, 10:20, 5:15] = np.nan
    write_fits(tmp_path / "cube.fits", data)
    run(
        tmp_path / "cube.fits",
        "--output",
        tmp_path / "out",
        "--chunks",
        "0,1,0,16,16",
        "--shards",
        "0,4,0,64,48",
        "--compute-mask",
        "--compressor",
        "zstd",
    )
    store = tmp_path / "out.img.zarr"
    array = node(store, "SKY")
    assert array["chunk_grid"]["configuration"]["chunk_shape"] == [1, 4, 1, 64, 48]
    sharding = array["codecs"][0]
    assert sharding["name"] == "sharding_indexed"
    assert sharding["configuration"]["chunk_shape"] == [1, 1, 1, 16, 16]
    assert "zstd" in [codec["name"] for codec in sharding["configuration"]["codecs"]]
    np.testing.assert_array_equal(sky(store, "FLAG_SKY"), np.isnan(data))


def test_keeps_shards_longer_than_the_axis(tmp_path):
    expected = write_fits(tmp_path / "cube.fits", cube(5))
    run(tmp_path / "cube.fits", "--chunks", "0,3,0,32,32", "--shards", "0,0,0,64,64")
    array = node(tmp_path / "cube.img.zarr", "SKY")
    # The shard along frequency is the whole axis, 8 channels, rounded up to 3 chunks of 3.
    assert array["chunk_grid"]["configuration"]["chunk_shape"] == [1, 9, 1, 64, 64]
    assert array["codecs"][0]["configuration"]["chunk_shape"] == [1, 3, 1, 32, 32]
    np.testing.assert_array_equal(sky(tmp_path / "cube.img.zarr"), expected)

    # Without shards, XRADIO itself cuts a chunk longer than its axis to the axis.
    run(tmp_path / "cube.fits", "--output", tmp_path / "default", "--chunks", "0,4,0,512,512")
    chunk_shape = node(tmp_path / "default.img.zarr", "SKY")["chunk_grid"]["configuration"]["chunk_shape"]
    assert chunk_shape == [1, 4, 1, 64, 48]


@pytest.mark.parametrize(
    "shape, stokes_first",
    [((48, 64), False), ((4, 8, 48, 64), False), ((8, 4, 48, 64), True)],
    ids=["2d", "4-stokes", "stokes-before-freq"],
)
def test_converts_other_layouts(tmp_path, shape, stokes_first):
    data = write_fits(tmp_path / "image.fits", cube(2, shape), stokes_first=stokes_first)
    run(tmp_path / "image.fits")
    stored = sky(tmp_path / "image.img.zarr")
    if data.ndim == 2:
        np.testing.assert_array_equal(stored[0, 0], data)
    else:
        np.testing.assert_array_equal(stored, data.transpose(1, 0, 2, 3) if stokes_first else data)


def test_converts_a_velocity_axis_with_the_frequency_increasing(tmp_path, capsys):
    # The radio velocity increases, so the frequency decreases and XRADIO reverses the channels.
    expected = write_fits(tmp_path / "vrad.fits", cube(3), spectral="VRAD")
    run(tmp_path / "vrad.fits")
    np.testing.assert_array_equal(sky(tmp_path / "vrad.img.zarr"), expected[:, ::-1])
    assert "channel 0 of the store is the last channel" in capsys.readouterr().err


def test_keeps_whole_chunks_when_the_frequency_axis_is_reversed(tmp_path, monkeypatch, capsys):
    import xradio.image

    data = cube(5, (1, 10, 48, 64))
    expected = write_fits(tmp_path / "cube.fits", data)
    with fits.open(tmp_path / "cube.fits", mode="update") as hdul:
        hdul[0].header["CDELT3"] = -1e6
    written_chunks = []
    write_image = xradio.image.write_image

    def recording_write_image(xds, *arguments, **options):
        written_chunks.append(xds["SKY"].chunksizes["frequency"])
        return write_image(xds, *arguments, **options)

    monkeypatch.setattr(xradio.image, "write_image", recording_write_image)
    run(tmp_path / "cube.fits", "--chunks", "0,4,0,0,0", "--read-chunks", "0,4,0,0")
    # Read blocks of 2, 4 and 4 channels from the FITS file come out as 4, 4 and 2 once reversed.
    assert written_chunks == [(4, 4, 2)]
    np.testing.assert_array_equal(sky(tmp_path / "cube.img.zarr"), expected[:, ::-1])
    # FITS channel i is at 1000 - i MHz. Store channel 0 is FITS channel 9.
    frequencies = xradio.image.open_image(str(tmp_path / "cube.img.zarr")).frequency.values
    np.testing.assert_allclose(frequencies, 1e9 - 1e6 * np.arange(10)[::-1])
    assert "channel 0 of the store is the last channel" in capsys.readouterr().err


@pytest.mark.parametrize("reversed_blocks", [False, True])
def test_frequency_reversed_skips_a_variable_that_is_not_read_in_blocks(monkeypatch, reversed_blocks):
    import dask.array
    import xarray
    import xradio.image

    channels = 10
    blocks = (1, channels - 1) if reversed_blocks else (channels - 1, 1)
    xds = xarray.Dataset(
        {
            "BEAM_FIT_PARAMS_SKY": (("frequency",), np.zeros(channels)),
            "SKY": (("frequency",), dask.array.zeros(channels, chunks=(blocks,))),
        }
    )
    monkeypatch.setattr(xradio.image, "open_image", lambda *arguments, **options: xds)
    assert fits2zarr.frequency_reversed(Path("unused.fits"), channels) == reversed_blocks


@pytest.mark.parametrize("step", [1e6, -1e6], ids=["increasing", "decreasing"])
def test_says_nothing_about_the_channels_of_a_two_channel_cube(tmp_path, capsys, step):
    # The blocks of 2 channels are 1 channel each either way, so the reversal cannot be told.
    data = write_fits(tmp_path / "cube.fits", cube(8, (1, 2, 48, 64)))
    with fits.open(tmp_path / "cube.fits", mode="update") as hdul:
        hdul[0].header["CDELT3"] = step
    run(tmp_path / "cube.fits")
    np.testing.assert_array_equal(sky(tmp_path / "cube.img.zarr"), data if step > 0 else data[:, ::-1])
    assert "last channel" not in capsys.readouterr().err


@pytest.mark.parametrize(
    "spectral, cards, reversed_by_xradio",
    [
        ("FREQ", {"CDELT3": 1e6}, False),
        ("FREQ", {"CDELT3": -1e6}, True),
        # XRADIO ignores the PC term of the spectral axis.
        ("FREQ", {"CDELT3": -1e6, "PC3_3": -1.0}, True),
        ("VOPT", {"CDELT3": -1e3}, False),
        ("VOPT", {"CDELT3": 1e3, "CUNIT3": "M/S"}, True),
    ],
)
def test_says_when_xradio_reverses_the_channels(tmp_path, capsys, spectral, cards, reversed_by_xradio):
    data = write_fits(tmp_path / "cube.fits", cube(6, (1, 3, 48, 64)), spectral=spectral)
    with fits.open(tmp_path / "cube.fits", mode="update") as hdul:
        hdul[0].header.update(cards)
    run(tmp_path / "cube.fits")
    assert np.array_equal(sky(tmp_path / "cube.img.zarr"), data[:, ::-1] if reversed_by_xradio else data)
    assert ("channel 0 of the store is the last channel" in capsys.readouterr().err) == reversed_by_xradio


def test_plan_does_not_ask_xradio_to_scan_the_pixels(tmp_path, monkeypatch):
    import xradio.image

    write_fits(tmp_path / "cube.fits", cube())
    options = []
    open_image = xradio.image.open_image

    def recording_open_image(*arguments, **given):
        options.append(given)
        return open_image(*arguments, **given)

    monkeypatch.setattr(xradio.image, "open_image", recording_open_image)
    run(tmp_path / "cube.fits", "--dry-run")
    assert options and all(given.get("compute_mask") is False for given in options)


def test_writes_sky_coordinates_only_when_asked(tmp_path):
    write_fits(tmp_path / "cube.fits", cube())
    run(tmp_path / "cube.fits", "--sky-coords")
    assert node(tmp_path / "cube.img.zarr", "right_ascension")["shape"] == [64, 48]
    assert node(tmp_path / "cube.img.zarr", "declination")["shape"] == [64, 48]


def test_replaces_a_store_only_with_overwrite(tmp_path):
    write_fits(tmp_path / "cube.fits", cube())
    run(tmp_path / "cube.fits")
    (tmp_path / "cube.img.zarr" / "marker").write_text("")
    assert "--overwrite" in refusal(tmp_path / "cube.fits")
    assert (tmp_path / "cube.img.zarr" / "marker").exists()

    run(tmp_path / "cube.fits", "--overwrite")
    assert not (tmp_path / "cube.img.zarr" / "marker").exists()


def test_removes_what_a_killed_run_left(tmp_path):
    write_fits(tmp_path / "cube.fits", cube())
    leftover = tmp_path / ".cube.partial.img.zarr.abc123.writing"
    leftover.mkdir()
    (tmp_path / "cube.partial.img.zarr").mkdir()
    run(tmp_path / "cube.fits")
    assert not leftover.exists() and not (tmp_path / "cube.partial.img.zarr").exists()
    assert (tmp_path / "cube.img.zarr").is_dir()


def test_removes_only_its_own_leftover_when_the_name_has_glob_characters(tmp_path):
    write_fits(tmp_path / "cube.fits", cube())
    own = tmp_path / ".c[1]x.partial.img.zarr.abc123.writing"
    other = tmp_path / ".c1x.partial.img.zarr.abc123.writing"
    own.mkdir()
    other.mkdir()
    run(tmp_path / "cube.fits", "--output", tmp_path / "c[1]x")
    assert not own.exists() and other.exists()
    assert (tmp_path / "c[1]x.img.zarr").is_dir()


def test_keeps_a_store_of_another_schema_under_its_partial_name(tmp_path, monkeypatch):
    write_fits(tmp_path / "cube.fits", cube())
    monkeypatch.setattr(fits2zarr, "SCHEMA_VERSION", "9.9.9")
    assert "not 9.9.9" in refusal(tmp_path / "cube.fits")
    assert (tmp_path / "cube.partial.img.zarr").is_dir()
    assert not (tmp_path / "cube.img.zarr").exists()


# Read through carta-zarr, as carta-backend would


@needs_bench
@pytest.mark.parametrize("flag", [False, True], ids=["no-flag", "flag"])
def test_carta_zarr_reads_the_pixels(tmp_path, flag):
    data = cube(4)
    data[0, 3, 0:5, 0:5] = np.nan
    expected = write_fits(tmp_path / "cube.fits", data)
    run(tmp_path / "cube.fits", "--chunks", "0,2,0,32,16", *(["--compute-mask"] if flag else []))
    store = str(tmp_path / "cube.img.zarr")

    probe = json.loads(subprocess.run([BENCH, "probe", store], capture_output=True, text=True, check=True).stdout)
    assert probe["ok"] and probe["schema"]["version"] == fits2zarr.SCHEMA_VERSION
    assert probe["image"]["has_pixel_mask"] == flag

    pixels = subprocess.run([BENCH, "pixels", store, "--channels", "0:8"], capture_output=True, check=True).stdout
    # carta-zarr-bench writes polarization, frequency, m, l.
    stored = np.frombuffer(pixels, dtype=np.float32).reshape(1, 8, 48, 64)
    np.testing.assert_array_equal(stored, expected)


@needs_bench
def test_carta_zarr_reads_a_reversed_cube(tmp_path):
    data = cube(9, (1, 10, 48, 64))
    data[0, 2, 0:5, 0:5] = np.nan
    expected = write_fits(tmp_path / "cube.fits", data)
    with fits.open(tmp_path / "cube.fits", mode="update") as hdul:
        hdul[0].header["CDELT3"] = -1e6
    run(tmp_path / "cube.fits", "--chunks", "0,4,0,32,16", "--compute-mask")
    store = str(tmp_path / "cube.img.zarr")

    probe = json.loads(subprocess.run([BENCH, "probe", store], capture_output=True, text=True, check=True).stdout)
    assert probe["ok"] and probe["image"]["has_pixel_mask"] and not probe["image"]["diagnostics"]
    pixels = subprocess.run([BENCH, "pixels", store, "--channels", "0:10"], capture_output=True, check=True).stdout
    stored = np.frombuffer(pixels, dtype=np.float32).reshape(1, 10, 48, 64)
    np.testing.assert_array_equal(stored, expected[:, ::-1])
