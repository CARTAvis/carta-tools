#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "matplotlib==3.11.2",
#   "numpy==2.5.5",
#   "psutil==7.2.2",
# ]
#
# [tool.uv]
# python-preference = "only-managed"
# ///

# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Record and compare the CPU and memory use of a CARTA backend while a scenario runs.

record samples a running process, or one that it starts, while a command runs the scenario, and
writes a CSV file. The scenario can mark its steps in the file named by CARTA_USAGE_MARKS. plot draws
runs one above another on the same scales, summary prints their figures, and compare runs a scenario
several times on two builds, alternately, and prints the medians. make-image writes a large FITS image
to run a scenario on.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import math
import os
import shlex
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

VERSION = "0.1.0"
MARKS_ENV = "CARTA_USAGE_MARKS"


@dataclass
class Run:
    """One recording: samples of time (s), CPU (%, 100 for one core) and memory (MB), and the marks."""

    label: str
    start: float = 0.0
    command: str = ""
    times: list[float] = field(default_factory=list)
    cpu: list[float] = field(default_factory=list)
    memory: list[float] = field(default_factory=list)
    marks: list[tuple[float, str]] = field(default_factory=list)


# ---------------------------------------------------------------------------------------------------
# Sampling


def process_tree(process):
    """The process and its children, which ended processes leave."""
    import psutil

    tree = [process]
    with contextlib.suppress(psutil.Error):
        tree += process.children(recursive=True)
    return tree


def sample_tree(process) -> tuple[float, float]:
    """CPU seconds (user and system) and resident memory in bytes of a process and its children."""
    import psutil

    cpu_seconds, rss = 0.0, 0.0
    for member in process_tree(process):
        with contextlib.suppress(psutil.Error):
            times = member.cpu_times()
            cpu_seconds += times.user + times.system
            rss += member.memory_info().rss
    return cpu_seconds, rss


def find_listener(port: int):
    """The process of this user that listens on a TCP port."""
    import psutil

    for process in psutil.process_iter():
        with contextlib.suppress(psutil.Error):
            for connection in process.net_connections(kind="inet"):
                if connection.status == psutil.CONN_LISTEN and connection.laddr and connection.laddr.port == port:
                    return process
    return None


def wait_for_port(port: int, timeout: float, process: subprocess.Popen | None = None) -> None:
    """Waits until a TCP port on this host accepts connections."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            raise SystemExit(f"carta-usage: the process ended with code {process.returncode} before port {port} opened")
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return
        time.sleep(0.2)
    raise SystemExit(f"carta-usage: port {port} did not open within {timeout:g} s")


def launch(command: str) -> subprocess.Popen:
    """Starts a command in its own process group, so that stop() ends its children too."""
    return subprocess.Popen(shlex.split(command), start_new_session=True)


def stop(process: subprocess.Popen, timeout: float = 10) -> None:
    """Ends a process that launch() started: SIGTERM first, then SIGKILL."""
    if process.poll() is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()


def read_marks(path: Path, start: float) -> list[tuple[float, str]]:
    """Reads lines of "<Unix time in seconds> <label>" and gives the times from the start of the run."""
    marks = []
    if path.exists():
        for line in path.read_text().splitlines():
            stamp, _, label = line.strip().partition(" ")
            with contextlib.suppress(ValueError):
                marks.append((float(stamp) - start, label.strip()))
    return sorted(marks)


def record(
    target,
    scenario: list[str] | None,
    interval: float,
    duration: float | None,
    label: str,
    settle: float = 0.0,
) -> tuple[Run, int]:
    """Samples `target` (a psutil.Process) until the scenario command ends, the target ends, `duration`
    passes or Ctrl-C. Samples go on for `settle` seconds after the scenario ends. Gives the run and the
    scenario's exit code."""
    import psutil

    with tempfile.TemporaryDirectory() as folder:
        marks_path = Path(folder) / "marks"
        marks_path.touch()
        run = Run(label=label, start=time.time(), command=shlex.join(scenario) if scenario else "")
        last_cpu, _ = sample_tree(target)
        last_time = time.monotonic()
        origin = last_time
        child = None
        if scenario:
            child = subprocess.Popen(scenario, env={**os.environ, MARKS_ENV: str(marks_path)})
        code, ended_at = 0, None
        try:
            while True:
                time.sleep(interval)
                now = time.monotonic()
                try:
                    cpu_seconds, rss = sample_tree(target)
                except psutil.NoSuchProcess:
                    break
                run.times.append(now - origin)
                run.cpu.append(max(0.0, 100 * (cpu_seconds - last_cpu) / (now - last_time)))
                run.memory.append(rss / 2**20)
                last_cpu, last_time = cpu_seconds, now
                if not target.is_running():
                    break
                if duration is not None and now - origin >= duration:
                    break
                if child is not None and ended_at is None and child.poll() is not None:
                    code, ended_at = child.returncode, now
                if ended_at is not None and now - ended_at >= settle:
                    break
        except KeyboardInterrupt:
            pass
        finally:
            if child is not None and child.poll() is None:
                child.terminate()
                code = child.wait()
        run.marks = read_marks(marks_path, run.start)
    return run, code


