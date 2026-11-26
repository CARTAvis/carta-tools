# fits2zarr

Converts a FITS image to an [XRADIO](https://github.com/casangi/xradio) image Zarr store, which
CARTA reads through [carta-zarr](https://github.com/CARTAvis/carta-zarr). XRADIO's own `open_image`
and `write_image` do the conversion. This script chooses how the FITS file is read, so that large
cubes convert quickly.

## Usage

You need [uv](https://docs.astral.sh/uv/). It installs Python and the pinned packages on the first run.

```bash
uv run fits2zarr.py cube.fits
```

This writes `cube.zarr` next to `cube.fits`, in chunks of 512 × 512 pixels and 4 channels.

```bash
uv run fits2zarr.py cube.fits --output /data/zarr/ --chunks 0,16,0,256,256 --compute_mask
```

| Option | Meaning |
|---|---|
| `--output PATH` | The output store. A path that does not end in `.zarr` is a directory. |
| `--overwrite` | Replace the output if it exists. Without it, an existing output is an error. |
| `--chunks T,F,P,L,M` | Chunk lengths along time, frequency, polarization, l and m. 0 is the whole axis. Default `0,4,0,512,512`. |
| `--shards T,F,P,L,M` | Shard lengths, each a whole number of chunks. Default: not sharded. |
| `--compressor NAME` | `blosc-zstd` (default, as XRADIO writes), `blosc-lz4`, `blosc-lz4hc`, `blosc-blosclz`, `blosc-zlib`, `zstd` or `none`. |
| `--clevel N` | Compression level. 0–9 for blosc, 1–22 for zstd. Default 5. |
| `--compute_mask` | Write a flag that is true where a pixel is NaN. |
| `--sky_coords` | Also write `right_ascension` and `declination` for every pixel. See below. |
| `--read_chunks auto` or `T,F,P,M` | How the FITS file is read. See below. |
| `--read_block_mib N` | With `--read_chunks auto`, the smallest read block. Default 16 MiB. |
| `--workers N` | Dask workers. Default: every CPU the process may use. |
| `--progress` | Show a progress bar. |
| `--dry_run` | Print the read blocks and stop. |
| `--version` | Print the versions of fits2zarr and XRADIO. |

The store records the converter that wrote it, in the `converted_by` attribute of its top-level
`zarr.json`:

```json
"converted_by": {"tool": "fits2zarr", "version": "1.0.0", "xradio": "1.3.0"}
```

XRADIO and carta-zarr ignore this attribute.

The store is written as `<output>.partial.img.zarr` and renamed when it is complete. A run that
stops leaves the partial store, not a store under the final name.

### What it converts

- The image must be in the primary HDU. The first axis must be the celestial longitude (RA, GLON, …).
- Other axes: the latitude, one spectral axis (FREQ, VRAD, VOPT, WAVE, …) and STOKES.
- Anything else is refused with a message, instead of being converted wrongly.

### Sky coordinates

By default XRADIO writes `right_ascension` and `declination` for every pixel, as two float64 arrays
the size of the image. fits2zarr does not write them unless `--sky_coords` is given, because CARTA
does not read them: carta-zarr takes the sky coordinates from the image's coordinate system.

Uncompressed, the two arrays are 16 bytes a pixel, against 4 for a float32 image. When listing a
store takes too long to measure, CARTA shows its uncompressed size, marked with `~`, so a store with
them looks five times larger than it is.

## How the FITS file is read

With `--read_chunks auto`, each read block:

- holds whole rows of l. A FITS file is row-major, so a narrower block reads the file in short
  strided pieces.
- holds a whole number of output chunks (or shards) along every other axis, so that `write_image`
  does not rechunk.
- is one chunk (or shard) deep, unless that is smaller than `--read_block_mib`. Then it grows along
  m, then frequency, polarization and time, but leaves at least two blocks for each worker.

Measured on one machine (Intel i7-14700F, 28 threads, local NVMe, warm page cache):

| Cube | Choice | Time | Memory |
|---|---|---|---|
| 7763 × 4742 × 256 | whole-row blocks vs chunk-sized blocks (read only) | 3.3 s vs 42 s | – |
| 512 × 512 × 30000 into 512 × 512 × 1 chunks | 16 planes a block vs 1 plane a block | 97 s vs 110 s | – |
| 7763 × 4742 × 256 | 256 MiB blocks vs 121 MiB blocks | 49 s vs 51 s | 10 GB vs 6.5 GB |
| 512 × 512 × 30000 | 256 MiB blocks vs 16 MiB blocks | 53 s vs 48 s | 11.7 GB vs 2.5 GB |

Blocks larger than about 16 MiB gain nothing, because writing is limited by compression.

## Compatibility

| fits2zarr | XRADIO | Schema written | carta-zarr that reads it |
|---|---|---|---|
| 1.0.0 | 1.3.0 | 0.0.2 | 0.2.0 and later; CI reads it with 0.4.0 |

fits2zarr checks that the store names schema 0.0.2 before it renames it.

## Tests

```bash
tests/run.sh
```

The tests use the versions in `fits2zarr.py.lock`. Set `CARTA_ZARR_BENCH` to a `carta-zarr-bench`
executable, from a carta-zarr build with `-DCARTA_ZARR_BUILD_BENCH=ON`, to also read the output
through carta-zarr.

## Changes

### 1.0.0

First release, from the converter used for the carta-zarr benchmarks. Changes from that script:

- `--compressor` takes `blosc-<name>`, `zstd` or `none`. `--codec` is gone.
- An existing output is replaced only with `--overwrite`.
- Unsupported FITS layouts are refused instead of converted wrongly.
- The store is checked for schema 0.0.2.
- The store records the fits2zarr and XRADIO versions in `converted_by`, and each run prints them.
- `right_ascension` and `declination` are written only with `--sky_coords`.
- `--workers` defaults to the CPUs the process may use, not every CPU of the machine.
