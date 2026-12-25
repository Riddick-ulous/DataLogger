"""Verify native profile segment bounds are collected during writer processing."""
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.mdf.native_segments import NativeSegments
from services.mdf.session_probe import scan_probe_session


def run(binary):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        layout = root / "layout.tsv"
        layout.write_text("f\t8\ttime\nu\t8\tCaptureNs\nu\t8\tSignal\n")
        values = (100, 120)
        payload = b"".join(struct.pack("<dQQ", ns / 1e9, ns, ns * 3) for ns in values)
        output = root / "native.pending.mf4"
        subprocess.run([binary, str(output), str(layout), "1"], input=payload, check=True)
        segments = NativeSegments(root, stream_id="user-group:0")
        for index in range(len(values)):
            ready = output.with_name(f"{output.name}.{index}")
            assert segments.publish(index, ready)
        manifest = json.loads((root / "manifest.json").read_bytes())
        entries = manifest["segments"]
        assert [entry["sequence"] for entry in entries] == [0, 1]
        assert [entry["record_count"] for entry in entries] == [1, 1]
        assert [entry["capture_min_ns"] for entry in entries] == list(values)
        assert [entry["capture_max_ns"] for entry in entries] == list(values)
        assert all(entry["stream_id"] == "user-group:0" and entry["file_size"] > 0 for entry in entries)
        assert scan_probe_session(root)["complete"] == ["segment_000000.mf4", "segment_000001.mf4"]
        assert manifest["next_sequence"] == 2
    print("PASS: native per-segment CaptureNs bounds, row counts, sequence and committed hashes")


def run_can(binary):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        output = root / "raw-can.open.mf4"
        boot = bytes(range(16))
        rows = b"".join(struct.pack("<IQQII16sBBBBB64sI", 0x321, source, receive,
                                    index + 1, 0, boot, 0, 1, 1, 0, 1,
                                    bytes([index]) + bytes(63), 0)
                          for index, (source, receive) in enumerate(((200, 210), (220, 230))))
        subprocess.run([binary, str(output), "1"], input=rows, check=True)
        segments = NativeSegments(root, stream_id="raw-can")
        for index in range(2):
            ready = output.with_name(f"{output.name}.{index}")
            assert segments.publish(index, ready)
        entries = json.loads((root / "manifest.json").read_bytes())["segments"]
        assert [entry["source_min_ns"] for entry in entries] == [200, 220]
        assert [entry["source_max_ns"] for entry in entries] == [200, 220]
        assert [entry["capture_min_ns"] for entry in entries] == [210, 230]
        assert [entry["capture_max_ns"] for entry in entries] == [210, 230]
        assert all(entry["record_count"] == 1 and entry["stream_id"] == "raw-can" for entry in entries)
        assert scan_probe_session(root)["complete"] == ["segment_000000.mf4", "segment_000001.mf4"]
    print("PASS: native Raw CAN source/receive bounds and committed metadata")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in {"profile", "can"}:
        raise SystemExit("usage: check_r05_native_segment_metadata.py profile|can WRITER")
    (run if sys.argv[1] == "profile" else run_can)(sys.argv[2])
