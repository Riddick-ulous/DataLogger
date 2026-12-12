"""Verify periodic native snapshots without producer or command activity."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep
from uuid import UUID

from mdfreader import Mdf

ROOT = Path(__file__).resolve().parents[1]


def run(binary, root, *, realtime):
    out = root / ("real" if realtime else "sil")
    argv = [sys.executable, "-m", "engineering.cli", "--editable",
            "--native-writer", binary, "--journal", root / (out.name + ".journal")]
    if realtime:
        argv.append("--realtime")
    with subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as host:
        def call(command, **kwargs):
            host.stdin.write(json.dumps(dict(command=command, **kwargs)) + "\n")
            host.stdin.flush()
            return json.loads(host.stdout.readline())["result"]

        call("record-start", backend="native", path=str(out), objects=[str(UUID(int=2))],
             periodic=True, interval_ns=100_000_000)
        call("frame")
        if realtime:
            sleep(1.25)
        else:
            call("advance-clock", delta_ns=0)
            for _ in range(4):
                call("advance-clock", delta_ns=100_000_000)
            call("advance-clock", delta_ns=300_000_000)
        status = call("record-stop")
        host.stdin.close()
        assert host.wait(timeout=5) == 0
    assert status["status"] == "COMPLETE" and status["lost"] == 0, status
    data = Mdf(str(out / "segment_000000.mf4"))
    values = data.get_channel_data("Signal.Value1").tolist()
    assert len(values) >= 6 and all(value == 5.0 for value in values), values
    assert data.get_channel_data("Signal.Value1.Commit").tolist() == [1] * len(values)
    assert len(set(data.get_channel_data("Signal.Value1.SourceNs").tolist())) == 1
    assert data.get_channel_data("Signal.Value1.Local").tolist()[-1] == 1
    actual = data.get_channel_data("CaptureNs").tolist()
    assert actual == sorted(set(actual))
    assert status["system_core_samples"] >= (2 if realtime else 1), status
    if not realtime:
        assert actual == [2, 100000002, 200000002, 300000002, 400000002, 700000002], actual
        assert status["missed_acquisition_intervals"] == 2, status
    return status


def rates(binary, root, source_hz, recording_hz, cycles=16):
    out = root / f"rate-{source_hz}-{recording_hz}"
    period = 10**9 // recording_hz
    requests = [dict(command="record-start", backend="native", path=str(out),
                     objects=[str(UUID(int=2))], periodic=True, interval_ns=period, phase_ns=1)]
    count, tick = 0, 1
    commits = []
    times = []
    for index in range(cycles):
        stamp = 2 + index * 10_000_000
        publish = index % (100 // source_hz) == 0
        delta = stamp - tick - int(publish)
        if delta:
            requests.append(dict(command="advance-clock", delta_ns=delta))
        if publish:
            requests.append(dict(command="frame"))
            count += 1
        requests.append(dict(command="advance-clock", delta_ns=0))
        tick = stamp
        if index % (100 // recording_hz) == 0:
            commits.append(count)
            times.append(stamp)
    requests.append(dict(command="record-stop"))
    result = subprocess.run([sys.executable, "-m", "engineering.cli", "--editable",
                             "--native-writer", binary, "--journal", root / (out.name + ".journal")],
                            cwd=ROOT, text=True, input="\n".join(map(json.dumps, requests)),
                            stdout=subprocess.PIPE, check=True, timeout=20)
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    assert all("result" in reply for reply in replies), replies
    status = replies[-1]["result"]
    assert status["status"] == "COMPLETE" and status["missed_acquisition_intervals"] == 0, status
    data = Mdf(str(out / "segment_000000.mf4"))
    assert data.get_channel_data("CaptureNs").tolist() == times
    assert data.get_channel_data("Signal.Value1.Commit").tolist() == commits
    held = sum(data.get_channel_data("Signal.Value1.Local").tolist())
    assert held == (12 if source_hz == 25 else 0), held
    return {"published": count, "samples": len(commits), "held": held}


def idle_core(binary, root):
    out = root / "idle"
    requests = [dict(command="record-start", backend="native", path=str(out), objects=[str(UUID(int=2))]),
                *[dict(command="advance-clock", delta_ns=10**9) for _ in range(65)],
                dict(command="advance-clock", delta_ns=3 * 10**9), dict(command="record-stop")]
    result = subprocess.run([sys.executable, "-m", "engineering.cli", "--editable",
                             "--native-writer", binary, "--journal", root / "idle.journal"],
                            cwd=ROOT, text=True, input="\n".join(map(json.dumps, requests)),
                            stdout=subprocess.PIPE, check=True, timeout=20)
    responses = [json.loads(line) for line in result.stdout.splitlines()]
    assert all("result" in reply for reply in responses), responses[-4:]
    status = responses[-1]["result"]
    assert status["status"] == "COMPLETE" and status["system_core_samples"] == 66 and status["values"] == 0, status
    first = Mdf(str(out / "system-core.mf4"))
    second = Mdf(str(out / "system-core-000001.mf4"))
    stamps = first.get_channel_data("CaptureNs").tolist() + second.get_channel_data("CaptureNs").tolist()
    assert stamps == [i * 10**9 + 1 for i in range(1, 66)] + [68 * 10**9 + 1]
    assert status["system_core_missed_intervals"] == 2
    return {"samples": len(stamps), "segments": 2, "user_releases": 0, "missed_intervals": 2}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        binary = args.binary.resolve(strict=True)
        print(json.dumps({"logical": run(binary, root, realtime=False),
                          "monotonic": run(binary, root, realtime=True),
                          "25Hz_to_100Hz": rates(binary, root, 25, 100),
                          "100Hz_to_25Hz": rates(binary, root, 100, 25),
                          "idle_core": idle_core(binary, root)}, indent=2))
