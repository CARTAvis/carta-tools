# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

import importlib.util
import shlex
import socket
import sys
from pathlib import Path

import numpy as np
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


def server(port: int, mb: int) -> str:
    return shlex.join([sys.executable, str(FAKE_SERVER), "--port", str(port), "--mb", str(mb)])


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
    assert 0.3 < first < second < run.times[-1]
    values = carta_usage.figures(run)
    assert values.peak_memory > 200
    assert 1.2 < values.duration < 4
    assert values.peak_cpu > 50  # the fake server keeps one core busy
    assert values.cpu_time > 0.5


def test_record_finds_the_process_by_its_port(tmp_path):
    port = free_port()
    process = carta_usage.launch(server(port, 0))
    try:
        carta_usage.wait_for_port(port, 30, process)
        output = tmp_path / "found.csv"
        assert carta_usage.main(["record", "--port", str(port), "--duration", "0.5", "-o", str(output)]) == 0
        assert len(carta_usage.read_run(output).times) >= 3
    finally:
        carta_usage.stop(process)
    assert process.poll() is not None


def test_record_returns_the_scenario_exit_code(tmp_path):
    port = free_port()
    code = carta_usage.main(
        ["record", "--launch", server(port, 0), "--port", str(port), "--settle", "0", "-o", str(tmp_path / "x.csv")]
        + ["--", sys.executable, "-c", "raise SystemExit(3)"]
    )
    assert code == 3


def test_a_run_survives_writing_and_reading(tmp_path):
    run = carta_usage.Run(label="a run", start=1.5, command="npm test", times=[0.1, 0.2], cpu=[50, 150])
    run.memory = [100, 300]
    run.marks = [(0.15, "region moved")]
    carta_usage.write_run(run, tmp_path / "run.csv")
    again = carta_usage.read_run(tmp_path / "run.csv")
    assert (again.label, again.start, again.command, again.marks) == (
        "a run",
        1.5,
        "npm test",
        [(0.15, "region moved")],
    )
    assert (again.times, again.cpu, again.memory) == ([0.1, 0.2], [50, 150], [100, 300])


def test_figures_integrate_the_cpu_time():
    run = carta_usage.Run(label="r", times=[1, 2, 3, 4], cpu=[100, 200, 0, 50], memory=[10, 40, 30, 20])
    values = carta_usage.figures(run)
    assert values.cpu_time == pytest.approx(1 + 2 + 0 + 0.5)
    assert (values.duration, values.peak_cpu) == (4, 200)
    assert (values.start_memory, values.peak_memory, values.end_memory) == (10, 40, 20)


def test_read_marks_skips_lines_without_a_time(tmp_path):
    path = tmp_path / "marks"
    path.write_text("105.5 image loaded\nnot a mark\n\n103 opened\n")
    assert carta_usage.read_marks(path, 100) == [(3, "opened"), (5.5, "image loaded")]


def test_comparison_gives_medians_and_differences():
    def run(peak, cpu_time):
        return carta_usage.Figures(10, cpu_time, 100, 50, peak, 60)

    report = carta_usage.comparison([run(100, 4), run(120, 5), run(110, 6)], [run(200, 5), run(220, 5), run(210, 5)])
    assert "| Peak memory (MB) | 110 | 210 | +90.9% | 100 to 120 | 200 to 220 |" in report
    assert "| CPU time (s) | 5.0 | 5.0 | +0.0% | 4.0 to 6.0 | 5.0 to 5.0 |" in report


def test_compare_runs_both_builds_alternately(tmp_path, capsys):
    port = free_port()
    output = tmp_path / "compare"
    code = carta_usage.main(
        ["compare", "--baseline", server(port, 50), "--change", server(port, 250), "--port", str(port)]
        + [
            "--runs",
            "2",
            "--settle",
            "0.3",
            "-o",
            str(output),
            "--",
            sys.executable,
            "-c",
            "import time; time.sleep(0.5)",
        ]
    )
    assert code == 0
    printed = capsys.readouterr().out
    assert (
        printed.index("baseline 1")
        < printed.index("change 1")
        < printed.index("change 2")
        < printed.index("baseline 2")
    )
    files = sorted(path.name for path in output.iterdir())
    assert files == [
        "baseline-1.csv",
        "baseline-2.csv",
        "change-1.csv",
        "change-2.csv",
        "comparison.md",
        "comparison.png",
    ]
    for index in (1, 2):
        baseline = carta_usage.figures(carta_usage.read_run(output / f"baseline-{index}.csv"))
        change = carta_usage.figures(carta_usage.read_run(output / f"change-{index}.csv"))
        assert change.peak_memory - baseline.peak_memory > 150
    assert "Peak memory (MB)" in (output / "comparison.md").read_text()


def test_plot_and_summary(tmp_path, capsys):
    paths = []
    for name, memory in (("before", [100, 900, 900]), ("after", [100, 150, 120])):
        run = carta_usage.Run(label=name, times=[0.5, 1, 1.5], cpu=[100, 400, 0], memory=memory, marks=[(0.7, "stats")])
        paths.append(tmp_path / f"{name}.csv")
        carta_usage.write_run(run, paths[-1])
    image = tmp_path / "runs.png"
    assert carta_usage.main(["plot", *map(str, paths), "--title", "Statistics", "-o", str(image)]) == 0
    assert image.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert carta_usage.main(["summary", *map(str, paths)]) == 0
    printed = capsys.readouterr().out
    assert "| before | 1.5 | 2.5 | 400 | 100 | 900 | 900 |" in printed
    assert "| after | 1.5 | 2.5 | 400 | 100 | 150 | 120 |" in printed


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
