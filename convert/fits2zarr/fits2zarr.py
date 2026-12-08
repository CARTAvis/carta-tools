#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "xradio[zarr]==1.3.1",
#   "astropy==8.0.3",
#   "dask==2026.11.0",
#   "zarr==3.4.2",
# ]
#
# [tool.uv]
# python-preference = "only-managed"
# ///

# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Convert a FITS image to an XRADIO image Zarr store (schema 0.0.3) with XRADIO's open_image and
write_image.

XRADIO writes the chunks, shards and compressor asked for. This script chooses the blocks that the
FITS file is read in. Each block holds whole rows of l, because a FITS file is row-major. Along every
other axis a block holds a whole number of output chunks (or shards), so that XRADIO does not rechunk.
XRADIO writes the frequency axis increasing, and reverses a decreasing one. The blocks then start at
the end of that axis, so that they still hold whole chunks once reversed. See README.md for the
measurements behind these choices.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import shutil
import sys
from contextlib import nullcontext
from dataclasses import dataclass
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any

VERSION = "1.1.0"
SCHEMA_VERSION = "0.0.3"

DIMS = ("time", "frequency", "polarization", "l", "m")
# l is always read in whole rows, so a read block is given along the other axes only.
READ_DIMS = ("time", "frequency", "polarization", "m")
# The order a read block grows in after the whole rows of l. The next-slowest axis comes first, so
# that a block stays one contiguous run of the file for as long as possible.
GROW = ("m", "frequency", "polarization", "time")

BLOSC_NAMES = ("zstd", "lz4", "lz4hc", "blosclz", "zlib")


def lengths_type(dims: tuple[str, ...]):
    """Returns an argparse type that reads one length for each of `dims`. 0 means the whole axis."""

    def parse(text: str) -> dict[str, int]:
        try:
            values = [int(value) for value in text.split(",")]
        except ValueError:
            values = []
        if len(values) != len(dims) or any(value < 0 for value in values):
            raise argparse.ArgumentTypeError(
                f"expected {len(dims)} lengths of 0 or more, in ({', '.join(dims)}) order, got {text!r}"
            )
        return dict(zip(dims, values))

    return parse


def read_chunks_type(text: str) -> dict[str, int] | None:
    """Reads --read-chunks: auto gives None, or else one length for each of READ_DIMS."""
    return None if text.lower() == "auto" else lengths_type(READ_DIMS)(text)


def positive(kind):
    """Returns an argparse type that reads a number above 0."""

    def parse(text: str):
        try:
            value = kind(text)
        except ValueError:
            value = 0
        if value <= 0:
            raise argparse.ArgumentTypeError(f"expected a number above 0, got {text!r}")
        return value

    return parse


