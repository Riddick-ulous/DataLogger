"""Verify simultaneous independently paced Engineering recording groups."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

from mdfreader import Mdf

ROOT = Path(__file__).resolve().parents[1]
SIGNAL = str(UUID(int=2))
SLOW = str(UUID(int=17))


def run(binary, folder):
    root = folder / "recording"
    with subprocess.Popen([sys.executable, "-m", "engineering.cli", "--editable",
                           "--native-writer", binary, "--journal", folder / "journal"],
                          cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as host:
        def call(command, **fields):
            host.stdin.write(json.dumps(dict(command=command, **fields)) + "\n")
            host.stdin.flush()
            return json.loads(host.stdout.readline())["result"]

        call("record-start", path=str(root), backend="native", profile="A", objects=[SIGNAL])
        call("record-add-group", group=1, objects=[SIGNAL, SLOW], periodic=True,
             interval_ns=10_000_000, phase_ns=2)
        call("record-add-group", group=2, objects=[SLOW, SIGNAL], periodic=True,
             interval_ns=40_000_000, phase_ns=1)
        call("frame")
        call("advance-clock", delta_ns=0)
        for _ in range(3):
            call("advance-clock", delta_ns=10_000_000)
        call("advance-clock", delta_ns=9_999_999)
        call("frame")
        call("advance-clock", delta_ns=0)
        assert call("record-stop-group", group=1)["values"] == 5
        # The stop command advances one ns. Group 2 runs without group 1.
        call("advance-clock", delta_ns=39_999_999)
        assert call("measure")["samples"]
        status = call("record-stop")
        host.stdin.close()
        assert host.wait(timeout=5) == 0
    assert status["status"] == "COMPLETE" and status["groups"]["2"]["values"] == 3, status
    primary = Mdf(str(root / "segment_000000.mf4"))
    assert primary.get_channel_data("Commit").tolist() == [1, 2]
    first = Mdf(str(root / "group-1" / "segment_000000.mf4"))
    second = Mdf(str(root / "group-2" / "segment_000000.mf4"))
    assert first.get_channel_data("CaptureNs").tolist() == [4 + 10_000_000 * i for i in range(5)]
    assert second.get_channel_data("CaptureNs").tolist() == [4 + 40_000_000 * i for i in range(3)]
    for reader, releases in ((first, [1, 1, 1, 1, 2]), (second, [1, 2, 2])):
        assert reader.get_channel_data("Signal.Value1.Commit").tolist() == releases
        assert reader.get_channel_data("Signal.Value1").tolist() == [5.] * len(releases)
        assert reader.get_channel_data("Signal.SlowSequence").tolist() == [1] * len(releases)
        assert reader.get_channel_data("Signal.SlowSequence.Commit").tolist() == [1] * len(releases)
        assert reader.get_channel_data("Signal.SlowSequence.Context").tolist() == [2] * len(releases)
        assert reader.get_channel_data("Signal.SlowSequence.SourceNs").tolist() == [4] * len(releases)
        assert reader.get_channel_data("Signal.SlowSequence.Local").tolist() == [0] + [1] * (len(releases) - 1)
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(json.dumps(run(args.binary.resolve(strict=True), Path(directory)), indent=2))
