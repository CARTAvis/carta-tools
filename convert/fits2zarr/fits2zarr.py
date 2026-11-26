#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "xradio[zarr]==1.3.0",
#   "astropy",
#   "dask",
#   "zarr",
# ]
#
# [tool.uv]
# python-preference = "only-managed"
# ///

# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Convert a FITS image to an XRADIO image Zarr store (schema 0.0.2) with XRADIO's open_image and
write_image.

XRADIO writes the chunks, shards and compressor asked for. This script chooses the blocks that the
FITS file is read in. Each block holds whole rows of l, because a FITS file is row-major. Along every
other axis a block holds a whole number of output chunks (or shards), so that nothing is rechunked.
See README.md for the measurements behind these choices.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
from contextlib import nullcontext
from importlib.metadata import version as package_version
from pathlib import Path

VERSION = "1.0.0"
SCHEMA_VERSION = "0.0.2"

DIMS = ("time", "frequency", "polarization", "l", "m")
# The order a read block grows in after the whole rows of l. The next-slowest axis comes first, so
# that a block stays one contiguous run of the file for as long as possible.
GROW = ("m", "frequency", "polarization", "time")

BLOSC_NAMES = ("zstd", "lz4", "lz4hc", "blosclz", "zlib")


def parse_lengths(text: str | None) -> dict[str, int | None] | None:
    if text is None:
        return None
    values = [int(value) for value in text.split(",")]
    if len(values) != len(DIMS):
        raise SystemExit(f"expected {len(DIMS)} lengths in (time, frequency, polarization, l, m) order, got {text!r}")
    if any(value < 0 for value in values):
        raise SystemExit(f"lengths cannot be negative: {text!r}")
    return {dim: value or None for dim, value in zip(DIMS, values)}


def check_header(header) -> int:
    """Checks what XRADIO does not check, and returns the bytes of one pixel."""
    if header.get("NAXIS", 0) < 2:
        raise SystemExit("the primary HDU holds no image; an image in an extension is not supported")
    # The read blocks hold whole rows of the first FITS axis, so that axis must be l.
    if not str(header.get("CTYPE1", "")).upper().startswith("RA"):
        raise SystemExit(f"the first FITS axis must be RA, not {header.get('CTYPE1')!r}")
    return abs(header["BITPIX"]) // 8


def image_lengths(source: Path) -> dict[str, int]:
    """Returns the length of each dimension, from XRADIO itself.

    open_image reads no pixels here. It refuses what XRADIO cannot convert, such as an unsupported axis.
    """
    from xradio.image import open_image

    try:
        xds = open_image(str(source), do_sky_coords=False)
    except Exception as error:
        raise SystemExit(f"XRADIO cannot convert {source}: {error}") from error
    return {dim: xds.sizes[dim] for dim in DIMS}


def read_chunks(
    lengths: dict[str, int],
    itemsize: int,
    chunks: dict[str, int | None],
    shards: dict[str, int | None] | None,
    smallest_block_bytes: int,
    workers: int,
) -> dict[str, int]:
    """Returns the dask chunks to read the FITS file in, as open_image takes them.

    l is left out, so that every block holds whole rows. Every other axis is a whole number of output
    chunks, or of shards when the output is sharded.
    """
    written = shards if shards is not None else chunks
    unit = {dim: min(written.get(dim) or lengths[dim], lengths[dim]) for dim in GROW}
    block = dict(unit)

    def size(candidate: dict[str, int]) -> int:
        return lengths["l"] * math.prod(candidate.values()) * itemsize

    total = lengths["l"] * math.prod(lengths[dim] for dim in GROW) * itemsize
    # Leave at least two blocks for each worker, so that no worker is idle.
    wanted = min(smallest_block_bytes, total // (2 * workers))
    for dim in GROW:
        if size(block) >= wanted:
            break
        # The block holds one unit along this axis so far. Take the fewest units that reach the size.
        units = math.ceil(lengths[dim] / unit[dim])
        block[dim] = min(lengths[dim], min(units, math.ceil(wanted / size(block))) * unit[dim])
        if block[dim] < lengths[dim]:
            break
    return block


def make_compressor(name: str, level: int):
    from zarr.codecs import BloscCodec, ZstdCodec

    if name == "none":
        return None
    if name == "zstd":
        if not 1 <= level <= 22:
            raise SystemExit(f"--clevel for zstd must be 1 to 22, got {level}")
        return ZstdCodec(level=level)
    cname = name.removeprefix("blosc-")
    if not name.startswith("blosc-") or cname not in BLOSC_NAMES:
        choices = ", ".join(["none", "zstd"] + [f"blosc-{blosc}" for blosc in BLOSC_NAMES])
        raise SystemExit(f"--compressor must be one of {choices}, got {name!r}")
    if not 0 <= level <= 9:
        raise SystemExit(f"--clevel for blosc must be 0 to 9, got {level}")
    return BloscCodec(cname=cname, clevel=level, shuffle="shuffle", blocksize=0)


def cpu_count() -> int:
    # Count only the CPUs this process may run on. A batch job or a container often gets fewer than
    # the machine has.
    if hasattr(os, "process_cpu_count"):
        return os.process_cpu_count() or 1
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0)) or 1
    return os.cpu_count() or 1


