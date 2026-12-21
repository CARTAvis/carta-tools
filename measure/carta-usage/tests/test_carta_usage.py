# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

import importlib.util
import json
import os
import shlex
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import psutil
import pytest

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "carta-usage.py"
FAKE_SERVER = HERE / "fake_server.py"

spec = importlib.util.spec_from_file_location("carta_usage", SCRIPT)
carta_usage = importlib.util.module_from_spec(spec)
sys.modules["carta_usage"] = carta_usage
spec.loader.exec_module(carta_usage)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def server(port: int, mb: int = 0, *more) -> str:
    return shlex.join([sys.executable, str(FAKE_SERVER), "--port", str(port), "--mb", str(mb), *map(str, more)])


def sleep(seconds: float) -> list[str]:
    """A scenario that takes some time."""
    return ["--", sys.executable, "-c", f"import time; time.sleep({seconds})"]


def a_run(label="run", **values):
    samples = {"times": [1, 2], "cpu": [100, 100], "cpu_seconds": [1, 2], "memory": [50, 60]}
    samples |= {"disk": [None] * 2, "requested": [None] * 2}
    values.setdefault("system_seconds", [seconds / 4 for seconds in values.get("cpu_seconds", samples["cpu_seconds"])])
    return carta_usage.Run(label=label, **{**samples, **values})


# A scenario that marks two steps, as an ICD-RxJS test does through CARTA_USAGE_MARKS.
SCENARIO = [
    sys.executable,
    "-c",
    (
        "import os, time\n"
        "def mark(label):\n"
        "    with open(os.environ['CARTA_USAGE_MARKS'], 'a') as file:\n"
        "        file.write(f'{time.time()} {label}\\n')\n"
        "time.sleep(0.5); mark('first step'); time.sleep(0.5); mark('second step'); time.sleep(0.3)"
    ),
]


def test_record_launches_the_process_and_reads_the_marks(tmp_path):
    port = free_port()
    output = tmp_path / "run.csv"
    code = carta_usage.main(
        ["record", "--launch", server(port, 200), "--port", str(port), "--settle", "0.5", "-o", str(output), "--"]
        + SCENARIO
    )
    assert code == 0
    run = carta_usage.read_run(output)
    assert run.label == "run"
    assert [label for _, label in run.marks] == ["first step", "second step"]
    first, second = (when for when, _ in run.marks)
    assert 0.3 < first < second < run.scenario_end
    values = carta_usage.figures(run)
    assert values["peak_memory"] > 200
    assert values["time"] == run.scenario_end
    assert run.times[-1] - run.scenario_end >= 0.5  # samples go on, but do not count as time of the scenario
    assert values["peak_cpu"] > 50  # the fake server keeps one core busy
    assert values["cpu_time"] > 0.5


def test_record_finds_the_process_by_its_port(tmp_path):
    port = free_port()
    with carta_usage.backend(server(port), port, 30, tmp_path / "server.log") as process:
        output = tmp_path / "found.csv"
        assert carta_usage.main(["record", "--port", str(port), "--duration", "0.5", "-o", str(output)]) == 0
        assert len(carta_usage.read_run(output).times) >= 3
    assert process.poll() is not None


def test_a_failed_scenario_gives_code_1(tmp_path):
    port = free_port()
    output = tmp_path / "x.csv"
    code = carta_usage.main(
        ["record", "--launch", server(port), "--port", str(port), "--settle", "0", "-o", str(output)]
        + ["--", sys.executable, "-c", "raise SystemExit(3)"]
    )
    assert code == 1
    run = carta_usage.read_run(output)
    assert (run.status, run.exit_code) == ("failed", 3)


def test_a_port_in_use_is_refused(tmp_path, capsys):
    # The scenario would talk to the old server, while the new one is recorded.
    port = free_port()
    output = tmp_path / "x.csv"
    with carta_usage.backend(server(port), port, 30, tmp_path / "old.log"):
        options = ["record", "--launch", server(port), "--port", str(port), "-o", str(output)]
        assert carta_usage.main(options + sleep(0.1)) == 2
    assert f"port {port} is already in use" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize("by_pid", [False, True])
