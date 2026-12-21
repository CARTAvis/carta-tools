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

"""Record and compare the CPU, memory and file reads of a CARTA backend while a scenario runs.

record samples a running process, or one that it starts, while a command runs the scenario, and
writes a CSV file. compare runs a scenario several times on two builds, alternately, and writes the
medians and a chart. plot and summary show recorded runs. read-speed times a plain read of a file, to
compare with the backend. make-image writes a large FITS image to run a scenario on.

Exit codes: 0 measured, 1 a scenario failed, 2 could not measure, 130 interrupted.
"""

from __future__ import annotations

import argparse
import bisect
import contextlib
import csv
import ctypes
import functools
import json
import math
import mmap
import os
import re
import shlex
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

VERSION = "0.1.0"
MARKS_ENV = "CARTA_USAGE_MARKS"
MIB = 2**20
BUILDS = ("baseline", "change")
# Loading a smaller plane takes a few ms, mostly fixed costs, and says nothing about the read speed.
SMALLEST_PLANE = 64 * MIB


class CannotMeasure(Exception):
    """The figures would be missing or wrong: exit code 2."""


@dataclass
class Run:
    """One recording: samples of time (s), CPU (%, 100 for one core), and memory (MiB), and since the start
    the CPU seconds and the MiB read from the disk and by all read calls (None where the system does not
    count them). A sample taken at a mark has no CPU % if it follows another one too closely."""

    label: str
    start: float = 0.0
    command: str = ""
    status: str = "ok"  # or failed, died (the recorded process ended during the scenario), interrupted
    exit_code: int = 0  # of the scenario
    scenario_end: float | None = None
    image_mib: float | None = None
    cached: float | None = None  # the part of the image in the page cache before the run, 0 to 1
    # Speeds in MiB/s: of the backend loading a plane, a median from its performance log, and of a plain read
    # of as many bytes of the image, from the disk and from the page cache.
    load_speed: float | None = None
    disk_speed: float | None = None
    cache_speed: float | None = None
    times: list[float] = field(default_factory=list)
    cpu: list[float | None] = field(default_factory=list)
    cpu_seconds: list[float] = field(default_factory=list)
    system_seconds: list[float] = field(default_factory=list)  # the part of them in the kernel
    memory: list[float] = field(default_factory=list)
    disk: list[float | None] = field(default_factory=list)
    requested: list[float | None] = field(default_factory=list)
    marks: list[tuple[float, str]] = field(default_factory=list)  # a mark without a label ends a step


# ---------------------------------------------------------------------------------------------------
# Sampling


class DarwinUsage(ctypes.Structure):
    """rusage_info_v2 of <sys/resource.h>, up to the field that is read here."""

    _fields_ = [
        ("uuid", ctypes.c_uint8 * 16),
        ("others", ctypes.c_uint64 * 16),
        ("diskio_bytesread", ctypes.c_uint64),
        ("diskio_byteswritten", ctypes.c_uint64),
    ]


def read_bytes(process) -> tuple[int | None, int | None]:
    """Bytes that a process read from the disk, and by all read calls, which include the page cache.
    macOS counts only the first, and psutil has neither there."""
    import psutil

    if sys.platform == "darwin":
        usage = DarwinUsage()
        if ctypes.CDLL(None).proc_pid_rusage(process.pid, 2, ctypes.byref(usage)) != 0:
            return None, None
        return usage.diskio_bytesread, None
    try:
        counters = process.io_counters()
    except (AttributeError, psutil.AccessDenied):
        return None, None
    return counters.read_bytes, counters.read_chars


class Sampler:
    """Adds up a process and its children. After a child ends, Linux adds its counters to those of its
    parent. macOS does not, so its last counters stay in the sums here."""

    def __init__(self, process):
        self.process = process
        self.counters = {}

    def sample(self):
        """(CPU seconds, those in the kernel, resident bytes, bytes from the disk, bytes requested), or None if
        the process ended."""
        import psutil

        if sys.platform != "darwin":
            self.counters.clear()
        try:
            if self.process.status() == psutil.STATUS_ZOMBIE:
                return None
            rss = self._add(self.process)
            children = self.process.children(recursive=True)
        except psutil.NoSuchProcess:  # also a zombie
            return None
        if rss == 0:  # the process is ending: its memory is gone already
            return None
        for child in children:
            with contextlib.suppress(psutil.Error):
                rss += self._add(child)
        cpu, system, disk, requested = zip(*self.counters.values())
        return sum(cpu), sum(system), rss, total(disk), total(requested)

    def _add(self, process) -> int:
        times = process.cpu_times()
        rss = process.memory_info().rss
        system = times.system + times.children_system  # 0 for children on macOS
        self.counters[process] = (times.user + times.children_user + system, system, *read_bytes(process))
        return rss


def total(values):
    known = [value for value in values if value is not None]
    return sum(known) if known else None


def port_is_open(port: int) -> bool:
    with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=0.5):
        return True
    return False


def find_listener(port: int):
    """The process of this user that listens on a TCP port."""
    import psutil

    for process in psutil.process_iter():
        with contextlib.suppress(psutil.Error):
            for connection in process.net_connections(kind="inet"):
                if connection.status == psutil.CONN_LISTEN and connection.laddr and connection.laddr.port == port:
                    return process
    raise CannotMeasure(f"no process of yours listens on port {port}")


def launch(command: str | list[str], log: Path | None = None, **options) -> subprocess.Popen:
    """Starts a command in its own process group, so that stop() ends its children too."""
    arguments = shlex.split(command) if isinstance(command, str) else command
    try:
        if log is None:
            return subprocess.Popen(arguments, start_new_session=True, **options)
        with log.open("wb") as file:
            return subprocess.Popen(arguments, start_new_session=True, stdout=file, stderr=subprocess.STDOUT, **options)
    except OSError as error:
        raise CannotMeasure(f"cannot start {arguments[0]}: {error.strerror}") from error


def stop(process: subprocess.Popen, timeout: float = 10) -> None:
    """Ends a process that launch() started, and its whole group: SIGTERM first, then SIGKILL."""
    for sign in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, sign)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            process.poll()
            try:
                os.killpg(process.pid, 0)
            except (ProcessLookupError, PermissionError):  # the group has ended; macOS gives the second for zombies
                process.wait()
                return
            time.sleep(0.02)


