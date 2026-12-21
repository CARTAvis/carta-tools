# Changelog
All notable changes to carta-usage will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and carta-usage adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Its releases
are tagged `carta-usage-v<version>`.

## [Unreleased]

### Added
* `record` samples the CPU and memory of a process and its children while a scenario command runs,
  and writes a CSV file. It finds the process by its PID or its port, or starts it with `--launch`.
* The scenario marks its steps by writing lines to the file that `CARTA_USAGE_MARKS` names.
* `plot` draws runs one above another, on the same scales, with the marks as dashed lines.
* `summary` prints the time, CPU time, peak CPU and memory of runs as a Markdown table.
* `compare` runs a scenario several times on two builds, alternately, and reports the median of each
  figure, the difference in percent and the spread between runs.
* `make-image` writes a float32 FITS image of noise, of any size, to run a scenario on.