def output_path(source: Path, requested: str | None) -> Path:
    """Returns the store to write. Its name always ends in .img.zarr, as XRADIO names an image store.

    A path that ends in a slash, or an existing directory that is not a Zarr store, is a directory to
    write <input stem>.img.zarr into. A name without .zarr gets .img.zarr added. A name that ends in
    .zarr but not .img.zarr is refused.
    """
    if requested is None:
        return source.with_name(f"{source.stem}.img.zarr").absolute()
    output = Path(requested)
    name = output.name.lower()
    is_directory = requested.endswith(("/", os.sep)) or (output.is_dir() and not (output / "zarr.json").exists())
    if is_directory and not name.endswith(".zarr"):
        return (output / f"{source.stem}.img.zarr").absolute()
    if name.endswith(".img.zarr"):
        return output.absolute()
    if name.endswith(".zarr"):
        raise SystemExit(
            f"--output must end in .img.zarr, as XRADIO names an image store: {output.name[: -len('.zarr')]}.img.zarr"
        )
    return output.with_name(f"{output.name}.img.zarr").absolute()


def partial_path(output: Path) -> Path:
    """Returns where the store is written before it is renamed."""
    return output.with_name(output.name.removesuffix(".img.zarr") + ".partial.img.zarr")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("file", nargs="?", help="Input FITS file")
    parser.add_argument(
        "--output",
        help="Output Zarr. A path that does not end in .zarr is a directory to write <input stem>.zarr into. "
        "Default: the input's name with a .zarr suffix.",
    )
    parser.add_argument("--overwrite", action="store_true", help="Replace the output if it exists")
    parser.add_argument(
        "--chunks",
        default="0,4,0,512,512",
        help="Chunks of the output, in (time, frequency, polarization, l, m) order, 0 for a whole axis "
        "(default: 0,4,0,512,512).",
    )
    parser.add_argument(
        "--shards",
        help="Shards of the output, in the same order, 0 for a whole axis. Each must be a whole number of "
        "chunks (default: not sharded).",
    )
    parser.add_argument(
        "--compressor",
        default="blosc-zstd",
        help="blosc-zstd (default, as XRADIO writes), blosc-lz4, blosc-lz4hc, blosc-blosclz, blosc-zlib, "
        "zstd or none. Blosc uses byte shuffle.",
    )
    parser.add_argument("--clevel", type=int, default=5, help="Compression level (default: 5)")
    parser.add_argument("--compute_mask", action="store_true", help="Write a flag, true where a pixel is NaN")
    parser.add_argument(
        "--sky_coords",
        action="store_true",
        help="Also write right_ascension and declination for every pixel, as XRADIO does by default. "
        "CARTA does not read them.",
    )
    parser.add_argument(
        "--read_chunks",
        default="auto",
        help="The blocks the FITS file is read in: auto (default), or (time, frequency, polarization, m) "
        "lengths, 0 for a whole axis. l is always read in whole rows.",
    )
    parser.add_argument(
        "--read_block_mib",
        type=float,
        default=16,
        help="With --read_chunks auto, the smallest read block in MiB (default: 16). A block one output "
        "chunk (or shard) deep that is smaller grows to reach it.",
    )
    parser.add_argument("--workers", type=int, default=None, help="Dask workers (default: every usable CPU)")
    parser.add_argument("--progress", action="store_true", help="Show progress")
    parser.add_argument("--dry_run", action="store_true", help="Print the read chunks and stop")
    parser.add_argument("--version", action="store_true", help="Print the versions of fits2zarr and XRADIO")
    args = parser.parse_args()

    if args.version:
        print(f"fits2zarr {VERSION}, xradio {package_version('xradio')}")
        return
    if args.file is None:
        parser.error("the following arguments are required: file")

    from astropy.io import fits

    source = Path(args.file)
    if not source.is_file():
        raise SystemExit(f"{source} does not exist")
    chunks = parse_lengths(args.chunks)
    shards = parse_lengths(args.shards)
    if shards is not None:
        for dim in DIMS:
            if chunks[dim] and shards[dim] and shards[dim] % chunks[dim]:
                raise SystemExit(f"shard {shards[dim]} along {dim} is not a whole number of chunks {chunks[dim]}")
    compressor = make_compressor(args.compressor.lower(), args.clevel)

    output = output_path(source, args.output)
    if output.exists() and not args.overwrite:
        raise SystemExit(f"{output} exists. Pass --overwrite to replace it.")

    workers = args.workers or cpu_count()
    lengths = image_lengths(source)
    itemsize = check_header(fits.getheader(source, 0))
    if args.read_chunks == "auto":
        read = read_chunks(lengths, itemsize, chunks, shards, int(args.read_block_mib * 2**20), workers)
    else:
        values = [int(value) for value in args.read_chunks.split(",")]
        if len(values) != 4:
            raise SystemExit("--read_chunks takes (time, frequency, polarization, m) lengths")
        read = {dim: value or lengths[dim] for dim, value in zip(("time", "frequency", "polarization", "m"), values)}
    blocks = math.prod(math.ceil(lengths[dim] / read[dim]) for dim in read)
    block_mib = lengths["l"] * math.prod(read.values()) * itemsize / 2**20
    print(f"fits2zarr {VERSION}, xradio {package_version('xradio')}", file=sys.stderr)
    print(
        f"shape {' x '.join(f'{dim}={lengths[dim]}' for dim in DIMS)}; reading whole rows of l in "
        f"{', '.join(f'{dim}={read[dim]}' for dim in GROW)}: {blocks} blocks of {block_mib:.1f} MiB, "
        f"{workers} workers",
        file=sys.stderr,
    )
    if args.dry_run:
        return

    import dask
    from dask.diagnostics import ProgressBar
    from xradio.image import open_image, write_image

    # write_image names a store *.img.zarr. Write it under a partial name, so that a run that stops
    # leaves no store under the final name, and move it there when it is complete.
    partial = partial_path(output)
    shutil.rmtree(partial, ignore_errors=True)
    xds = open_image(str(source), chunks=read, compute_mask=args.compute_mask, do_sky_coords=args.sky_coords)
    # Record what wrote the store, so that a store can be traced to the converter that made it.
    xds.attrs["converted_by"] = {"tool": "fits2zarr", "version": VERSION, "xradio": package_version("xradio")}
    with dask.config.set(num_workers=workers), ProgressBar() if args.progress else nullcontext():
        [written] = write_image(
            xds,
            str(partial),
            out_format="zarr",
            chunks={dim: chunks[dim] or -1 for dim in DIMS},
            shards=None if shards is None else {dim: shards[dim] or -1 for dim in DIMS},
            compressor=compressor,
        )

    attributes = json.loads((Path(written) / "zarr.json").read_text()).get("attributes", {})
    if attributes.get("schema_version") != SCHEMA_VERSION:
        raise SystemExit(
            f"{written} names schema {attributes.get('schema_version')!r}, not {SCHEMA_VERSION}; it is left there"
        )
    if output.exists():
        shutil.rmtree(output)
    Path(written).rename(output)
    print(f"wrote {output}", file=sys.stderr)


if __name__ == "__main__":
    main()