def test_a_backend_that_ends_during_the_scenario_gives_code_2(tmp_path, by_pid):
    port = free_port()
    output = tmp_path / "x.csv"
    command = server(port, 50, "--exit-after", 2)
    started = time.monotonic()
    if by_pid:
        with carta_usage.backend(command, port, 30, tmp_path / "server.log") as process:
            code = carta_usage.main(["record", "--pid", str(process.pid), "-o", str(output)] + sleep(20))
    else:
        options = ["record", "--launch", command, "--port", str(port), "-o", str(output)]
        code = carta_usage.main(options + sleep(20))
    assert code == 2
    assert time.monotonic() - started < 15  # it does not wait for the scenario
    run = carta_usage.read_run(output)
    assert run.status == "died"
    assert min(run.memory) > 50  # no sample of a process without memory


@pytest.mark.parametrize("sign", [signal.SIGINT, signal.SIGTERM])
def test_a_signal_ends_compare_and_its_backend(tmp_path, sign):
    port = free_port()
    options = ["--baseline", server(port), "--change", server(port), "--port", str(port), "-o", str(tmp_path / "out")]
    # A shell starts background jobs with SIGINT ignored, and the tool would inherit that.
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    tool = subprocess.Popen([sys.executable, str(SCRIPT), "compare", *options, *sleep(30)])
    signal.signal(signal.SIGINT, before)
    try:
        deadline = time.monotonic() + 30
        while not carta_usage.port_is_open(port) and time.monotonic() < deadline:
            time.sleep(0.1)
        time.sleep(1.5)
        tool.send_signal(sign)
        assert tool.wait(15) == (130 if sign == signal.SIGINT else 143)
    finally:
        tool.terminate()
        tool.wait(15)
    assert not carta_usage.port_is_open(port)
    assert not (tmp_path / "out" / "comparison.md").exists()


def test_a_run_survives_writing_and_reading(tmp_path):
    run = a_run("a run", start=1.5, command="npm test", status="failed", exit_code=3, scenario_end=1.25)
    run.image_mib, run.cached, run.load_speed, run.disk_speed, run.cache_speed = 256.0, 0.5, 1.5, 2.5, 3.5
    run.disk, run.marks = [0.5, 256], [(0.15, "region moved")]
    carta_usage.write_run(run, tmp_path / "run.csv")
    assert carta_usage.read_run(tmp_path / "run.csv") == run


def test_the_reads_of_a_child_that_ended_count_once(tmp_path):
    data = tmp_path / "data"
    data.write_bytes(os.urandom(32 * 2**20))
    carta_usage.drop_from_cache(data)
    # The parent waits for the child, and then goes on for some time.
    child = f"import time; time.sleep(1); open({str(data)!r}, 'rb').read(); time.sleep(0.5)"
    parent = f"import subprocess, sys, time; subprocess.run([sys.executable, '-c', {child!r}]); time.sleep(1)"
    process = carta_usage.launch([sys.executable, "-c", parent])
    try:
        time.sleep(0.5)
        run = carta_usage.record(psutil.Process(process.pid), None, duration=1.8)
    finally:
        carta_usage.stop(process)
    assert 32 <= run.disk[-1] < 48


@pytest.mark.parametrize("in_kernel", [False, True])
def test_cpu_time_in_the_kernel(in_kernel):
    work = "import os\nwhile True: " + ("os.urandom(2**20)" if in_kernel else "pass")
    process = carta_usage.launch([sys.executable, "-c", work])
    try:
        run = carta_usage.record(psutil.Process(process.pid), None, duration=1.5)
    finally:
        carta_usage.stop(process)
    values = carta_usage.figures(run)
    assert values["cpu_time"] > 0.5
    assert (values["system_time"] > 0.5 * values["cpu_time"]) == in_kernel


