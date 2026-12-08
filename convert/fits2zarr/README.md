# fits2zarr

Converts a FITS image to an [XRADIO](https://github.com/casangi/xradio) image Zarr store, which
CARTA reads through [carta-zarr](https://github.com/CARTAvis/carta-zarr). XRADIO's own `open_image`
and `write_image` do the conversion. This script chooses how the FITS file is read, so that large
cubes convert quickly.

## Usage

You need [uv](https://docs.astral.sh/uv/). It installs Python and the pinned packages on the first run.
Keep `fits2zarr.py.lock` next to the script: it pins every package, while the script pins only the
packages it imports.

```bash
uv run fits2zarr.py cube.fits
```

This writes `cube.img.zarr` next to `cube.fits`, in chunks of 512 × 512 pixels and 4 channels.

```bash
uv run fits2zarr.py cube.fits --output /data/zarr/ --chunks 0,16,0,256,256 --compute-mask
```

| Option | Meaning |
|---|---|
| `--output PATH` | The output store, whose name must end in `.img.zarr`. `name` gives `name.img.zarr`; `name.zarr` is refused. A path that ends in `/`, or an existing directory, is a directory to write `<input stem>.img.zarr` into. |
| `--overwrite` | Replace the output if it exists and is a Zarr store. Without it, an existing output is an error. |
| `--chunks T,F,P,L,M` | Chunk lengths along time, frequency, polarization, l and m. 0 is the whole axis. Default `0,4,0,512,512`. |
| `--shards T,F,P,L,M` | Shard lengths, each a whole number of chunks. 0 is the whole axis, rounded up to whole chunks. Default: not sharded. |
| `--compressor NAME` | `blosc-zstd` (default, as XRADIO writes), `blosc-lz4`, `blosc-lz4hc`, `blosc-blosclz`, `blosc-zlib`, `zstd` or `none`. |
| `--clevel N` | Compression level. 0–9 for blosc, 1–22 for zstd. Default 5. |
| `--compute-mask` | Write a flag that is true where a pixel is NaN. |
| `--sky-coords` | Also write `right_ascension` and `declination` for every pixel. See below. |
| `--read-chunks auto` or `T,F,P,M` | How the FITS file is read: 4 lengths, without l, each a whole number of output chunks (or shards). See below. |
| `--read-block-mib N` | With `--read-chunks auto`, the smallest read block. Default 16 MiB. |
| `--workers N` | Dask workers. Default: every CPU the process may use. Each worker holds about one read block in memory. |
| `--progress` | Show a progress bar. |
| `--dry-run` | Check the arguments, print the read blocks and stop. Reads no pixels. |
| `--version` | Print the versions of fits2zarr and XRADIO. |

The options with a hyphen also take an underscore, as in `--compute_mask`.

The store records the converter that wrote it, in the `converted_by` attribute of its top-level
`zarr.json`:

```json
"converted_by": {"tool": "fits2zarr", "version": "1.1.0", "xradio": "1.3.1"}
```

XRADIO and carta-zarr ignore this attribute.

The store's name always ends in `.img.zarr`, as XRADIO names an image store. XRADIO writes it into
a hidden `.<name>.partial.img.zarr.<random>.writing` directory and moves it to
`<name>.partial.img.zarr` when it is complete. fits2zarr then checks its schema version and renames
it. A run that is interrupted leaves no store under the final name. A run that is killed may leave
the hidden directory, which the next run for the same output removes.

### What it converts

fits2zarr converts what XRADIO's FITS reader converts. Before it reads any pixels, it opens the image
with XRADIO and stops with XRADIO's message if XRADIO refuses it. XRADIO 1.3.1 refuses, for example:

- celestial axes other than RA and DEC, such as GLON and GLAT;
- spectral axes other than FREQ, VRAD, VOPT and FELO;
- scaled pixels (BSCALE or BZERO set), including unsigned 16-bit images.

fits2zarr also needs RA as the first axis, because it reads whole rows of that axis.

The pixels keep their FITS type: a 32-bit float image stays float32, a 64-bit one stays float64, and
an unscaled 16-bit integer image stays int16.

### Channel order

XRADIO writes the frequency axis increasing. When the frequency decreases along the FITS spectral
axis, XRADIO reverses the channels. This happens when CDELT of a FREQ axis is negative, or when the
velocity increases along a VRAD, VOPT or FELO axis. Channel 0 of the store is then the last channel
of the FITS file, and fits2zarr says so when it runs. For a cube of 2 channels, fits2zarr cannot
tell without reading pixels, so it says nothing. Each channel keeps its frequency, so CARTA shows the
same spectrum. Only the channel numbers differ.

The read blocks then start at the end of the spectral axis. Once reversed, they still hold whole
output chunks, so that `write_image` does not rechunk.

### Sky coordinates

By default XRADIO writes `right_ascension` and `declination` for every pixel, as two float64 arrays
the size of the image. fits2zarr does not write them unless `--sky-coords` is given, because CARTA
does not read them: carta-zarr takes the sky coordinates from the image's coordinate system.

Uncompressed, the two arrays are 16 bytes a pixel, against 4 for a float32 image. When listing a
store takes too long to measure, CARTA shows its uncompressed size, marked with `~`, so a store with
them looks five times larger than it is.

## How the FITS file is read

With `--read-chunks auto`, each read block:

- holds whole rows of l. A FITS file is row-major, so a narrower block reads the file in short
  strided pieces.
- holds a whole number of output chunks (or shards) along every other axis, so that `write_image`
  does not rechunk. Blocks given with `--read-chunks` must be whole numbers of them too.
- is one chunk (or shard) deep, unless that is smaller than `--read-block-mib`. Then it grows along
  m, then frequency, polarization and time, but leaves about two blocks for each worker.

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
| 1.1.0 | 1.3.1 | 0.0.3 | 0.5.0 and later; CI reads it with 0.5.0 |
| 1.0.0 | 1.3.0 | 0.0.2 | 0.2.0 and later; CI reads it with 0.4.0 |

The XRADIO column gives the version on PyPI, which `converted_by` records. XRADIO 1.3.1 on PyPI is the
tag `v1.3.2` on GitHub, which has no `v1.3.1`.

fits2zarr checks that the store names the schema in this table before it renames it.

The XRADIO image schema still changes as XRADIO develops. A new XRADIO, and so a new schema, raises
the minor version of fits2zarr and adds a row to this table. The major version rises only when a
command line that worked before stops working. carta-zarr 0.5.0 and later read every schema version
a store names, and say when it is not one they are tested with.

## Tests

```bash
tests/run.sh
```

The tests use the versions in `fits2zarr.py.lock`. Set `CARTA_ZARR_BENCH` to a `carta-zarr-bench`
executable, from a carta-zarr build with `-DCARTA_ZARR_BUILD_BENCH=ON`, to also read the output
through carta-zarr.

## Changes

See [CHANGELOG.md](CHANGELOG.md).