@contextlib.contextmanager
def backend(command: str, port: int | None, ready_timeout: float, log: Path):
    """Runs the process to record until the block ends."""
    if port and port_is_open(port):
        # The scenario would talk to that process instead of the new one.
        raise CannotMeasure(f"port {port} is already in use: stop that process or give another port")
    process = launch(command, log)
    try:
        deadline = time.monotonic() + ready_timeout
        while port and not port_is_open(port):
            if process.poll() is not None:
                raise CannotMeasure(
                    f"the backend ended with code {process.returncode} before port {port} opened, see {log}"
                )
            if time.monotonic() > deadline:
                raise CannotMeasure(f"port {port} did not open within {ready_timeout:g} s, see {log}")
            time.sleep(0.1)
        yield process
    finally:
        stop(process)


def read_marks(path: Path, start: float) -> list[tuple[float, str]]:
    """Reads lines of "<Unix time in seconds> <label>" and gives the times from the start of the run."""
    marks = []
    for line in path.read_text().splitlines():
        stamp, _, label = line.strip().partition(" ")
        with contextlib.suppress(ValueError):
            marks.append((max(0.0, float(stamp) - start), label.strip()))
    return sorted(marks, key=lambda mark: mark[0])  # marks of the same time keep their order


def record(
    target,
    scenario: list[str] | None,
    interval: float = 0.1,
    duration: float | None = None,
    label: str = "",
    settle: float = 0.0,
    scenario_log: Path | None = None,
    **options,
) -> Run:
    """Samples `target` (a psutil.Process) until the scenario command ends, the target ends, `duration`
    passes or Ctrl-C. Samples go on for `settle` seconds after the scenario ends. Other options go to
    Popen for the scenario."""
    sampler = Sampler(target)
    first = sampler.sample()
    if first is None:
        raise CannotMeasure("the process to record has ended")
    with tempfile.TemporaryDirectory() as folder:
        marks_path = Path(folder) / "marks"
        marks_path.touch()
        run = Run(label=label, start=time.time(), command=shlex.join(scenario) if scenario else "")
        origin = last_time = time.monotonic()
        last_cpu = first[0]
        child = None
        if scenario:
            child = launch(scenario, scenario_log, env={**os.environ, MARKS_ENV: str(marks_path)}, **options)
        try:
            marked = 0
            while True:
                due = time.monotonic() + interval
                at_mark = False
                while time.monotonic() < due and not at_mark:
                    if child is None or run.scenario_end is not None:
                        time.sleep(max(0.0, due - time.monotonic()))
                        continue
                    if child.poll() is not None:
                        run.exit_code, run.scenario_end = child.returncode, time.monotonic() - origin
                        run.status = "ok" if run.exit_code == 0 else "failed"
                    time.sleep(0.002)
                    # Read the counters as soon as a step starts or ends.
                    at_mark = marks_path.stat().st_size > marked
                marked = marks_path.stat().st_size
                now, sample = time.monotonic(), sampler.sample()
                if sample is None:
                    if scenario:  # also in the settle time
                        run.status = "died"
                    break
                cpu, system, rss, disk, requested = sample
                run.times.append(now - origin)
                too_close = at_mark and now - last_time < 0.05  # the CPU % would be noise
                run.cpu.append(None if too_close else max(0.0, 100 * (cpu - last_cpu) / (now - last_time)))
                run.cpu_seconds.append(cpu - first[0])
                run.system_seconds.append(system - first[1])
                run.memory.append(rss / MIB)
                run.disk.append(None if disk is None else (disk - (first[3] or 0)) / MIB)
                run.requested.append(None if requested is None else (requested - (first[4] or 0)) / MIB)
                if not too_close:
                    last_cpu, last_time = cpu, now
                if run.scenario_end is not None and now - origin - run.scenario_end >= settle:
                    break
                if duration is not None and now - origin >= duration:
                    break
        except KeyboardInterrupt:
            if scenario:
                run.status = "interrupted"
        finally:
            if child is not None:
                stop(child)
        run.marks = read_marks(marks_path, run.start)
    return run


def plane_loads(text: str) -> list[tuple[int, float]]:
    """The bytes, as the float32 pixels of the image cache, and the seconds of each large plane in a log."""
    found = re.findall(r"\[performance\] Load (\d+)x(\d+) .* to cache in ([\d.]+) ms", text)
    loads = [(4 * int(width) * int(height), float(ms) / 1000) for width, height, ms in found]
    return [(plane, seconds) for plane, seconds in loads if plane >= SMALLEST_PLANE and seconds > 0]


def read_log(run: Run, log: Path, messages: list[str]) -> None:
    """Takes the speed of loading a plane, and marks for some protocol messages, from the backend's output."""
    text = log.read_text(errors="replace")
    loads = [plane / MIB / seconds for plane, seconds in plane_loads(text)]
    run.load_speed = statistics.median(loads) if loads else None
    if not messages:
        return
    found = re.findall(r"^\[(\S+ [\d:.]+)Z\].*\[protocol\] (?:<==|==>) (\w+)", text, re.MULTILINE)
    marks = [
        (datetime.fromisoformat(stamp).replace(tzinfo=UTC).timestamp() - run.start, name)
        for stamp, name in found
        if name in messages
    ]
    if not marks:
        warn("no message to mark: start the backend with --log_protocol_messages --verbosity 5")
    run.marks = sorted(run.marks + [mark for mark in marks if mark[0] >= 0], key=lambda mark: mark[0])


# ---------------------------------------------------------------------------------------------------
# Page cache: a file that is in it is not read from the disk again


def image_files(path: Path) -> list[Path]:
    """The file, or the files of an image that is a folder, such as a CASA image or a Zarr store."""
    if not path.exists():
        raise CannotMeasure(f"{path} does not exist")
    return [file for file in sorted(path.rglob("*")) if file.is_file()] if path.is_dir() else [path]


@contextlib.contextmanager
def mapped(path: Path, size: int):
    """The C library and the address of a read-only mapping of a file, which does not read the file."""
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, *[ctypes.c_int] * 3, ctypes.c_longlong]
    libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    libc.msync.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    libc.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p]
    with path.open("rb") as file:
        address = libc.mmap(None, size, mmap.PROT_READ, mmap.MAP_SHARED, file.fileno(), 0)
    if address == ctypes.c_void_p(-1).value:
        raise CannotMeasure(f"cannot map {path}: {os.strerror(ctypes.get_errno())}")
    try:
        yield libc, address
    finally:
        libc.munmap(address, size)