def version_line() -> str:
    return f"fits2zarr {VERSION}, xradio {package_version('xradio')}"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("file", type=Path, help="Input FITS file")
    parser.add_argument(
        "--output",
        help="Output store, whose name must end in .img.zarr. A name without .zarr gets .img.zarr added. "
        "A path that ends in / or is an existing directory is a directory to write <input stem>.img.zarr "
        "into. Default: <input stem>.img.zarr next to the input.",
    )
    parser.add_argument("--overwrite", action="store_true", help="Replace the output store if it exists")
    parser.add_argument(
        "--chunks",
        type=lengths_type(DIMS),
        default="0,4,0,512,512",
        help="Chunks of the output, in (time, frequency, polarization, l, m) order, 0 for a whole axis "
        "(default: 0,4,0,512,512).",
    )
    parser.add_argument(
        "--shards",
        type=lengths_type(DIMS),
        help="Shards of the output, in the same order. Each must be a whole number of chunks. 0 is the whole "
        "axis, rounded up to whole chunks (default: not sharded).",
    )
    parser.add_argument(
        "--compressor",
        default="blosc-zstd",
        help="blosc-zstd (default, as XRADIO writes), blosc-lz4, blosc-lz4hc, blosc-blosclz, blosc-zlib, "
        "zstd or none. Blosc uses byte shuffle.",
    )
    parser.add_argument("--clevel", type=int, default=5, help="Compression level (default: 5)")
    parser.add_argument(
        "--compute-mask", "--compute_mask", action="store_true", help="Write a flag, true where a pixel is NaN"
    )
    parser.add_argument(
        "--sky-coords",
        "--sky_coords",
        action="store_true",
        help="Also write right_ascension and declination for every pixel, as XRADIO does by default. "
        "CARTA does not read them.",
    )
    parser.add_argument(
        "--read-chunks",
        "--read_chunks",
        type=read_chunks_type,
        default="auto",
        help="The blocks the FITS file is read in: auto (default), or 4 lengths in (time, frequency, "
        "polarization, m) order, 0 for a whole axis. l is always read in whole rows.",
    )
    parser.add_argument(
        "--read-block-mib",
        "--read_block_mib",
        type=positive(float),
        default=16,
        help="With --read-chunks auto, the smallest read block in MiB (default: 16). A block one output "
        "chunk (or shard) deep that is smaller grows to reach it.",
    )
    parser.add_argument("--workers", type=positive(int), help="Dask workers (default: every usable CPU)")
    parser.add_argument("--progress", action="store_true", help="Show progress")
    parser.add_argument("--dry-run", "--dry_run", action="store_true", help="Print the read blocks and stop")
    parser.add_argument("--version", action="version", version=version_line())
    return parser.parse_args(argv)


def check_header(header) -> int:
    """Checks what XRADIO does not check, and returns the bytes of one pixel."""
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
        # Without compute_mask=False, open_image reads every pixel to look for NaN.
        xds = open_image(str(source), do_sky_coords=False, compute_mask=False)
    except Exception as error:
        raise SystemExit(f"XRADIO cannot convert {source}: {error}") from error
    return {dim: xds.sizes[dim] for dim in DIMS}


def frequency_reversed(source: Path, channels: int) -> bool:
    """Returns whether XRADIO reverses the frequency axis, because the frequency decreases along it in
    the FITS file. With 2 channels this cannot be told, and the answer is False.

    XRADIO reverses the axis after it splits the file into blocks. Blocks of n - 1 and 1 channels
    therefore come out as 1 and n - 1 when the axis is reversed. Reads no pixels.
    """
    if channels < 3:
        return False
    from xradio.image import open_image

    xds = open_image(str(source), chunks={"frequency": channels - 1}, do_sky_coords=False, compute_mask=False)
    # Only the pixels are read in blocks. A beam table, for one, has a frequency axis and no blocks.
    image = next(variable for variable in xds.data_vars.values() if "frequency" in variable.chunksizes)
    return image.chunksizes["frequency"][0] == 1


def resolve(given: dict[str, int], lengths: dict[str, int]) -> dict[str, int]:
    """Replaces 0 with the whole axis, and caps each length at the length of its axis."""
    return {dim: min(value or lengths[dim], lengths[dim]) for dim, value in given.items()}


def resolve_shards(given: dict[str, int], chunks: dict[str, int], lengths: dict[str, int]) -> dict[str, int]:
    """Replaces 0 in `given` with the whole axis, rounded up to whole chunks, and refuses a shard that is
    not a whole number of chunks. A shard may be longer than its axis, as a chunk may."""
    shards = {}
    for dim, value in given.items():
        if value == 0:
            value = math.ceil(lengths[dim] / chunks[dim]) * chunks[dim]
        elif value % chunks[dim]:
            raise SystemExit(f"the shard along {dim} ({value}) is not a whole number of chunks ({chunks[dim]})")
        shards[dim] = value
    return shards


