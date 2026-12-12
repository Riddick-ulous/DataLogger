"""Verify wide Engineering capture over the bounded host block bridge."""
import argparse
import json
from pathlib import Path
from shlex import quote
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep
from uuid import UUID

from mdfreader import Mdf

ROOT = Path(__file__).resolve().parents[1]


def record(folder, binary, count, profile, *, fault=None):
    target = folder / f"{count}-{profile}-{fault}"
    target.parent.mkdir(exist_ok=True)
    objects = [str(UUID(int=n)) for n in (2, *range(6, 17), *range(18, 18 + count - 12))]
    selected_writer = binary
    if fault:
        selected_writer = folder / f"{fault}.sh"
        script = ("sleep 1\n" if fault == "stall"
                  else 'dd bs=4096 count=1 of=/dev/null status=none\nkill -KILL $$\n')
        selected_writer.write_text(f'#!/bin/sh\ncase "$1" in *native.pending.mf4)\n{script};;\nesac\n'
                                   f'exec {quote(str(binary))} "$@"\n')
        selected_writer.chmod(0o700)
    with subprocess.Popen([sys.executable, "-m", "engineering.cli", "--editable",
                           "--native-writer", selected_writer, "--journal", folder / "journal"],
                          cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as host:
        def call(command, **fields):
            host.stdin.write(json.dumps(dict(command=command, **fields)) + "\n")
            host.stdin.flush()
            return json.loads(host.stdout.readline())

        start = dict(backend="native", path=str(target), profile=profile, objects=objects)
        assert "error" in call("record-start", block_count=65, **start)
        assert "result" in call("record-start", block_count=2 if fault else 4, **start)
        if not fault:
            sleep(.4)  # let the wide MDF channel plan finish initialization
        for _ in range(19):
            assert "result" in call("frame")
            if not fault:
                sleep(.03)
        status = call("record-stop")["result"]
        host.stdin.close()
        assert host.wait(timeout=10) == 0
    assert status["block_pool_bytes"] > 0
    if fault:
        assert status["status"] == "INCOMPLETE" and status["lost"] > 0, status
        assert status["lost"] + status["values"] == 19, status
        assert not (target / "manifest.json").exists()
        if fault == "stall":
            assert status["block_high_water"] == 2, status
            data = Mdf(str(target / "native.pending.mf4"))
            assert data.get_channel_data("Signal.Value1.Commit").tolist() == list(range(1, status["values"] + 1))
        return status
    assert status["status"] == "COMPLETE" and status["values"] == 19, status
    path = target / "segment_000000.mf4"
    data = Mdf(str(path))
    kinds = ("u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "f32", "bool", "enum32")
    names = [("Signal.Value1", [5.] * 19)]
    names.extend((f"Signal.Sequence.{kind}", [i % 2 if kind == "bool" else i for i in range(1, 20)])
                 for kind in kinds)
    names.extend((f"Signal.Sequence.Offset{i}", list(range(i + 1, i + 20))) for i in range(count - 12))
    for name, expected in names:
        assert data.get_channel_data(name).tolist() == expected, name
        assert data.get_channel_data(name + ".Quality").tolist() == [1] * 19, name
        for field in ("Commit", "Release", "SourceSeq"):
            assert data.get_channel_data(f"{name}.{field}" if profile == "B" else field).tolist() == list(range(1, 20))
        for field, expected_meta in (("RevisionRef", [1] * 19), ("SourceNs", list(range(3, 22)))):
            assert data.get_channel_data(f"{name}.{field}" if profile == "B" else field).tolist() == expected_meta
    return dict(status, verified_values=len(names) * 19, file_bytes=path.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        binary = args.binary.resolve(strict=True)
        print(json.dumps({f"{count}-{profile}-{fault or 'normal'}": record(folder, binary, count, profile, fault=fault)
                          for count, profile, fault in [(256, "B", None), (1024, "A", None),
                                                       (1024, "B", None), (1024, "B", "stall"),
                                                       (1024, "B", "killed")]}, indent=2))