def cached_part(image: Path, first: float = math.inf) -> float | None:
    """The part of an image, or of the first bytes of its files, in the page cache: 0 to 1, or None if the
    system does not tell."""
    pages = resident = 0
    for file in image_files(image):
        size = min(file.stat().st_size, first)
        if size == 0:
            continue
        # Linux says that every page is resident if the user neither owns nor can write the file.
        if sys.platform != "darwin" and file.stat().st_uid != os.geteuid() and not os.access(file, os.W_OK):
            return None
        with mapped(file, size) as (libc, address):
            states = ctypes.create_string_buffer(math.ceil(size / mmap.PAGESIZE))
            if libc.mincore(address, size, states) != 0:
                return None
            pages += len(states)
            resident += sum(state & 1 for state in states.raw)
    return resident / pages if pages else None


def drop_from_cache(image: Path) -> None:
    for file in image_files(image):
        size = file.stat().st_size
        if size == 0:
            continue
        if sys.platform == "darwin":
            with mapped(file, size) as (libc, address):
                libc.msync(address, size, 2)  # MS_INVALIDATE
        else:
            with file.open("rb") as opened:
                os.fsync(opened.fileno())  # pages that are not written yet would stay
                os.posix_fadvise(opened.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)


def read_file(path: Path, size: int | None = None) -> int:
    """Reads a file, or its first bytes, in blocks of 4 MiB."""
    done, block = 0, bytearray(4 * MIB)
    with path.open("rb", buffering=0) as file:
        while size is None or done < size:
            view = memoryview(block)[: len(block) if size is None else min(len(block), size - done)]
            count = file.readinto(view)
            if not count:
                break
            done += count
    return done


def prepare_image(image: Path | None, cache: str) -> tuple[float | None, float | None]:
    """Sets the cache state of the image before a run, and gives its size in MiB and its part in the cache."""
    if image is None:
        return None, None
    if cache == "cold":
        drop_from_cache(image)
    elif cache == "warm":
        for file in image_files(image):
            read_file(file)
    check_cache(image, cache)
    return sum(file.stat().st_size for file in image_files(image)) / MIB, cached_part(image)


def check_cache(image: Path, cache: str, first: float = math.inf) -> None:
    """Fails if the image is not in the cache state that was asked for."""
    part = cached_part(image, first)
    if cache != "keep" and part is None:
        warn(f"cannot check the page cache: you neither own nor can write {image}")
    elif (cache == "cold" and part > 0.01) or (cache == "warm" and part < 0.99):
        raise CannotMeasure(f"{part:.0%} of {image} is in the page cache, with --cache {cache}")


def plain_read(file: Path, cache: str, size: int | None = None, runs: int = 5) -> tuple[int, float]:
    """Bytes and seconds of reading a file, or its first bytes, from the disk or the page cache. It is the
    fastest of some reads, since other work on the machine can only slow a read down."""
    seconds = []
    for _ in range(runs):
        if cache == "cold":
            drop_from_cache(file)
        else:
            read_file(file, size)
        check_cache(file, cache, size or math.inf)
        start = time.perf_counter()
        done = read_file(file, size)
        seconds.append(time.perf_counter() - start)
    return done, min(seconds)


def measure_limits(image: Path | None, runs: list[Run], logs: list[Path]) -> None:
    """Sets the speeds of a plain read of one plane, 1 GiB at most, if the runs loaded one from a file."""
    loads = [load for log in logs for load in plane_loads(log.read_text(errors="replace"))]
    if image is None or not image.is_file() or not loads:
        return
    size = min(2**30, max(plane for plane, _ in loads))
    try:
        speeds = [
            done / MIB / seconds for done, seconds in (plain_read(image, cache, size) for cache in ("cold", "warm"))
        ]
    except CannotMeasure as error:
        warn(f"no speed of a plain read: {error}")
        return
    for run in runs:
        run.disk_speed, run.cache_speed = speeds


# ---------------------------------------------------------------------------------------------------
# Files

CSV_COLUMNS = {
    "time_s": "times",
    "cpu_percent": "cpu",
    "cpu_s": "cpu_seconds",
    "system_s": "system_seconds",
    "memory_mib": "memory",
    "disk_mib": "disk",
    "requested_mib": "requested",
}
CSV_FIELDS = {
    "label": str,
    "start": float,
    "command": str,
    "status": str,
    "exit_code": int,
    "scenario_end": float,
    "image_mib": float,
    "cached": float,
    "load_speed": float,
    "disk_speed": float,
    "cache_speed": float,
}


def write_run(run: Run, path: Path) -> None:
    with path.open("w", newline="") as file:
        file.write(f"# carta-usage {VERSION}\n")
        for name in CSV_FIELDS:
            value = getattr(run, name)
            if value not in (None, ""):
                # A command can hold line breaks, as python -c can: keep it on one line.
                file.write(f"# {name} {' '.join(str(value).splitlines())}\n")
        for when, label in run.marks:
            file.write(f"# mark {when:.3f} {label}\n")
        writer = csv.writer(file)
        writer.writerow(CSV_COLUMNS)
        for row in zip(*(getattr(run, name) for name in CSV_COLUMNS.values())):
            writer.writerow(["" if value is None else f"{value:.3f}" for value in row])


def read_run(path: Path) -> Run:
    run = Run(label=path.stem)
    rows = []
    for line in path.read_text().splitlines():
        if line.startswith("#"):
            key, _, value = line[1:].strip().partition(" ")
            if key in CSV_FIELDS:
                setattr(run, key, CSV_FIELDS[key](value))
            elif key == "mark":
                when, _, label = value.partition(" ")
                run.marks.append((float(when), label))
        elif line.strip():
            rows.append(line)
    reader = csv.DictReader(rows)
    if reader.fieldnames != list(CSV_COLUMNS):
        raise CannotMeasure(f"{path} is not a recording of carta-usage {VERSION}")
    for row in reader:
        for column, name in CSV_COLUMNS.items():
            getattr(run, name).append(float(row[column]) if row[column] else None)
    return run


# ---------------------------------------------------------------------------------------------------
# Figures