def read_chunks(
    lengths: dict[str, int],
    itemsize: int,
    written: dict[str, int],
    smallest_block_bytes: int,
    workers: int,
) -> dict[str, int]:
    """Returns the blocks to read the FITS file in, along READ_DIMS.

    `written` is the output's chunk, or its shard when it is sharded, with no 0 in it. A block is a
    whole number of them along every axis.
    """
    unit = {dim: min(written[dim], lengths[dim]) for dim in GROW}
    block = dict(unit)

    def size(candidate: dict[str, int]) -> int:
        return lengths["l"] * math.prod(candidate.values()) * itemsize

    total = lengths["l"] * math.prod(lengths[dim] for dim in GROW) * itemsize
    # Leave about two blocks for each worker, so that no worker is idle.
    wanted = min(smallest_block_bytes, total // (2 * workers))
    for dim in GROW:
        if size(block) >= wanted:
            break
        # The block holds one unit along this axis so far. Take the fewest units that reach the size.
        units = math.ceil(lengths[dim] / unit[dim])
        block[dim] = min(lengths[dim], min(units, math.ceil(wanted / size(block))) * unit[dim])
        if block[dim] < lengths[dim]:
            break
    return {dim: block[dim] for dim in READ_DIMS}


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
    if is_directory:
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
    stem = output.name[: -len(".img.zarr")] if output.name.lower().endswith(".img.zarr") else output.name
    return output.with_name(f"{stem}.partial.img.zarr")


def check_replaceable(output: Path, overwrite: bool) -> None:
    """Refuses an output that exists, unless --overwrite is given and the output is a Zarr store."""
    if not output.exists() and not output.is_symlink():
        return
    if output.is_symlink():
        raise SystemExit(f"{output} is a symbolic link, which is not replaced. Remove it first.")
    if not output.is_dir():
        raise SystemExit(f"{output} exists and is not a directory. Remove it first.")
    if not overwrite:
        raise SystemExit(f"{output} exists. Pass --overwrite to replace it.")
    if not (output / "zarr.json").exists():
        raise SystemExit(f"{output} exists and is not a Zarr store, so it is not replaced. Remove it first.")


@dataclass
class Plan:
    source: Path
    output: Path
    lengths: dict[str, int]
    itemsize: int
    chunks: dict[str, int]
    shards: dict[str, int] | None
    read: dict[str, int]
    workers: int
    compressor: Any
    reversed_frequency: bool = False

    def open_chunks(self) -> dict[str, Any]:
        """Returns the chunks to open the FITS file with, which give the read blocks once XRADIO has
        reversed a decreasing frequency axis. The short block then comes last in the store."""
        chunks: dict[str, Any] = dict(self.read)
        length, block = self.lengths["frequency"], self.read["frequency"]
        if self.reversed_frequency and length % block:
            chunks["frequency"] = (length % block,) + (block,) * (length // block)
        return chunks

    def summary(self) -> str:
        blocks = math.prod(math.ceil(self.lengths[dim] / self.read[dim]) for dim in READ_DIMS)
        block_mib = self.lengths["l"] * math.prod(self.read.values()) * self.itemsize / 2**20
        return (
            f"shape {' x '.join(f'{dim}={self.lengths[dim]}' for dim in DIMS)}; reading whole rows of l in "
            f"{', '.join(f'{dim}={self.read[dim]}' for dim in GROW)}: {blocks} blocks of {block_mib:.1f} MiB, "
            f"{self.workers} workers"
        )


def plan(args: argparse.Namespace) -> Plan:
    """Checks the arguments against the image, and chooses the read blocks. Reads no pixels."""
    from astropy.io import fits

    source = args.file
    if source.is_dir():
        raise SystemExit(f"{source} is a directory, not a FITS file")
    if not source.is_file():
        raise SystemExit(f"{source} does not exist")
    compressor = make_compressor(args.compressor.lower(), args.clevel)
    output = output_path(source, args.output)
    if not args.dry_run:
        check_replaceable(output, args.overwrite)

    lengths = image_lengths(source)
    itemsize = check_header(fits.getheader(source, 0))
    reversed_frequency = frequency_reversed(source, lengths["frequency"])
    # A chunk longer than its axis is kept as given. 0 is the whole axis.
    chunks = {dim: value or lengths[dim] for dim, value in args.chunks.items()}
    shards = None if args.shards is None else resolve_shards(args.shards, chunks, lengths)
    written = shards or chunks

    workers = args.workers or cpu_count()
    if args.read_chunks is None:
        read = read_chunks(lengths, itemsize, written, int(args.read_block_mib * 2**20), workers)
    else:
        read = resolve(args.read_chunks, lengths)
        for dim in READ_DIMS:
            # A block that is not a whole number of chunks makes XRADIO rechunk, which is slow.
            unit = min(written[dim], lengths[dim])
            if read[dim] % unit and read[dim] != lengths[dim]:
                kind = "shards" if shards else "chunks"
                raise SystemExit(f"the read block along {dim} ({read[dim]}) is not a whole number of {kind} ({unit})")
    return Plan(source, output, lengths, itemsize, chunks, shards, read, workers, compressor, reversed_frequency)


def write_store(xds, plan: Plan, overwrite: bool, progress: bool, converted_by: dict[str, str]) -> None:
    """Writes `xds` as the plan's output. The store gets its name only after its schema is checked."""
    import dask
    from dask.diagnostics import ProgressBar
    from xradio.image import write_image

    # write_image writes into a hidden .<name>.<random>.writing directory and moves it into place. A
    # killed run leaves that directory behind, so remove what an earlier run left. XRADIO cuts the
    # name to 100 characters, so a longer name could match another output's directory. It is skipped.
    partial = partial_path(plan.output)
    shutil.rmtree(partial, ignore_errors=True)
    if len(partial.name) < 100:
        for leftover in partial.parent.glob(f".{glob.escape(partial.name)}.*.writing"):
            shutil.rmtree(leftover, ignore_errors=True)

    xds.attrs["converted_by"] = converted_by
    with dask.config.set(num_workers=plan.workers), ProgressBar() if progress else nullcontext():
        [written] = write_image(
            xds,
            str(partial),
            out_format="zarr",
            chunks=plan.chunks,
            shards=plan.shards,
            compressor=plan.compressor,
        )

    attributes = json.loads((Path(written) / "zarr.json").read_text()).get("attributes", {})
    if attributes.get("schema_version") != SCHEMA_VERSION:
        raise SystemExit(
            f"{written} names schema {attributes.get('schema_version')!r}, not {SCHEMA_VERSION}; it is left there"
        )
    # Check again, because the output may have appeared while the store was written.
    try:
        check_replaceable(plan.output, overwrite)
    except SystemExit as error:
        raise SystemExit(f"{error} The new store is left at {written}.") from None
    if plan.output.exists():
        shutil.rmtree(plan.output)
    Path(written).rename(plan.output)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    the_plan = plan(args)
    print(version_line(), file=sys.stderr)
    print(the_plan.summary(), file=sys.stderr)
    if the_plan.reversed_frequency:
        print(
            "the frequency decreases along the FITS spectral axis. XRADIO writes it increasing, so channel 0 of "
            "the store is the last channel of the FITS file.",
            file=sys.stderr,
        )
    if args.dry_run:
        return

    from xradio.image import open_image

    xds = open_image(
        str(the_plan.source),
        chunks=the_plan.open_chunks(),
        compute_mask=args.compute_mask,
        do_sky_coords=args.sky_coords,
    )
    # Record what wrote the store, so that a store can be traced to the converter that made it.
    converted_by = {"tool": "fits2zarr", "version": VERSION, "xradio": package_version("xradio")}
    write_store(xds, the_plan, args.overwrite, args.progress, converted_by)
    print(f"wrote {the_plan.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