# ---------------------------------------------------------------------------------------------------
# Files


def write_run(run: Run, path: Path) -> None:
    with path.open("w", newline="") as file:
        file.write(f"# carta-usage {VERSION}\n# label {run.label}\n# start {run.start:.3f}\n")
        if run.command:
            # A command can hold line breaks, as python -c can: keep it on one line.
            file.write(f"# command {' '.join(run.command.splitlines())}\n")
        for when, label in run.marks:
            file.write(f"# mark {when:.3f} {label}\n")
        writer = csv.writer(file)
        writer.writerow(["time_s", "cpu_percent", "memory_mb"])
        for row in zip(run.times, run.cpu, run.memory):
            writer.writerow([f"{row[0]:.3f}", f"{row[1]:.1f}", f"{row[2]:.1f}"])


def read_run(path: Path) -> Run:
    run = Run(label=path.stem)
    rows = []
    for line in path.read_text().splitlines():
        if line.startswith("#"):
            key, _, value = line[1:].strip().partition(" ")
            if key == "label":
                run.label = value
            elif key == "start":
                run.start = float(value)
            elif key == "command":
                run.command = value
            elif key == "mark":
                when, _, label = value.partition(" ")
                run.marks.append((float(when), label))
        elif line.strip():
            rows.append(line)
    for row in csv.DictReader(rows):
        run.times.append(float(row["time_s"]))
        run.cpu.append(float(row["cpu_percent"]))
        run.memory.append(float(row["memory_mb"]))
    return run


# ---------------------------------------------------------------------------------------------------
# Figures


@dataclass
class Figures:
    duration: float  # s
    cpu_time: float  # CPU seconds, all cores
    peak_cpu: float  # %
    start_memory: float  # MB, first sample
    peak_memory: float  # MB
    end_memory: float  # MB, last sample


def figures(run: Run) -> Figures:
    if not run.times:
        raise SystemExit(f"carta-usage: {run.label} has no samples")
    cpu_time, previous = 0.0, 0.0
    for when, cpu in zip(run.times, run.cpu):
        cpu_time += cpu / 100 * (when - previous)
        previous = when
    return Figures(
        duration=run.times[-1],
        cpu_time=cpu_time,
        peak_cpu=max(run.cpu),
        start_memory=run.memory[0],
        peak_memory=max(run.memory),
        end_memory=run.memory[-1],
    )


COLUMNS = [
    ("duration", "Time (s)", "{:.1f}"),
    ("cpu_time", "CPU time (s)", "{:.1f}"),
    ("peak_cpu", "Peak CPU (%)", "{:.0f}"),
    ("start_memory", "Start memory (MB)", "{:.0f}"),
    ("peak_memory", "Peak memory (MB)", "{:.0f}"),
    ("end_memory", "End memory (MB)", "{:.0f}"),
]


