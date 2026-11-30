# Changelog
All notable changes to fits2zarr will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and fits2zarr adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Its releases are
tagged `fits2zarr-v<version>`.

## [1.0.0] - 2026-11-30

First release. fits2zarr comes from the converter used for the carta-zarr benchmarks (v5), with
these changes.

### Added
* The store records the fits2zarr and XRADIO versions in the `converted_by` attribute of its
  top-level `zarr.json`, and each run prints them.
* `--overwrite`. Without it, an existing output is an error. It replaces only a Zarr store.
* `--sky-coords` writes `right_ascension` and `declination` for every pixel, as XRADIO does by default.
* `--version` prints the versions of fits2zarr and XRADIO.

### Changed
* Options are spelled with hyphens, as in `--compute-mask` and `--dry-run`. The spellings with an
  underscore still work.
* The output's name always ends in `.img.zarr`, as XRADIO names an image store: `<input stem>.img.zarr`
  by default, and `name.img.zarr` for `--output name`. `--output name.zarr` is refused. `--output`
  names a directory only when it ends in `/` or is an existing directory.
* `right_ascension` and `declination` are left out by default. CARTA does not read them, and
  uncompressed they make a store look five times larger than it is.
* `--compressor` takes `blosc-<name>`, `zstd` or `none`, as carta-zarr's test-set builder passes it.
  `--codec` is removed.
* `--workers` defaults to the CPUs that the process may use, not every CPU of the machine.
* The store is renamed to its final name only when it is complete and its schema is checked. A run
  removes the hidden directory that a killed run for the same output left.
* `--dry-run` works when the output exists, and reads no pixels.

### Fixed
* Bad option values are refused with a message: lengths that are not numbers or are negative,
  `--workers` and `--read-block-mib` of 0 or less, shards that are not whole chunks, and
  `--read-chunks` blocks that are not whole chunks. A shard of 0 is the whole axis, rounded up to
  whole chunks.
* `--read-chunks` lengths are capped at the length of their axis, so the printed block size is right.
* A FITS file that XRADIO cannot convert is refused with XRADIO's message before any pixel is read,
  instead of failing part-way. So is an image whose first axis is not RA.
* The store is checked for schema 0.0.2 before it is renamed.

[1.0.0]: https://github.com/CARTAvis/carta-tools/releases/tag/fits2zarr-v1.0.0
