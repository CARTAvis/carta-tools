# Changelog
All notable changes to carta-usage will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and carta-usage adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Its releases
are tagged `carta-usage-v<version>`.

## [Unreleased]

### Added
* `record` samples the CPU, the memory and the file reads of a process and its children while a scenario
  command runs, and writes a CSV file. It finds the process by its PID or its port, or starts it with
  `--launch`.
* The scenario marks its steps by writing lines to the file that `CARTA_USAGE_MARKS` names, or
  `--mark-messages` takes them from the protocol messages in the backend's log.
* `--image` reports how much of an image is in the page cache before a run, and `--cache` drops it from
  the cache or reads it once.
* `plot` draws runs over each other: CPU, memory and MiB read from the disk, with the steps of
  each run and their times.
* `summary` prints the time, CPU time, its part in the kernel, peak CPU, memory and reads of runs as a Markdown table or JSON.
* `compare` runs a scenario several times on two builds, alternately, and reports the median of each
  figure, for the whole run and for each step, the difference, and whether the ranges of the two builds
  are apart, as tables, as JSON and as a chart. It leaves out failed runs.
* The speed at which the backend loads a plane, from its performance log, next to a plain read of as many
  bytes, in the table, the JSON and the chart. `read-speed` times a plain read alone.
* `make-image` writes a float32 FITS image of noise, of any size, to run a scenario on.