def table(rows: list[tuple[str, Figures]]) -> str:
    """A Markdown table, one row for each run."""
    lines = ["| Run | " + " | ".join(title for _, title, _ in COLUMNS) + " |", "|---" * (len(COLUMNS) + 1) + "|"]
    for name, values in rows:
        cells = [form.format(getattr(values, key)) for key, _, form in COLUMNS]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def median_figures(runs: list[Figures]) -> Figures:
    return Figures(**{key: statistics.median(getattr(run, key) for run in runs) for key, _, _ in COLUMNS})


def spread(runs: list[Figures], key: str, form: str) -> str:
    """The lowest and highest value of a figure over runs."""
    values = [getattr(run, key) for run in runs]
    return f"{form.format(min(values))} to {form.format(max(values))}"


def comparison(baseline: list[Figures], change: list[Figures]) -> str:
    """Medians of both builds, the change in percent, and the spread (lowest to highest) of each."""
    base, new = median_figures(baseline), median_figures(change)
    lines = [
        (
            f"| Figure | Baseline (median of {len(baseline)}) | Change (median of {len(change)}) | Difference | "
            "Baseline spread | Change spread |"
        ),
        "|---|---|---|---|---|---|",
    ]
    for key, title, form in COLUMNS:
        before, after = getattr(base, key), getattr(new, key)
        diff = f"{100 * (after - before) / before:+.1f}%" if before else "n/a"
        lines.append(
            f"| {title} | {form.format(before)} | {form.format(after)} | {diff} | {spread(baseline, key, form)} | "
            f"{spread(change, key, form)} |"
        )
    return "\n".join(lines)


