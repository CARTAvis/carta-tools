# carta-usage

Records the CPU, the memory and the file reads of a CARTA backend while a scenario runs, and compares
two builds. Use it to check that a pull request or a new feature does not use more than its baseline,
or to show where it does.

The scenario is any command: an ICD-RxJS test, a carta_e2e_lite spec, or nothing at all while you
click through the frontend. carta-usage samples the backend process and its children, not the
scenario.

## Usage

You need [uv](https://docs.astral.sh/uv/). It installs Python and the pinned packages on the first run.
Keep `carta-usage.py.lock` next to the script.

### Record one run

Start a backend, run a scenario, and stop the backend at the end. The scenario here is the ICD-RxJS test
in [Scenarios](#scenarios), so run it in an ICD-RxJS checkout that is set up as its README says. Tell the
test the port of the backend and the folder of the image, which is `<images>/large_16384.fits` here:

```bash
cd ICD-RxJS
export CARTA_USAGE_SERVER=ws://127.0.0.1:3112 CARTA_USAGE_DIRECTORY=.
uv run ../carta-tools/measure/carta-usage/carta-usage.py record -o run.csv \
    --launch "carta_backend <images> --top_level_folder <images> --debug_no_auth --no_frontend --no_database --no_log --no_user_config --port 3112" \
    --port 3112 \
    -- npx rstest run src/performance/USAGE_REGION_STATS.test.ts
```

Everything after `--` is the scenario. It runs in the current folder, with the environment of carta-usage. Without `--launch`, carta-usage records a process that runs
already: give `--pid`, or `--port` to find the process that listens on it. Without a scenario,
it records until the process ends, `--duration` passes or you press Ctrl-C:

```bash
uv run carta-usage.py record --port 3002 -o manual.csv
```

`record` prints the figures of the run. With `--launch`, the backend's output goes to a `.log` file next
to the CSV file. If the port is in use already, carta-usage stops, since the scenario would talk to the
wrong process.

| Option | Meaning |
|---|---|
| `-o`, `--output FILE` | The CSV file to write. |
| `--launch COMMAND` | Start this process, record it, and stop it at the end (SIGTERM, then SIGKILL). |
| `--port N` | With `--launch`, wait until the port opens before the scenario starts. Without it, record the process of yours that listens on the port. |
| `--pid N` | Record this process. |
| `--duration S` | Without a scenario, stop after this many seconds. |
| `--label TEXT` | The run's name in plots and tables. Default: the file name. |
| `--interval S` | Seconds between samples. Default 0.1. |
| `--settle S` | Seconds to go on sampling after the scenario ends, to see memory that stays. Default 2. |
| `--ready-timeout S` | Seconds to wait for the port. Default 60. |
| `--image PATH` | The image that the scenario reads, a file or a folder: report its size, and how much of it is in the page cache before the run. |
| `--cache cold\|warm` | Before the run, drop `--image` from the page cache, or read it once. Default: leave it. |
| `--mark-messages NAME,...` | With `--launch`, mark these protocol messages as steps. |
| `--json` | Print JSON instead of a table. |

### Mark the steps of a scenario

carta-usage sets `CARTA_USAGE_MARKS` to a file for the scenario. A line of the Unix time in seconds and
a label starts a step. It ends at the next line, or at the end of the scenario. A line with only a time
ends a step without starting another, so that a pause does not count. From a test in TypeScript:

```ts
appendFileSync(process.env.CARTA_USAGE_MARKS, `${Date.now() / 1000} image stats\n`);
// ... ask for the statistics and wait for them
appendFileSync(process.env.CARTA_USAGE_MARKS, `${Date.now() / 1000}\n`);
```

End each step, and leave a pause of 0.2 s or more before the next one, in which the backend is idle. Then
the CPU time and the MiB of a step are exact, also if it is shorter than `--interval`. Without a pause, the
counters at a mark are read some ms late, and part of the work of a short step counts for its neighbour.


From a shell, to a second:

```bash
echo "$(date +%s) image loaded" >> "$CARTA_USAGE_MARKS"
```

If you cannot change the scenario, take the steps from the backend's log: start it with
`--log_protocol_messages --verbosity 5` and give `--mark-messages OPEN_FILE,SET_REGION,CLOSE_FILE`. The
log holds the names of the messages but not their contents, so a message that comes often makes many
steps.

To see whether memory is given back, for example after an image is closed, make the pause a step: mark
`after close`, wait some seconds, and end the step. Its "memory at the end" is the memory that stays. Then
do the whole scenario a second time in the same backend. Memory that grows again is a leak. Memory that
does not was freed, and the allocator keeps it for reuse. On macOS, `vmmap -summary <pid>` shows such memory
as `MALLOC_LARGE (empty)`.

### Plot and summarize runs

```bash
uv run carta-usage.py plot before.csv after.csv -o usage.png --title "Region statistics"
uv run carta-usage.py summary before.csv after.csv
```

`plot` draws the runs over each other, one color for each, in panels for the CPU, the memory and the
MiB read from the disk. If all runs have steps, time starts at the first step, a row above the panels
shows the steps of each run, and bars give their times. `summary` prints a Markdown table of the runs,
and one of their steps with the time, the CPU time, the MiB read and the memory:

| Figure | Meaning |
|---|---|
| Time | From the start of the scenario to its end, or to the last sample if there is no scenario. |
| CPU time | CPU seconds over all cores: the area under the CPU curve. |
| Of it in the kernel | The part of the CPU time that the system spent for the backend, such as on reading files and on allocating memory. The rest is the backend's own code and its libraries. |
| Peak CPU | The highest sample, in percent of one core. |
| Start, peak and end memory | The resident memory (RSS) of the process and its children, at the first sample, at its highest and at the last sample. |
| Read from disk | What the system fetched from the disk for the process. A file in the page cache adds nothing. |
| Read in all | Linux only: what the process asked for with read calls, with what came from the page cache and from sockets, but without memory-mapped files. |
| Plane load speed | With `--launch` and a backend that runs with `--log_performance --verbosity 5`: the median speed of loading a plane into the image cache, counted as float32 pixels. Planes under 64 MiB are left out, since fixed costs of a few ms hide the speed. |
| Of a plain read in one thread | The speed above in percent of a plain read of as many bytes of `--image`: from the disk if the image was not in the page cache before the run, from the page cache if it was. |

### Compare two builds

`compare` runs the scenario several times on each build, alternately, so that a slow drift of the
machine falls on both. Before each run it starts that build's backend, and after it, it stops it.

As for `record`, run it in the ICD-RxJS checkout, with `CARTA_USAGE_SERVER` and `CARTA_USAGE_DIRECTORY` set:

```bash
uv run ../carta-tools/measure/carta-usage/carta-usage.py compare --runs 3 --port 3112 -o compare/ \
    --image <images>/large_16384.fits --cache cold \
    --baseline "baseline/build/carta_backend <images> ... --port 3112" \
    --change "change/build/carta_backend <images> ... --port 3112" \
    -- npx rstest run src/performance/USAGE_REGION_STATS.test.ts
```

It writes to a new folder:

| File | Content |
|---|---|
| `summary.json` | For each figure of the whole run and of each step: both medians, the difference, the lowest and highest value of each build, and `ranges_apart`. Also notes, such as on runs that were left out. |
| `comparison.md` | The same as Markdown tables, for a pull request. |
| `comparison.png` | All runs of both builds, the one nearest to the median time as a thick line, the time of each step, and the speed of loading a plane. |
| `baseline-1.csv`, `change-1.csv`, ... | The samples of each run. |
| `baseline-1.log`, `baseline-1.scenario.log`, ... | The output of the backend and of the scenario. |

Name the builds with `--baseline-label` and `--change-label`, such as by their commits. A run whose
scenario failed, or whose backend ended, is left out of the medians.

"Ranges apart" says whether every run of one build is above every run of the other, by 1% or more. If not, these runs do
not show a difference. If so, chance is still possible: 1 in 10 for a figure with 3 runs of each build,
and 1 in 126 with `--runs 5`. It says nothing about whether a difference matters.

Read the steps first. The time of the whole run also holds the pauses of the scenario and the start of
its own program, and hides how much faster a step became.

### Is there room to read faster?

Start the backends with `--log_performance --verbosity 5` and give `--image`. After the runs, carta-usage
times a plain read of one plane, from the disk and from the page cache, and takes the fastest of 5. The chart then shows these speeds
next to those of the backends, and the table gives the backend's speed in percent of the plain read. Run
once with `--cache cold` and once with `--cache warm`. If the percentage is low from the page cache too,
the time goes to the work after the read, not to the disk.

The plain read is a yardstick, not a limit: it uses one thread, and a backend that reads in parallel can
pass 100%. It is fair for uncompressed float32 FITS images. Compressed, chunked or other pixel
types need another number of bytes for a plane, and an image that is a folder gets no plain read. To time
one by hand:

```bash
uv run carta-usage.py read-speed large_16384.fits --size 1024
```

"Read from disk" against the size of the image shows whether a backend reads more than it needs. It
cannot show that a backend reads the same data again from the page cache. On Linux, "Read in all" can.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Measured. It does not say that the change is good: read the figures. |
| 1 | A scenario failed. |
| 2 | Not measured: a wrong option, a port in use, or a backend that did not start or ended early. |
| 130, 143 | Stopped by Ctrl-C or SIGTERM. A backend that carta-usage started is stopped too. Ctrl-C is the normal end of a recording without a scenario, and gives 0. |

### For agents

- Run `compare` and check its exit code. Then read `summary.json`, or give `--json` to get it on stdout.
- Read `steps` before `figures`. Report only differences with `ranges_apart: true`. It is `null` with one
  run of a build.
- Give `--image` with `--cache cold` or `--cache warm`, so that all runs start from the same state.
- After exit code 1 or 2, read the `.scenario.log` and `.log` files of the run.
- For a pull request, paste `comparison.md` and give the developer `comparison.png` to attach.

### Make a large test image

```bash
uv run carta-usage.py make-image large_16384.fits --width 16384
uv run carta-usage.py make-image cube.fits --width 4096 --depth 100
```

This writes a float32 FITS image of Gaussian noise with a few NaN pixels, one block at a time, so it
needs little memory. 16384 × 16384 pixels take 1 GiB.

## Scenarios

ICD-RxJS `src/performance/USAGE_REGION_STATS.test.ts` repeats a user's steps on a large image: open
it, statistics of the whole image, of a region over 90% of it, of the region moved, then removing the
region and closing the image. It marks each step. Its comment lists its settings:

| Setting | Default |
|---|---|
| `CARTA_USAGE_SERVER` | `serverURL0` in the checkout's `src/test/config.json`, such as `ws://127.0.0.1:3002`. Set it to the port of `--launch`. |
| `CARTA_USAGE_DIRECTORY` | The image's folder under the backend's base folder: `path.performance` in `config.json`, `set_QA_performance`. Give `.` for an image in the base folder. |
| `CARTA_USAGE_FILE` | `large_16384.fits`, from `make-image`. |
| `CARTA_USAGE_EXTRA_STATS` | Unset. `1` also asks for the robust statistics: Median, MedAbsDevMed, Quartile, Q1 and Q3. |

## Notes

- Measure on Release builds, on an otherwise quiet machine, with the same images for both builds.
- Set `-DCMAKE_BUILD_TYPE=Release` for both builds: without it, carta-backend is built as `RelWithDebInfo`. On
  macOS, also build both with the same SDK (`otool -l carta_backend | grep -A4 LC_BUILD_VERSION`). A backend
  built with SDK 26.4 kept the memory it had freed, and the same build marked as SDK 12.3 gave it back.
- Reads come from `proc_pid_rusage` on macOS and from `/proc/<pid>/io` on Linux, which is not reliable
  for network file systems such as NFS.
- `--cache cold` drops only the image, needs no root, and stops if the image stays in the cache. Linux
  tells the state only for files that you own or can write; for others, carta-usage warns. A disk or a
  file server can have a cache of its own, which it does not reach.
- `--cache cold` is cold for the first step only: later steps find what earlier ones read. Give each step
  a scenario of its own if its cold figures matter.
- Linux counts CPU time in steps of 10 ms. A step of a scenario that uses less than about 0.1 s of CPU time
  has only a rough figure there.
- Peak CPU is noise for work that is shorter than `--interval`.
- Do not take a read speed from the samples: a plane can load in less than one interval.
- On macOS, RSS leaves out compressed memory, so a machine that is short of memory shows too little.
- Memory is the resident set size (RSS), as psrecord and the system's process monitor show it. After a
  large calculation, the allocator often keeps the freed memory for reuse instead of returning it to
  the system, so the end memory can stay high without a leak. Run the scenario twice in one backend
  to tell the two apart: memory that is reused does not grow again.
- CPU is the CPU time of the process between two samples, divided by the time between them, so a
  backend busy on 8 cores shows 800%.
- `--port` without `--launch` finds only your own processes.