COLUMNS = {
    "time": ("Time (s)", "{:.2f}"),  # until the scenario ends
    "cpu_time": ("CPU time (s)", "{:.2f}"),  # CPU seconds, all cores
    "system_time": ("of it in the kernel (s)", "{:.2f}"),
    "peak_cpu": ("Peak CPU (%)", "{:.0f}"),
    "start_memory": ("Start memory (MiB)", "{:.0f}"),
    "peak_memory": ("Peak memory (MiB)", "{:.0f}"),
    "end_memory": ("End memory (MiB)", "{:.0f}"),
    "disk_read": ("Read from disk (MiB)", "{:.0f}"),
    "requested_read": ("Read in all (MiB)", "{:.0f}"),
    "load_speed": ("Plane load speed (MiB/s)", "{:.0f}"),
    "load_share": ("Of a plain read in one thread (%)", "{:.0f}"),
}
STEP_COLUMNS = {
    "time_ms": ("time (ms)", "{:.0f}"),
    "cpu_time": ("CPU time (s)", "{:.2f}"),
    "system_time": ("of it in the kernel (s)", "{:.2f}"),
    "disk_read": ("from disk (MiB)", "{:.0f}"),
    "requested_read": ("read in all (MiB)", "{:.0f}"),
    "peak_memory": ("peak memory (MiB)", "{:.0f}"),
    "end_memory": ("memory at the end (MiB)", "{:.0f}"),
}


def figures(run: Run) -> dict[str, float | None]:
    if not run.times:
        raise CannotMeasure(f"{run.label} has no samples")
    return {
        "time": run.times[-1] if run.scenario_end is None else run.scenario_end,
        "cpu_time": run.cpu_seconds[-1],
        "system_time": run.system_seconds[-1],
        "peak_cpu": max((cpu for cpu in run.cpu if cpu is not None), default=0.0),
        "start_memory": run.memory[0],
        "peak_memory": max(run.memory),
        "end_memory": run.memory[-1],
        "disk_read": run.disk[-1],
        "requested_read": run.requested[-1],
        "load_speed": run.load_speed,
        "load_share": 100 * run.load_speed / limit(run) if run.load_speed and limit(run) else None,
    }


def spans(run: Run) -> list[tuple[str, float, float]]:
    """Name, start and end of each step. A step ends at the next mark, or with the scenario."""
    last = run.times[-1] if run.scenario_end is None else run.scenario_end
    ends = [when for when, _ in run.marks[1:]] + [last]
    seen: dict[str, int] = {}
    result = []
    for (start, label), end in zip(run.marks, ends):
        if label:
            seen[label] = seen.get(label, 0) + 1
            result.append((label if seen[label] == 1 else f"{label} ({seen[label]})", start, max(start, end)))
    return result


def steps(run: Run) -> dict[str, dict[str, float | None]]:
    """The figures of each step, from the counts at its start and end."""

    def between(counts: list[float | None], start: float, end: float) -> float | None:
        return None if counts[-1] is None else count_at(run, counts, end, True) - count_at(run, counts, start, False)

    return {
        name: {
            "time_ms": 1000 * (end - start),
            "cpu_time": between(run.cpu_seconds, start, end),
            "system_time": between(run.system_seconds, start, end),
            "disk_read": between(run.disk, start, end),
            "requested_read": between(run.requested, start, end),
            "peak_memory": max(memory_during(run, start, end)),
            "end_memory": memory_during(run, start, end)[-1],
        }
        for name, start, end in spans(run)
    }


def memory_during(run: Run, start: float, end: float) -> list[float]:
    """The samples of a step, with the first one after its end, which is read at the mark there."""
    first = min(bisect.bisect_left(run.times, start), len(run.times) - 1)
    return run.memory[first : max(first, bisect.bisect_left(run.times, end)) + 1]


def count_at(run: Run, counts: list[float], when: float, is_end: bool) -> float:
    """The value of a count since the start, at the start or the end of a step.

    The sample at a mark comes some ms late. If the backend is idle on the other side of the mark, in a pause
    between steps, the nearest sample in that pause is exact. Otherwise, the value is on a line between the
    samples around the mark."""
    after = bisect.bisect_left(run.times, when)
    if is_end:
        pause = [mark for mark in run.marks if mark[0] == when and not mark[1]] or when == run.scenario_end
        following = min((mark for mark, _ in run.marks if mark > when), default=math.inf)
        if pause and after < len(run.times) and run.times[after] <= following:
            return counts[after]
    else:
        earlier = [mark for mark in run.marks if mark[0] < when]
        before = bisect.bisect_right(run.times, when) - 1
        if not earlier and before < 0:
            return 0.0
        if before >= 0 and (not earlier or (not earlier[-1][1] and run.times[before] >= earlier[-1][0])):
            return counts[before]
    if after == len(run.times):
        return counts[-1]
    start, low = (run.times[after - 1], counts[after - 1]) if after else (0.0, 0.0)
    return low + (counts[after] - low) * (when - start) / (run.times[after] - start)


def limit(run: Run) -> float | None:
    """The speed of a plain read in the cache state that the run started from, if that state is clear."""
    if run.cached is None or 0.01 < run.cached < 0.99:
        return None
    return run.disk_speed if run.cached <= 0.01 else run.cache_speed


def median_figures(runs: list[Run]) -> dict[str, float | None]:
    values = [figures(run) for run in runs]
    return {
        key: None if any(value[key] is None for value in values) else statistics.median(value[key] for value in values)
        for key in COLUMNS
    }