def test_stop_ends_a_child_that_ignores_sigterm(tmp_path):
    ready = tmp_path / "ready"
    child = f"import signal, time; signal.signal(15, signal.SIG_IGN); open({str(ready)!r}, 'w'); time.sleep(60)"
    process = carta_usage.launch(
        [sys.executable, "-c", f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"]
    )
    while not ready.exists():
        time.sleep(0.05)
    [worker] = psutil.Process(process.pid).children()
    carta_usage.stop(process, timeout=1)
    assert not worker.is_running() or worker.status() == psutil.STATUS_ZOMBIE


def test_the_time_of_a_scenario_does_not_depend_on_the_interval():
    run = carta_usage.record(psutil.Process(), [sys.executable, "-c", "pass"], interval=2)
    assert run.scenario_end < 1 and len(run.times) == 1


def test_small_planes_give_no_speed():
    line = "[performance] Load {0}x{0} image Z 0 pol. 0 to cache in 10.000 ms at 1 MPix/s"
    assert carta_usage.plane_loads(line.format(336)) == []
    assert carta_usage.plane_loads(line.format(8192)) == [(256 * 2**20, 0.01)]


def test_the_counters_are_read_when_a_step_starts_and_ends(tmp_path):
    # The child reads 32 MiB in a step that is much shorter than the interval.
    data = tmp_path / "data"
    data.write_bytes(os.urandom(32 * 2**20))
    carta_usage.drop_from_cache(data)
    wait = f"import os, sys, time\nwhile not os.path.exists({str(tmp_path / 'go')!r}): time.sleep(0.001)\n"
    target = carta_usage.launch(
        [
            sys.executable,
            "-c",
            wait + f"open({str(data)!r}, 'rb').read(); open({str(tmp_path / 'done')!r}, 'w'); time.sleep(60)",
        ]
    )
    scenario = f"""
import os, time
def mark(label):
    with open(os.environ["CARTA_USAGE_MARKS"], "a") as file:
        file.write(f"{{time.time()}} {{label}}\\n")
time.sleep(1.1)
mark("read")
time.sleep(0.05)
open({str(tmp_path / "go")!r}, "w")
while not os.path.exists({str(tmp_path / "done")!r}):
    time.sleep(0.001)
mark("")
time.sleep(0.5)
"""
    try:
        run = carta_usage.record(psutil.Process(target.pid), [sys.executable, "-c", scenario], interval=1)
    finally:
        carta_usage.stop(target)
    step = carta_usage.steps(run)["read"]
    assert step["time_ms"] < 900
    assert step["disk_read"] == pytest.approx(32, abs=4)


def test_the_limit_depends_on_the_cache_state():
    run = a_run(load_speed=50, disk_speed=100, cache_speed=200)
    shares = []
    for run.cached in (0, 1, 0.5, None):
        shares.append(carta_usage.figures(run)["load_share"])
    assert shares == [50, 25, None, None]


def test_the_thick_line_is_not_an_outlier():
    runs = [a_run(str(end), scenario_end=end) for end in (13, 5, 6)]
    assert carta_usage.typical_first(runs)[0].label == "6"


def test_marks_of_the_same_second_keep_their_order(tmp_path):
    marks = tmp_path / "marks"
    marks.write_text("12 open image\n12 close image\n11 start\n")
    assert [label for _, label in carta_usage.read_marks(marks, 10)] == ["start", "open image", "close image"]


def test_figures_integrate_the_cpu_time():
    run = a_run(
        times=[1, 2, 3, 4],
        cpu=[100, 200, None, 50],
        cpu_seconds=[1, 3, 3, 3.5],
        memory=[10, 40, 30, 20],
        disk=[0, 5, 5, 9],
    )
    run.scenario_end = 2.5
    values = carta_usage.figures(run)
    assert values["cpu_time"] == pytest.approx(1 + 2 + 0 + 0.5)
    assert (values["time"], values["peak_cpu"], values["disk_read"], values["requested_read"]) == (2.5, 200, 9, None)
    assert (values["start_memory"], values["peak_memory"], values["end_memory"]) == (10, 40, 20)


def test_read_marks_skips_lines_without_a_time(tmp_path):
    path = tmp_path / "marks"
    path.write_text("105.5 image loaded\nnot a mark\n\n103 opened\n")
    assert carta_usage.read_marks(path, 100) == [(3, "opened"), (5.5, "image loaded")]


def test_comparison_gives_medians_and_differences():
    baseline = [a_run(memory=[50, peak], scenario_end=end) for peak, end in ((100, 4), (120, 5), (110, 6))]
    # One slow run does not hide that all runs of the change use more memory.
    change = [a_run(memory=[50, peak], scenario_end=end) for peak, end in ((200, 6), (900, 6), (210, 6))]
    left_out = [a_run("change-4", status="failed", exit_code=3)]
    good = {"baseline": baseline, "change": change}
    report = carta_usage.comparison(baseline, change, ["dev", "new"], carta_usage.notes(good, left_out))
    assert "| Whole run | dev (median of 3) | new (median of 3) | Difference | Ranges apart |" in report
    assert "| Peak memory (MiB) | 110 | 210 | +90.9% | yes | 100 to 120 | 200 to 900 |" in report
    assert "| Time (s) | 5.00 | 6.00 | +20.0% | no | 4.00 to 6.00 | 6.00 to 6.00 |" in report
    assert report.endswith("Left out: change-4 (the scenario failed with code 3).")
    assert "Read" not in report  # nothing was known about it
    assert carta_usage.compare_figures(baseline[:1], change)["time"]["ranges_apart"] is None


def test_the_figures_of_steps():
    run = a_run(times=[1, 2, 4], cpu=[100, 100, 50], cpu_seconds=[1, 2, 3], memory=[10, 90, 20], disk=[0, 100, 100])
    run.requested, run.scenario_end = [None] * 3, 3.5
    run.marks = [(1.0, "read"), (1.5, ""), (2.0, "wait"), (3.0, "read")]
    values = carta_usage.steps(run)
    assert list(values) == ["read", "wait", "read (2)"]  # a mark without a label only ends a step
    assert values["read"] == {
        "time_ms": 500,
        "cpu_time": 1,
        "system_time": 0.25,
        "disk_read": 100,
        "requested_read": None,
        "peak_memory": 90,
        "end_memory": 90,
    }
    assert values["read (2)"]["end_memory"] == 20
    assert values["wait"]["time_ms"] == 1000 and values["wait"]["disk_read"] == 0
    assert values["read (2)"]["time_ms"] == 500  # until the end of the scenario
    report = carta_usage.comparison([run], [run], ["dev", "new"], [])
    assert "| read: from disk (MiB) | 100 | 100 | +0.0% | n/a | 100 to 100 | 100 to 100 |" in report
    assert "wait: from disk" not in report  # nothing in all runs
    run.system_seconds = [0, 0.001, 0.002]
    report = carta_usage.comparison([run], [run], ["dev", "new"], [])
    assert "read: CPU time" in report and "read: of it in the kernel" not in report  # shown as 0.00


def test_a_late_sample_does_not_move_work_out_of_a_step():
    # The backend is idle until 1.0 and from 1.1 on, and works in between. The sample for the mark comes at 1.05.
    run = a_run(
        times=[0.95, 1.05, 1.11, 1.5, 2.05],
        cpu_seconds=[0.1, 0.5, 0.9, 0.9, 1.3],
        disk=[0, 40, 80, 80, 90],
        memory=[1] * 5,
    )
    run.marks, run.scenario_end = [(0.5, "open"), (0.6, ""), (1.0, "a"), (1.1, ""), (2.0, "b")], 2.04
    assert carta_usage.steps(run)["a"]["cpu_time"] == pytest.approx(0.8)
    assert carta_usage.steps(run)["a"]["disk_read"] == 80
    assert carta_usage.steps(run)["b"]["cpu_time"] == pytest.approx(0.4)
    # Without the pauses, only a line between the samples is left.
    run.marks = [(0.5, "open"), (1.0, "a"), (1.1, "b")]
    assert carta_usage.steps(run)["a"]["cpu_time"] < 0.8


def test_large_differences_have_a_factor():
    report = carta_usage.comparison([a_run(memory=[31, 834])], [a_run(memory=[31, 31])], ["dev", "new"], [])
    assert "| Peak memory (MiB) | 834 | 31 | -96.3% (27x) |" in report


def test_tiny_values_and_differences_are_not_blown_up():
    # 345 against 0.015 MiB is not worth "23496x", nor is 0.01% a difference.
    before = a_run(disk=[0, 345], requested=[0, 1024.0], memory=[0.01, 60])
    after = a_run(disk=[0, 0.015], requested=[0, 1024.1], memory=[2, 60])
    report = carta_usage.comparison([before, before], [after, after], ["dev", "new"], [])
    assert "| Read from disk (MiB) | 345 | 0 | -100.0% | yes |" in report
    assert "| Read in all (MiB) | 1024 | 1024 | +0.0% | no |" in report
    assert "| Start memory (MiB) | 0 | 2 | n/a | yes |" in report


def test_different_cache_states_are_reported():
    runs = {"baseline": [a_run(cached=0, load_speed=50, disk_speed=100, cache_speed=200)]}
    runs["change"] = [a_run(cached=1, load_speed=50, disk_speed=100, cache_speed=200)]
    [note] = carta_usage.notes(runs, [])
    assert "0% to 100% of the image" in note
    values = carta_usage.compare_figures(runs["baseline"], runs["change"])
    assert "load_speed" in values and "load_share" not in values


def test_compare_runs_both_builds_alternately(tmp_path, capsys):
    port = free_port()
    output = tmp_path / "compare"
    options = ["compare", "--baseline", server(port, 50), "--change", server(port, 250), "--port", str(port)]
    options += ["--runs", "2", "--settle", "0.3", "-o", str(output)] + sleep(0.5)
    assert carta_usage.main(options) == 0
    printed = capsys.readouterr().out
    order = [printed.index(name) for name in ("baseline-1", "change-1", "change-2", "baseline-2")]
    assert order == sorted(order)
    runs = [f"{build}-{index}" for build in ("baseline", "change") for index in (1, 2)]
    files = [f"{run}{suffix}" for run in runs for suffix in (".csv", ".log", ".scenario.log")]
    assert {path.name for path in output.iterdir()} == {*files, "comparison.md", "comparison.png", "summary.json"}
    summary = json.loads((output / "summary.json").read_text())
    assert (summary["exit_code"], summary["left_out"], summary["change"]["runs"]) == (0, [], 2)
    peak = summary["figures"]["peak_memory"]
    assert peak["difference"] > 150 and peak["ranges_apart"] is True
    assert "Peak memory (MiB)" in (output / "comparison.md").read_text()
    # A second comparison would mix with the first one.
    assert carta_usage.main(options) == 2


def test_compare_leaves_out_failed_runs(tmp_path, capsys):
    port = free_port()
    output = tmp_path / "compare"
    options = ["compare", "--baseline", server(port), "--change", server(port), "--port", str(port), "--json"]
    options += ["--runs", "2", "--settle", "0", "-o", str(output), "--"]
    count = tmp_path / "count"
    count.touch()
    # The second scenario, change-1, fails.
    code = f"p = open({str(count)!r}, 'a+'); p.write('x'); raise SystemExit(4 if p.tell() == 2 else 0)"
    assert carta_usage.main([*options, sys.executable, "-c", code]) == 1
    summary = json.loads(capsys.readouterr().out)
    assert summary["left_out"] == [{"run": "change-1", "reason": "the scenario failed with code 4"}]
    assert (summary["baseline"]["runs"], summary["change"]["runs"]) == (2, 1)
    assert "Left out: change-1" in (output / "comparison.md").read_text()


def test_reads_and_messages_of_the_backend(tmp_path, capsys):
    port = free_port()
    image = tmp_path / "image"
    image.write_bytes(os.urandom(32 * 2**20))
    output = tmp_path / "run.csv"
    options = ["record", "--launch", server(port, 0, "--read", image), "--port", str(port), "--settle", "0", "--json"]
    options += ["--image", str(image), "--cache", "cold", "--mark-messages", "OPEN_FILE", "-o", str(output)]
    scenario = ["--", sys.executable, "-c", "import time; print('not JSON', flush=True); time.sleep(2.5)"]
    assert carta_usage.main(options + scenario) == 0
    printed = json.loads(capsys.readouterr().out)
    run = carta_usage.read_run(output)
    assert (run.image_mib, run.cached, run.load_speed) == (32, 0, 5120)  # 64 MiB in 12.5 ms
    assert [label for _, label in run.marks] == ["OPEN_FILE"] and 0 < run.marks[0][0] < 2
    assert printed["figures"]["disk_read"] == pytest.approx(run.disk[-1], abs=0.001)
    assert run.disk_speed > 0 and run.cache_speed > 0
    assert printed["figures"]["load_share"] == pytest.approx(100 * 5120 / run.disk_speed, rel=0.001)
    assert 32 <= run.disk[-1] < 40  # read from the disk once, and then from the page cache
    if sys.platform != "darwin":
        assert run.requested[-1] > 64  # but asked for over and over


def test_the_cache_state_of_a_folder(tmp_path):
    for name in ("a", "b"):
        (tmp_path / name).write_bytes(os.urandom(4 * 2**20))
    (tmp_path / "empty").touch()
    assert carta_usage.prepare_image(tmp_path, "cold") == (8, 0)
    assert carta_usage.prepare_image(tmp_path, "warm") == (8, 1)


def test_read_speed(tmp_path, capsys):
    path = tmp_path / "data"
    path.write_bytes(os.urandom(16 * 2**20))
    assert carta_usage.main(["read-speed", str(path), "--size", "8", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["cold"]["mib"] == result["warm"]["mib"] == 8
    assert carta_usage.main(["read-speed", str(path)]) == 0
    assert "| from the disk | 16 |" in capsys.readouterr().out


def test_plot_and_summary(tmp_path, capsys):
    paths = []
    for name, memory in (("before", [100, 900, 900]), ("after", [100, 150, 120])):
        run = a_run(
            name,
            times=[0.5, 1, 1.5],
            cpu=[100, 400, 0],
            cpu_seconds=[0.5, 2.5, 2.5],
            memory=memory,
            marks=[(0.7, "stats")],
        )
        run.disk, run.requested, run.image_mib = [0, 8, 16], [0, 8, 32], 16
        run.cached, run.load_speed, run.disk_speed, run.cache_speed = 0, 50, 100, 400
        paths.append(tmp_path / f"{name}.csv")
        carta_usage.write_run(run, paths[-1])
    image = tmp_path / "runs.png"
    assert carta_usage.main(["plot", *map(str, paths), "--title", "Statistics", "-o", str(image)]) == 0
    assert image.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    capsys.readouterr()
    assert carta_usage.main(["summary", *map(str, paths)]) == 0
    printed = capsys.readouterr().out
    assert "| before | 1.50 | 2.50 | 0.62 | 400 | 100 | 900 | 900 | 16 | 32 | 50 | 50 |" in printed
    assert "| after | stats | 800 |" in printed
    assert "| after | 1.50 | 2.50 | 0.62 | 400 | 100 | 150 | 120 | 16 | 32 | 50 | 50 |" in printed


def test_make_image_writes_a_fits_cube(tmp_path):
    path = tmp_path / "cube.fits"
    assert carta_usage.main(["make-image", str(path), "--width", "1000", "--height", "1200", "--depth", "2"]) == 0
    raw = path.read_bytes()
    assert len(raw) % 2880 == 0
    cards = [raw[index : index + 80].decode().rstrip() for index in range(0, 2880, 80)]
    assert cards[0].startswith("SIMPLE  =") and "NAXIS   =                    3" in cards
    assert "NAXIS1  =                 1000" in cards and "NAXIS3  =                    2" in cards
    assert "END" in cards
    data = np.frombuffer(raw, dtype=">f4", offset=2880, count=1000 * 1200 * 2).reshape(2, 1200, 1000)
    finite = data[np.isfinite(data)]
    assert 0 < np.isnan(data).sum() < data.size / 1000
    assert abs(finite.mean()) < 0.01 and abs(finite.std() - 1) < 0.01


def test_the_scenario_follows_a_double_dash():
    assert carta_usage.split_scenario(["record", "-o", "x", "--", "npm", "test", "--", "a"]) == (
        ["record", "-o", "x"],
        ["npm", "test", "--", "a"],
    )
    assert carta_usage.split_scenario(["summary", "x.csv"]) == (["summary", "x.csv"], None)