def plot(runs: list[Run], output: Path, title: str | None = None) -> None:
    """Draws the runs one above another on the same scales: CPU in red on the left, memory in blue on
    the right, and each mark as a dashed line."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    time_max = max(run.times[-1] for run in runs if run.times) * 1.02
    cpu_max = max(100.0, max(max(run.cpu) for run in runs if run.cpu)) * 1.1
    memory_max = max(max(run.memory) for run in runs if run.memory) * 1.15
    figure, panels = plt.subplots(len(runs), 1, figsize=(8, 3.6 * len(runs)), squeeze=False)
    for panel, run in zip(panels[:, 0], runs):
        values = figures(run)
        panel.plot(run.times, run.cpu, color="red", linewidth=0.8)
        panel.set_xlim(0, time_max)
        panel.set_ylim(0, cpu_max)
        panel.set_xlabel("time (s)")
        panel.set_ylabel("CPU (%)", color="red")
        panel.grid(True, color="#dddddd")
        memory = panel.twinx()
        memory.plot(run.times, run.memory, color="blue", linewidth=1.2)
        memory.set_ylim(0, memory_max)
        memory.set_ylabel("Memory (MB)", color="blue")
        for when, label in run.marks:
            panel.axvline(when, color="gray", linestyle="--", linewidth=0.8)
            panel.text(
                when, cpu_max * 0.98, f" {label}", rotation=90, va="top", ha="right", fontsize=8, color="#555555"
            )
        panel.set_title(
            f"{run.label}: peak {values.peak_memory:.0f} MB, end {values.end_memory:.0f} MB, "
            f"CPU time {values.cpu_time:.1f} s",
            fontsize=10,
        )
    if title:
        figure.suptitle(title)
    figure.tight_layout()
    figure.savefig(output, dpi=120)
    plt.close(figure)


# ---------------------------------------------------------------------------------------------------
# Test image


def make_image(path: Path, width: int, height: int, depth: int, seed: int) -> None:
    """Writes a float32 FITS image of Gaussian noise, with a few NaN pixels, one plane at a time."""
    import numpy as np

    axes = [width, height] + ([depth] if depth > 1 else [])
    cards = ["SIMPLE  =                    T", "BITPIX  =                  -32", f"NAXIS   = {len(axes):20d}"]
    cards += [f"{f'NAXIS{index}':<8}= {length:20d}" for index, length in enumerate(axes, start=1)]
    cards += [
        "CTYPE1  = 'RA---SIN'",
        "CRVAL1  =                180.0",
        "CDELT1  =             -0.00001",
        f"CRPIX1  = {width / 2:20.1f}",
        "CUNIT1  = 'deg'",
        "CTYPE2  = 'DEC--SIN'",
        "CRVAL2  =                -30.0",
        "CDELT2  =              0.00001",
        f"CRPIX2  = {height / 2:20.1f}",
        "CUNIT2  = 'deg'",
    ]
    if depth > 1:
        cards += [
            "CTYPE3  = 'FREQ'",
            "CRVAL3  =        100000000000.0",
            "CDELT3  =            1000000.0",
            "CRPIX3  =                  1.0",
            "CUNIT3  = 'Hz'",
        ]
    cards += ["BUNIT   = 'Jy/beam'", "END"]
    header = "".join(card.ljust(80) for card in cards)
    header = header.ljust(math.ceil(len(header) / 2880) * 2880)
    generator = np.random.default_rng(seed)
    rows_per_block = max(1, 2**24 // width)
    with path.open("wb") as file:
        file.write(header.encode("ascii"))
        for _ in range(depth):
            for row in range(0, height, rows_per_block):
                rows = min(rows_per_block, height - row)
                block = generator.standard_normal((rows, width), dtype=np.float32)
                block[:, ::997][::991] = np.nan
                file.write(block.astype(">f4").tobytes())
        written = width * height * depth * 4
        file.write(b"\0" * (-written % 2880))


# ---------------------------------------------------------------------------------------------------
# Commands


def target_of(args, launched: subprocess.Popen | None):
    import psutil

    if launched is not None:
        return psutil.Process(launched.pid)
    if args.pid:
        return psutil.Process(args.pid)
    process = find_listener(args.port)
    if process is None:
        raise SystemExit(f"carta-usage: no process of yours listens on port {args.port}")
    return process


def command_record(args) -> int:
    if not (args.pid or args.port or args.launch):
        raise SystemExit("carta-usage: give --pid, --port or --launch")
    launched = launch(args.launch) if args.launch else None
    try:
        if launched is not None and args.port:
            wait_for_port(args.port, args.ready_timeout, launched)
        target = target_of(args, launched)
        run, code = record(
            target, args.scenario, args.interval, args.duration, args.label or args.output.stem, args.settle
        )
    finally:
        if launched is not None:
            stop(launched)
    write_run(run, args.output)
    print(table([(run.label, figures(run))]))
    return code


def command_plot(args) -> int:
    runs = [read_run(path) for path in args.runs]
    for run, label in zip(runs, args.label or []):
        run.label = label
    plot(runs, args.output, args.title)
    print(f"Wrote {args.output}")
    return 0


def command_summary(args) -> int:
    print(table([(run.label, figures(run)) for run in (read_run(path) for path in args.runs)]))
    return 0


def command_compare(args) -> int:
    if not args.scenario:
        raise SystemExit("carta-usage: give the scenario command after --")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, list[Figures]] = {"baseline": [], "change": []}
    first: dict[str, Run] = {}
    failed = 0
    for index in range(1, args.runs + 1):
        # Alternate the builds, so that a slow drift of the machine falls on both.
        order = ["baseline", "change"] if index % 2 else ["change", "baseline"]
        for build in order:
            launched = launch(getattr(args, build))
            try:
                wait_for_port(args.port, args.ready_timeout, launched)
                target = target_of(argparse.Namespace(pid=None, port=args.port), launched)
                run, code = record(target, args.scenario, args.interval, None, f"{build} {index}", args.settle)
            finally:
                stop(launched)
            write_run(run, args.output_dir / f"{build}-{index}.csv")
            if code != 0:
                failed += 1
                print(f"carta-usage: the scenario failed with code {code} on {build} run {index}", file=sys.stderr)
            results[build].append(figures(run))
            first.setdefault(build, run)
            print(f"{build} {index}: {table([(build, results[build][-1])]).splitlines()[-1]}", flush=True)
    report = comparison(results["baseline"], results["change"])
    (args.output_dir / "comparison.md").write_text(report + "\n")
    plot([first["baseline"], first["change"]], args.output_dir / "comparison.png", "Baseline and change, run 1")
    print(report)
    print(f"Wrote {args.output_dir}")
    return 1 if failed else 0


def command_make_image(args) -> int:
    make_image(args.output, args.width, args.height or args.width, args.depth, args.seed)
    print(f"Wrote {args.output} ({args.output.stat().st_size / 2**30:.2f} GiB)")
    return 0


def split_scenario(argv: list[str]) -> tuple[list[str], list[str] | None]:
    """Everything after the first "--" is the scenario command."""
    if "--" in argv:
        index = argv.index("--")
        return argv[:index], argv[index + 1 :] or None
    return argv, None


def parser() -> argparse.ArgumentParser:
    main = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    main.add_argument("--version", action="version", version=f"carta-usage {VERSION}")
    commands = main.add_subparsers(dest="command", required=True)

    def sampling(sub):
        sub.add_argument("--interval", type=float, default=0.1, help="seconds between samples (default 0.1)")
        sub.add_argument(
            "--settle", type=float, default=2.0, help="seconds to go on sampling after the scenario ends (default 2)"
        )
        sub.add_argument(
            "--ready-timeout", type=float, default=60, help="seconds to wait for the port to open (default 60)"
        )

    sub = commands.add_parser(
        "record", help="record a process while a scenario runs", description="Usage: record [options] [-- scenario]"
    )
    sub.add_argument("--pid", type=int, help="the process to record")
    sub.add_argument("--port", type=int, help="the port the process listens on: finds it, or waits for --launch")
    sub.add_argument("--launch", help="a command that starts the process to record; it is stopped at the end")
    sub.add_argument("--duration", type=float, help="stop after this many seconds")
    sub.add_argument("--label", help="the name of the run in plots and tables (default: the file name)")
    sub.add_argument("-o", "--output", type=Path, required=True, help="the CSV file to write")
    sampling(sub)
    sub.set_defaults(handler=command_record)

    sub = commands.add_parser("plot", help="draw runs one above another")
    sub.add_argument("runs", type=Path, nargs="+", help="CSV files from record or compare")
    sub.add_argument("--label", action="append", help="a name for each run, in order (default: its label)")
    sub.add_argument("--title", help="a title above the panels")
    sub.add_argument("-o", "--output", type=Path, required=True, help="the image to write, such as runs.png or .svg")
    sub.set_defaults(handler=command_plot)

    sub = commands.add_parser("summary", help="print the figures of runs")
    sub.add_argument("runs", type=Path, nargs="+", help="CSV files from record or compare")
    sub.set_defaults(handler=command_summary)

    sub = commands.add_parser(
        "compare",
        help="run a scenario on two builds, alternately",
        description="Usage: compare --baseline CMD --change CMD --port N [options] -- scenario",
    )
    sub.add_argument("--baseline", required=True, help="the command that starts the baseline backend")
    sub.add_argument("--change", required=True, help="the command that starts the changed backend")
    sub.add_argument("--port", type=int, required=True, help="the port both backends listen on")
    sub.add_argument("--runs", type=int, default=3, help="runs of each build (default 3)")
    sub.add_argument("-o", "--output-dir", type=Path, required=True, help="the folder for the CSV files and report")
    sampling(sub)
    sub.set_defaults(handler=command_compare)

    sub = commands.add_parser("make-image", help="write a float32 FITS image of noise")
    sub.add_argument("output", type=Path, help="the FITS file to write")
    sub.add_argument("--width", type=int, default=16384, help="pixels along x (default 16384)")
    sub.add_argument("--height", type=int, help="pixels along y (default: the width)")
    sub.add_argument("--depth", type=int, default=1, help="channels (default 1)")
    sub.add_argument("--seed", type=int, default=1, help="random seed (default 1)")
    sub.set_defaults(handler=command_make_image)
    return main


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    options, scenario = split_scenario(argv)
    args = parser().parse_args(options)
    args.scenario = scenario
    return args.handler(args)


if __name__ == "__main__":
    sys.exit(main())