def markdown(rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join([lines[0], "|---" * len(rows[0]) + "|", *lines[1:]])


def table(runs: list[Run]) -> str:
    """Markdown tables, with one row for each run and one for each step."""
    values = [figures(run) for run in runs]
    known = [key for key in COLUMNS if any(value[key] is not None for value in values)]
    rows = [["Run", *(COLUMNS[key][0] for key in known)]]
    for run, value in zip(runs, values):
        cells = ["n/a" if value[key] is None else COLUMNS[key][1].format(value[key]) for key in known]
        rows.append([run.label if run.status == "ok" else f"{run.label} ({run.status})", *cells])
    parts = [markdown(rows)]
    if any(steps(run) for run in runs):
        rows = [["Run", "Step", *(title for title, _ in STEP_COLUMNS.values())]]
        for run in runs:
            for name, value in steps(run).items():
                cells = [
                    "n/a" if value[key] is None else form.format(value[key]) for key, (_, form) in STEP_COLUMNS.items()
                ]
                rows.append([run.label, name, *cells])
        parts.append(markdown(rows))
    return "\n\n".join(parts)


def compare_values(title: str, before: list[float | None], after: list[float | None]) -> dict | None:
    """Both medians, the difference, the lowest and highest value of each build, and whether these ranges
    are apart, with medians that differ by 1% or more (None with one run of a build). None if a value is
    unknown."""
    if None in before or None in after:
        return None
    low, high = statistics.median(before), statistics.median(after)
    apart = max(before) < min(after) or max(after) < min(before)
    apart = apart and abs(high - low) >= 0.01 * max(low, high)
    return {
        "title": title,
        "baseline": low,
        "change": high,
        "difference": high - low,
        "difference_percent": 100 * (high - low) / low if low else None,
        "baseline_range": [min(before), max(before)],
        "change_range": [min(after), max(after)],
        "ranges_apart": apart if min(len(before), len(after)) > 1 else None,
    }


def compare_figures(baseline: list[Run], change: list[Run]) -> dict[str, dict]:
    before, after = [figures(run) for run in baseline], [figures(run) for run in change]
    result = {}
    for key, (title, _) in COLUMNS.items():
        if key == "load_share" and cache_note(baseline + change):
            continue  # shares of different speeds
        values = compare_values(title, [value[key] for value in before], [value[key] for value in after])
        if values:
            result[key] = values
    return result


def compare_steps(baseline: list[Run], change: list[Run]) -> dict[str, dict[str, dict]]:
    """The same for the figures of each step that all runs have."""
    before, after = [steps(run) for run in baseline], [steps(run) for run in change]
    result = {}
    for name in before[0]:
        if not all(name in run for run in before + after):
            continue
        values = {
            key: compare_values(title, [run[name][key] for run in before], [run[name][key] for run in after])
            for key, (title, _) in STEP_COLUMNS.items()
        }
        result[name] = {key: value for key, value in values.items() if value}
    return result


def cache_note(runs: list[Run]) -> str | None:
    cached = [run.cached for run in runs if run.cached is not None]
    if not cached or max(cached) - min(cached) <= 0.01:
        return None
    return (
        f"The runs did not start alike: {min(cached):.0%} to {max(cached):.0%} of the image was in the page cache. "
        "Give --cache cold or --cache warm."
    )


def notes(good: dict[str, list[Run]], left_out: list[Run]) -> list[str]:
    result = []
    if left_out:
        result.append("Left out: " + ", ".join(f"{run.label} ({reason(run)})" for run in left_out) + ".")
    everything = [run for runs in good.values() for run in runs]
    if cache_note(everything):
        result.append(cache_note(everything))
    names = [set(steps(run)) for run in everything]
    if names and set.union(*names) != set.intersection(*names):
        missing = sorted(set.union(*names) - set.intersection(*names))
        result.append(f"Steps that not all runs have: {', '.join(missing)}.")
    return result


def comparison(baseline: list[Run], change: list[Run], names: list[str], remarks: list[str]) -> str:
    """Markdown tables of the whole runs and of the steps."""

    def row(title: str, form, values: dict) -> list[str]:
        smaller, larger = sorted((values["baseline"], values["change"]))
        difference = "n/a"
        if float(form(values["baseline"])):  # a percentage of almost nothing says nothing
            difference = f"{values['difference_percent']:+.1f}%"
        if float(form(smaller)) and larger >= 2 * smaller:
            difference += f" ({larger / smaller:.{0 if larger >= 10 * smaller else 1}f}x)"
        return [
            title,
            form(values["baseline"]),
            form(values["change"]),
            difference,
            {True: "yes", False: "no", None: "n/a"}[values["ranges_apart"]],
            *(f"{form(low)} to {form(high)}" for low, high in (values["baseline_range"], values["change_range"])),
        ]

    heads = [f"{name} (median of {len(runs)})" for name, runs in zip(names, (baseline, change))]
    heads += ["Difference", "Ranges apart", *(f"{name} range" for name in names)]
    whole = [
        row(value["title"], COLUMNS[key][1].format, value) for key, value in compare_figures(baseline, change).items()
    ]
    parts = [markdown([["Whole run", *heads], *whole])]
    rows = [
        row(f"{name}: {value['title']}", STEP_COLUMNS[key][1].format, value)
        for name, values in compare_steps(baseline, change).items()
        for key, value in values.items()
        # Leave out what is shown as 0 in all runs.
        if float(STEP_COLUMNS[key][1].format(max(value["baseline_range"][1], value["change_range"][1])))
    ]
    if rows:
        parts.append(markdown([["Step", *heads], *rows]))
    return "\n\n".join(parts + remarks)


def reason(run: Run) -> str:
    if run.status == "died":
        return "the backend ended during the scenario"
    return f"the scenario failed with code {run.exit_code}" if run.status == "failed" else run.status


# ---------------------------------------------------------------------------------------------------
# Chart

COLORS = ["#257de0", "#f47230", "#4a3aa7", "#1a9e74", "#b8860b", "#c2408f"]
INK, MUTED, GRID = "#222222", "#6b6b6b", "#e6e6e6"


def typical_first(runs: list[Run]) -> list[Run]:
    """The runs, with the one whose time is nearest to the median time first."""
    middle = median_figures(runs)["time"]
    return sorted(runs, key=lambda run: abs(figures(run)["time"] - middle))


def headline(runs: list[Run]) -> str:
    """The main figures of a build in one line."""
    values = median_figures(runs)
    text = f"{values['time']:.2f} s, CPU {values['cpu_time']:.2f} s, "
    text += f"memory peak {values['peak_memory']:.0f}, end {values['end_memory']:.0f} MiB"
    return text if values["disk_read"] is None else f"{text}, {values['disk_read']:.0f} MiB from disk"


def footnote(groups: list[tuple[str, list[Run]]]) -> str:
    """What the figures above the chart are, and the state of the page cache."""
    counts = [len(runs) for _, runs in groups]
    number = str(counts[0]) if len(set(counts)) == 1 else " and ".join(map(str, counts))
    notes = (
        [f"Medians of {number} runs. Thick: the run with the median time, thin: the others."] if max(counts) > 1 else []
    )
    cached = [run.cached for _, runs in groups for run in runs]
    if None not in cached:
        low, high = f"{min(cached):.0%}", f"{max(cached):.0%}"
        notes.append(f"In the page cache before a run: {low if low == high else f'{low} to {high}'} of the image.")
    return " ".join(notes)


def plot(groups: list[tuple[str, list[Run]]], output: Path, title: str | None = None) -> None:
    """Draws the groups of runs over each other in one color each: CPU, memory and, if known, the MiB read.
    The typical run of a group is a thick line, its others are thin. If all runs have steps, time starts at
    the first step, since scenarios do not start equally fast, and a row above the panels shows the steps of
    each group's typical run. Bars below them give the time of each step and the speed of loading a plane."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if len(groups) > len(COLORS):
        raise CannotMeasure(f"a chart can show {len(COLORS)} runs at most")
    groups = [(name, typical_first(runs)) for name, runs in groups]
    everything = [run for _, runs in groups for run in runs]
    panels = [("cpu", "CPU (%, 100 = one core)"), ("memory", "Memory, resident (MiB)")]
    if any(run.disk[-1] or run.requested[-1] for run in everything):  # not if nothing was read
        panels.append(("disk", "Read since the start (MiB), from disk"))
        if any(run.requested[-1] is not None for run in everything):
            panels[-1] = ("disk", "Read since the start (MiB): solid from disk, dashed in all, with the page cache")
    from_step = all(spans(run) for run in everything)
    zero = {id(run): run.marks[0][0] if from_step else 0.0 for run in everything}
    end = max(run.times[-1] - zero[id(run)] for run in everything)
    if from_step:  # little of the time after the last step
        end = min(end, 1.08 * max(spans(run)[-1][2] - zero[id(run)] for run in everything if spans(run)))
    note = footnote(groups)
    width, header = 9.0, 0.3 * bool(title) + 0.24 * (len(groups) + bool(note)) + 0.35
    lanes = 0.2 * len(groups) + 0.1 if from_step else 0
    blocks = [block for block in (step_bars(groups), speed_bars(groups)) if block[1]]
    heights = [0.24 * len(bars) + 0.45 for _, bars in blocks]
    height = header + lanes + 1.75 * len(panels) + 0.45 + sum(heights)
    figure, axes = plt.subplots(len(panels), 1, figsize=(width, height), sharex=True)
    top, bottom = 1 - (header + lanes) / height, (0.45 + sum(heights)) / height
    figure.subplots_adjust(left=0.08, right=0.98, top=top, bottom=bottom, hspace=0.3)
    base = sum(heights)
    for (heading, bars), block_height in zip(blocks, heights):
        base -= block_height
        draw_bars(figure.add_axes([0.24, (base + 0.08) / height, 0.74, (block_height - 0.43) / height]), heading, bars)
    for axis, (name, heading) in zip(axes, panels):
        for color, (_, runs) in zip(COLORS, groups):
            for index, run in enumerate(runs):
                style = {"color": color, "linewidth": 0.7 if index else 1.7, "alpha": 0.6 if index else 1}
                times = [when - zero[id(run)] for when in run.times]
                points = [(when, value) for when, value in zip(times, getattr(run, name)) if value is not None]
                axis.plot([when for when, _ in points], [value for _, value in points], **style)
                if name == "disk" and run.requested[-1] is not None:
                    axis.plot(times, run.requested, linestyle="--", **style)
        axis.set_title(heading, loc="left", fontsize=10, color=INK, pad=4)
        axis.grid(True, axis="y", color=GRID, linewidth=0.8)
        axis.tick_params(colors=MUTED)
        for side, spine in axis.spines.items():
            spine.set_visible(side in ("left", "bottom"))
            spine.set_color("#bbbbbb")
        axis.set_xlim(0, end)
        axis.set_ylim(0, max(axis.get_ylim()[1], 1))
    axes[-1].set_xlabel("time since the first step (s)" if from_step else "time (s)", color=INK)
    size = everything[0].image_mib
    if len(panels) == 3 and size:
        axes[2].set_ylim(0, max(axes[2].get_ylim()[1], size * 1.25))
        axes[2].axhline(size, color=MUTED, linewidth=0.8, linestyle=":")
        axes[2].text(end, size, "size of the image ", va="bottom", ha="right", fontsize=8.5, color=MUTED)
    if from_step:
        area = [0.08, top + 0.27 / height, 0.9, (lanes - 0.1) / height]
        draw_lanes(figure.add_axes(area), axes, [runs[0] for _, runs in groups], end)

    if title:
        figure.text(0.08, 1 - 0.1 / height, title, va="top", fontsize=11.5, color=INK, weight="bold")
    line = 1 - (0.3 * bool(title) + 0.12) / height
    left = 0.115 + 0.0095 * max(len(name) for name, _ in groups)
    for color, (name, runs) in zip(COLORS, groups):
        figure.text(0.08, line, f"■ {name}", va="top", fontsize=9.5, color=color, weight="bold")
        figure.text(left, line, headline(runs), va="top", fontsize=9.5, color=INK)
        line -= 0.24 / height
    figure.text(0.08, line, note, va="top", fontsize=8.5, color=MUTED)
    figure.savefig(output, dpi=110)
    plt.close(figure)


def step_bars(groups: list[tuple[str, list[Run]]]) -> tuple[str, list[tuple[str, float, str, str]]]:
    """A heading, and the name, length, color and text of a bar for each step and group: the median time."""
    found = [[steps(run) for run in runs] for _, runs in groups]
    names = [name for name in found[0][0] if all(name in run for runs in found for run in runs)]
    disks = [run[name]["disk_read"] for name in names for runs in found for run in runs]
    show_disk = None not in disks and max(disks, default=0) >= 0.5
    bars = []
    for number, name in enumerate(names, 1):
        first = None
        for color, runs in zip(COLORS, found):
            time_ms = statistics.median(run[name]["time_ms"] for run in runs)
            text = f"{time_ms:,.0f} ms"
            if show_disk:
                text += f", {statistics.median(run[name]['disk_read'] for run in runs):,.0f} MiB from disk"
            if first and time_ms and not 0.9 < first / time_ms < 1.1:
                text += f", {first / time_ms:.{0 if first >= 10 * time_ms else 1}f}x as fast"
            bars.append((f"{number} {name}" if first is None else "", time_ms, color, text))
            first = first or time_ms
    return "Time of each step", bars if len(bars) <= 30 else []


def speed_bars(groups: list[tuple[str, list[Run]]]) -> tuple[str, list[tuple[str, float, str, str]]]:
    """The same for the speed of loading a plane, with the plain reads, if the speeds of all groups are known."""
    heading = "Speed of loading a plane, and of a plain read of as many bytes in one thread"
    bars = []
    mixed = cache_note([run for _, runs in groups for run in runs])
    for color, (name, runs) in zip(COLORS, groups):
        values = median_figures(runs)
        if values["load_speed"] is None:
            return heading, []
        share, source = values["load_share"], "disk" if (runs[0].cached or 0) <= 0.01 else "page cache"
        note = "" if share is None or mixed else f", {share:.0f}% of the plain read from the {source}"
        bars.append((name, values["load_speed"], color, f"{values['load_speed']:,.0f} MiB/s{note}"))
    first = groups[0][1][0]
    for name, speed in (("plain read, disk", first.disk_speed), ("plain read, page cache", first.cache_speed)):
        if speed is not None:
            bars.append((name, speed, "#a8a8a8", f"{speed:,.0f} MiB/s"))
    return heading, bars


def draw_bars(axis, heading: str, bars: list[tuple[str, float, str, str]]) -> None:
    longest = max(length for _, length, _, _ in bars) or 1
    for row, (_, length, color, text) in enumerate(bars):
        axis.barh(row, length, height=0.7, color=color)
        inside = length > 0.55 * longest  # no room at the right of a long bar
        place = {"ha": "right" if inside else "left", "color": "white" if inside and color in COLORS else INK}
        axis.text(length + longest * (-0.01 if inside else 0.01), row, text, va="center", fontsize=9, **place)
    axis.set_yticks(range(len(bars)), [name for name, *_ in bars], fontsize=9, color=INK)
    axis.set_xticks([])
    axis.set_xlim(0, longest)
    axis.set_ylim(len(bars) - 0.5, -0.5)
    axis.tick_params(length=0)
    axis.set_title(heading, loc="left", fontsize=10, color=INK, pad=4)
    for side, spine in axis.spines.items():
        spine.set_visible(side == "left")
        spine.set_color("#bbbbbb")


def draw_lanes(lane, axes, runs: list[Run], end: float) -> None:
    """A row for each run with its steps, with their names where these fit and else only the numbers that the
    bars below have too, and a line in the panels at each start."""
    character = end * 0.0085  # the width of a letter on the time axis, about
    for row, (color, run) in enumerate(zip(COLORS, runs)):
        zero = run.marks[0][0]
        parts = [(name, start - zero, until - zero) for name, start, until in spans(run)]
        for index, (name, start, until) in enumerate(parts):
            lane.barh(
                row, max(until - start, end * 0.002), left=start, height=0.8, color=color, alpha=0.35, linewidth=0
            )
            lane.plot([start, start], [row - 0.4, row + 0.4], color="white", linewidth=1.5)
            for axis in axes:
                axis.axvline(start, color=color, linewidth=0.8, linestyle=":", alpha=0.7, zorder=0)
            text = f"{index + 1} {name}"
            if (len(text) + 1) * character > until - start:
                text = str(index + 1)
            lane.text(start + character / 2, row, text, va="center", fontsize=8.5, color=INK)
    lane.set_xlim(0, end)
    lane.set_ylim(len(runs) - 0.5, -0.5)
    lane.axis("off")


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


@functools.cache  # the same warning once
def warn(text: str) -> None:
    print(f"carta-usage: {text}", file=sys.stderr)


def run_json(run: Run) -> dict:
    """A run without its samples."""
    samples = set(CSV_COLUMNS.values())
    return {
        **{key: value for key, value in asdict(run).items() if key not in samples},
        "figures": figures(run),
        "steps": steps(run),
    }


def exit_code(runs: list[Run]) -> int:
    states = {run.status for run in runs}
    return 130 if "interrupted" in states else 2 if "died" in states else 1 if "failed" in states else 0


def command_record(args) -> int:
    import psutil

    if not (args.pid or args.port or args.launch):
        raise CannotMeasure("give --pid, --port or --launch")
    label = args.label or args.output.stem

    def measure(target) -> Run:
        size, cached = prepare_image(args.image, args.cache)
        # The scenario writes to stderr then, to keep its output out of the JSON.
        options = {"stdout": 2} if args.json and args.scenario else {}
        run = record(target, args.scenario, args.interval, args.duration, label, args.settle, **options)
        run.image_mib, run.cached = size, cached
        return run

    if args.launch:
        log = args.output.with_suffix(".log")
        with backend(args.launch, args.port, args.ready_timeout, log) as process:
            run = measure(psutil.Process(process.pid))
        read_log(run, log, args.mark_messages)
        measure_limits(args.image, [run], [log])
    else:
        try:
            run = measure(psutil.Process(args.pid) if args.pid else find_listener(args.port))
        except psutil.NoSuchProcess as error:
            raise CannotMeasure(f"there is no process {args.pid}") from error
    write_run(run, args.output)
    if run.status == "interrupted":
        warn("interrupted")
        return exit_code([run])
    print(json.dumps(run_json(run), indent=2) if args.json else table([run]))
    if run.status != "ok":
        warn(reason(run))
    return exit_code([run])


def command_plot(args) -> int:
    runs = [read_run(path) for path in args.runs]
    if args.label and len(args.label) != len(runs):
        raise CannotMeasure("give one --label for each run")
    plot(
        [(label, [run]) for label, run in zip(args.label or [run.label for run in runs], runs)], args.output, args.title
    )
    print(f"Wrote {args.output}")
    return 0


def command_summary(args) -> int:
    runs = [read_run(path) for path in args.runs]
    print(json.dumps([run_json(run) for run in runs], indent=2) if args.json else table(runs))
    return 0


def command_compare(args) -> int:
    import psutil

    if not args.scenario:
        raise CannotMeasure("give the scenario command after --")
    folder = args.output_dir
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.glob("baseline-*")) or any(folder.glob("change-*")):
        raise CannotMeasure(f"{folder} holds an earlier comparison: give another folder")
    runs: dict[str, list[Run]] = {build: [] for build in BUILDS}
    for index in range(1, args.runs + 1):
        # Alternate the builds, so that a slow drift of the machine falls on both.
        for build in BUILDS if index % 2 else reversed(BUILDS):
            name = f"{build}-{index}"
            log = folder / f"{name}.log"
            with backend(getattr(args, build), args.port, args.ready_timeout, log) as process:
                size, cached = prepare_image(args.image, args.cache)
                run = record(
                    psutil.Process(process.pid),
                    args.scenario,
                    args.interval,
                    label=name,
                    settle=args.settle,
                    scenario_log=folder / f"{name}.scenario.log",
                )
            run.image_mib, run.cached = size, cached
            read_log(run, log, args.mark_messages)
            write_run(run, folder / f"{name}.csv")
            if run.status == "interrupted":
                warn("interrupted")
                return exit_code([run])
            runs[build].append(run)
            if not args.json:
                print(f"{name}: {reason(run)}", flush=True)
            if run.status != "ok":
                warn(f"{name}: {reason(run)}, see {folder / name}.log and {folder / name}.scenario.log")
    # After all runs, since it changes the page cache.
    everything = [run for build in BUILDS for run in runs[build]]
    measure_limits(args.image, everything, [folder / f"{run.label}.log" for run in everything])
    for run in everything:
        write_run(run, folder / f"{run.label}.csv")
    good = {build: [run for run in runs[build] if run.status == "ok"] for build in BUILDS}
    left_out = [run for build in BUILDS for run in runs[build] if run.status != "ok"]
    code = exit_code(left_out)
    names = [args.baseline_label, args.change_label]
    remarks = notes(good, left_out)
    summary = {
        "exit_code": code,
        "baseline": {"label": names[0], "command": args.baseline, "runs": len(good["baseline"])},
        "change": {"label": names[1], "command": args.change, "runs": len(good["change"])},
        "scenario": shlex.join(args.scenario),
        "left_out": [{"run": run.label, "reason": reason(run)} for run in left_out],
        "plain_read_mib_per_s": {"disk": everything[0].disk_speed, "page_cache": everything[0].cache_speed},
        "notes": remarks,
        "figures": {},
        "steps": {},
    }
    report = "No comparison: every run of a build was left out."
    if all(good.values()):
        summary["figures"] = compare_figures(good["baseline"], good["change"])
        summary["steps"] = compare_steps(good["baseline"], good["change"])
        report = comparison(good["baseline"], good["change"], names, remarks)
        title = args.title or "Baseline and change"
        plot(list(zip(names, good.values())), folder / "comparison.png", title)
    (folder / "comparison.md").write_text(report + "\n")
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2) if args.json else f"\n{report}\n\nWrote {folder}")
    return code


def command_read_speed(args) -> int:
    if not args.file.is_file():
        raise CannotMeasure(f"{args.file} is not a file")
    size = round(args.size * MIB) if args.size else None
    result = {}
    for cache in ("cold", "warm"):
        done, seconds = plain_read(args.file, cache, size, args.runs)
        result[cache] = {"mib": done / MIB, "ms": 1000 * seconds, "mib_per_s": done / MIB / seconds}
    if args.json:
        print(json.dumps(result, indent=2))
        return 0
    rows = [["Plain read", "Size (MiB)", f"Time (ms, fastest of {args.runs})", "Speed (MiB/s)"]]
    for cache, name in (("cold", "from the disk"), ("warm", "from the page cache")):
        rows.append(
            [name, *(f"{result[cache][key]:.{digits}f}" for key, digits in (("mib", 0), ("ms", 1), ("mib_per_s", 0)))]
        )
    print(markdown(rows))
    return 0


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


def positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def parser() -> argparse.ArgumentParser:
    description, _, codes = __doc__.partition("\n\n")
    main = argparse.ArgumentParser(description=description, epilog=codes.strip().splitlines()[-1])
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
        sub.add_argument("--image", type=Path, help="the image that the scenario reads, to report its cache state")
        sub.add_argument(
            "--cache",
            choices=["keep", "cold", "warm"],
            default="keep",
            help="before a run, drop --image from the page cache (cold) or read it once (warm)",
        )
        sub.add_argument(
            "--mark-messages",
            type=lambda text: text.split(","),
            default=[],
            metavar="NAME,...",
            help="mark these protocol messages of the backend's output, such as OPEN_FILE,CLOSE_FILE",
        )
        as_json(sub)

    def as_json(sub):
        sub.add_argument("--json", action="store_true", help="print JSON instead of a table")

    sub = commands.add_parser(
        "record", help="record a process while a scenario runs", description="Usage: record [options] [-- scenario]"
    )
    sub.add_argument("--pid", type=int, help="the process to record")
    sub.add_argument("--port", type=int, help="the port the process listens on: finds it, or waits for --launch")
    sub.add_argument("--launch", help="a command that starts the process to record; it is stopped at the end")
    sub.add_argument("--duration", type=float, help="without a scenario, stop after this many seconds")
    sub.add_argument("--label", help="the name of the run in charts and tables (default: the file name)")
    sub.add_argument("-o", "--output", type=Path, required=True, help="the CSV file to write")
    sampling(sub)
    sub.set_defaults(handler=command_record)

    sub = commands.add_parser("plot", help="draw runs over each other")
    sub.add_argument("runs", type=Path, nargs="+", help="CSV files from record or compare")
    sub.add_argument("--label", action="append", help="a name for each run, in order (default: its label)")
    sub.add_argument("--title", help="a title above the chart")
    sub.add_argument("-o", "--output", type=Path, required=True, help="the image to write, such as runs.png or .svg")
    sub.set_defaults(handler=command_plot)

    sub = commands.add_parser("summary", help="print the figures of runs")
    sub.add_argument("runs", type=Path, nargs="+", help="CSV files from record or compare")
    as_json(sub)
    sub.set_defaults(handler=command_summary)

    sub = commands.add_parser(
        "compare",
        help="run a scenario on two builds, alternately",
        description="Usage: compare --baseline CMD --change CMD --port N [options] -- scenario",
    )
    sub.add_argument("--baseline", required=True, help="the command that starts the baseline backend")
    sub.add_argument("--change", required=True, help="the command that starts the changed backend")
    sub.add_argument("--baseline-label", default="Baseline", help="its name in the report, such as a commit")
    sub.add_argument("--change-label", default="Change", help="its name in the report, such as a commit")
    sub.add_argument("--port", type=int, required=True, help="the port both backends listen on")
    sub.add_argument("--runs", type=positive, default=3, help="runs of each build (default 3)")
    sub.add_argument("--title", help="a title above the chart")
    sub.add_argument("-o", "--output-dir", type=Path, required=True, help="a new folder for the runs and the report")
    sampling(sub)
    sub.set_defaults(handler=command_compare)

    sub = commands.add_parser("read-speed", help="time a plain read of a file, from the disk and from the page cache")
    sub.add_argument("file", type=Path, help="the file to read")
    sub.add_argument("--size", type=float, help="MiB to read, such as the size of one plane (default: the whole file)")
    sub.add_argument("--runs", type=positive, default=5, help="reads of each kind (default 5)")
    as_json(sub)
    sub.set_defaults(handler=command_read_speed)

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
    main_parser = parser()
    args = main_parser.parse_args(options)
    args.scenario = scenario
    if getattr(args, "cache", "keep") != "keep" and args.image is None:
        main_parser.error("--cache needs --image")
    if getattr(args, "mark_messages", None) and not (args.command == "compare" or args.launch):
        main_parser.error("--mark-messages needs --launch")
    if args.command == "record" and args.duration and scenario:
        main_parser.error("--duration is for a recording without a scenario")
    # As for Ctrl-C, stop the backend that this tool started.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        return args.handler(args)
    except CannotMeasure as error:
        warn(str(error))
        return 2
    except KeyboardInterrupt:
        warn("interrupted")
        return 130


if __name__ == "__main__":
    sys.exit(main())
