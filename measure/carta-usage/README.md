# carta-usage

Records the CPU and memory use of a CARTA backend while a scenario runs, and compares two builds. Use
it to check that a pull request or a new feature does not use more CPU or memory than its baseline,
or to show where it does.

The scenario is any command: an ICD-RxJS test, a carta_e2e_lite spec, or nothing at all while you
click through the frontend. carta-usage samples the backend process and its children, not the
scenario.

## Usage

You need [uv](https://docs.astral.sh/uv/). It installs Python and the pinned packages on the first run.
Keep `carta-usage.py.lock` next to the script.

### Record one run

Start a backend, run a scenario, and stop the backend at the end:

```bash
uv run carta-usage.py record -o run.csv \
    --launch "carta_backend <images> --top_level_folder <images> --debug_no_auth --no_frontend --no_database --no_log --no_user_config --port 3112" \
    --port 3112 \
    -- npx rstest run src/performance/USAGE_REGION_STATS.test.ts
```

Everything after `--` is the scenario. Without `--launch`, carta-usage records a process that runs
already: give `--pid`, or `--port` to find the process that listens on it. Without a scenario,
it records until the process ends, `--duration` passes or you press Ctrl-C:

```bash
uv run carta-usage.py record --port 3002 -o manual.csv
```

`record` prints the figures of the run and returns the scenario's exit code.

| Option | Meaning |
|---|---|
| `-o`, `--output FILE` | The CSV file to write. |
| `--launch COMMAND` | Start this process, record it, and stop it at the end (SIGTERM, then SIGKILL). |
| `--port N` | With `--launch`, wait until the port opens before the scenario starts. Without it, record the process of yours that listens on the port. |
| `--pid N` | Record this process. |
| `--duration S` | Stop after this many seconds. |
| `--label TEXT` | The run's name in plots and tables. Default: the file name. |
| `--interval S` | Seconds between samples. Default 0.1. |
| `--settle S` | Seconds to go on sampling after the scenario ends, to see memory that stays. Default 2. |
| `--ready-timeout S` | Seconds to wait for the port. Default 60. |

### Mark the steps of a scenario

carta-usage sets `CARTA_USAGE_MARKS` to a file for the scenario. A line of the Unix time in seconds and
a label marks a step, which `plot` draws as a dashed line. From a test in TypeScript:

```ts
appendFileSync(process.env.CARTA_USAGE_MARKS, `${Date.now() / 1000} image stats\n`);
```

From a shell:

```bash
echo "$(date +%s) image loaded" >> "$CARTA_USAGE_MARKS"
```

### Plot and summarize runs

```bash
uv run carta-usage.py plot before.csv after.csv -o usage.png --title "Region statistics"
uv run carta-usage.py summary before.csv after.csv
```

`plot` draws each run in its own panel, one above another, on the same scales: CPU in red on the left
axis, where 100% is one core, and memory in blue on the right axis. `summary` prints a Markdown table:

| Figure | Meaning |
|---|---|
| Time | From the start of the recording to the last sample. |
| CPU time | CPU seconds over all cores: the area under the CPU curve. |
| Peak CPU | The highest sample, in percent of one core. |
| Start, peak and end memory | The resident memory (RSS) of the process and its children, at the first sample, at its highest and at the last sample. |

### Compare two builds

`compare` runs the scenario several times on each build, alternately, so that a slow drift of the
machine falls on both. Before each run it starts that build's backend, and after it, it stops it.

```bash
uv run carta-usage.py compare --runs 3 --port 3112 -o compare/ \
    --baseline "baseline/build/carta_backend <images> ... --port 3112" \
    --change "change/build/carta_backend <images> ... --port 3112" \
    -- npx rstest run src/performance/USAGE_REGION_STATS.test.ts
```

It writes each run's CSV file, `comparison.md` with the median of each figure, the difference in
percent and the spread between runs, and `comparison.png` with the first run of each build. A
difference smaller than the spread is not a difference. `compare` returns 1 if a scenario failed.

### Make a large test image

```bash
uv run carta-usage.py make-image large_16384.fits --width 16384
uv run carta-usage.py make-image cube.fits --width 4096 --depth 100
```

This writes a float32 FITS image of Gaussian noise with a few NaN pixels, one block at a time, so it
needs little memory. 16384 × 16384 pixels take 1 GiB.

## Scenarios

ICD-RxJS `src/performance/USAGE_REGION_STATS.test.ts` repeats a user's steps on a large image:
statistics of the whole image, of a region over 90% of it, of the region moved, then removing the
region and closing the image. It marks each step. Its comment lists its settings, such as
`CARTA_USAGE_EXTRA_STATS=1` for the robust statistics and `CARTA_USAGE_SERVER` for the port.

## Notes

- Measure on Release builds, on an otherwise quiet machine, with the same images for both builds.
- Memory is the resident set size (RSS), as psrecord and the system's process monitor show it. After a
  large calculation, the allocator often keeps the freed memory for reuse instead of returning it to
  the system, so the end memory can stay high without a leak. Run the scenario twice in one backend
  to tell the two apart: memory that is reused does not grow again.
- CPU is the CPU time of the process between two samples, divided by the time between them, so a
  backend busy on 8 cores shows 800%.
- `--port` without `--launch` finds only your own processes.
