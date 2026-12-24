"""Bounded host export of the approved System Core V1 profile."""
import hashlib
import json
import os
from struct import pack
import subprocess

from core.diagnostics.core_samples import core_samples
from services.mdf.native_segments import persist


def sample_runtime_core(now, bank, recorder_stats=None, *, extra=None, expected_owner=None):
    snapshot = None
    if hasattr(bank, "core_snapshot"):
        snapshot = bank.core_snapshot()
        if expected_owner is not None and (snapshot["boot"], snapshot["generation"]) != expected_owner:
            raise RuntimeError("native System Core provider changed owner during recording")
        if snapshot["version"] != 1 or len(snapshot["can_rx"]) != 4:
            raise RuntimeError("native System Core snapshot version or bus set is invalid")
        provider_time = max(now, snapshot["source_time_ns"])
        providers = {}
        state_name = f"System.Node.{snapshot['node']}.State"
        if snapshot["started"]:
            state = 9 if snapshot["faulted"] else (4 if snapshot["running"] else 3)
            providers[state_name] = (state, provider_time)
        for bus, (count, source_ns) in enumerate(zip(snapshot["can_rx"], snapshot["can_rx_last_ns"], strict=True)):
            owned_bus = snapshot["node"] == 0 or snapshot["node"] == 1 + bus // 2
            if not owned_bus:
                continue
            if count:
                providers[f"System.Can.{bus}.Rx"] = (count, source_ns)
            elif snapshot["started"]:
                providers[f"System.Can.{bus}.Rx"] = (0, provider_time)
        active_cores = {core for _, core in snapshot["tasks"]}
        for core in active_cores:
            providers[f"System.Core.{core}.DeadlineMiss"] = (snapshot["core_misses"][core], provider_time)
        now = provider_time
    elif hasattr(bank, "core_counters"):
        snapshot = bank.core_counters()
        if expected_owner is not None and (snapshot["boot"], snapshot["generation"]) != expected_owner:
            raise RuntimeError("native System Core provider changed owner during recording")
        rx = snapshot["can_rx"]
        if len(rx) != 4:
            raise RuntimeError("native CAN counter provider returned an invalid bus set")
        providers = {f"System.Can.{bus}.Rx": (int(count), now) for bus, count in enumerate(rx)}
    else:
        # Compatibility path for the existing reference Virtual ECU owner.
        bank.send("20")
        tag, *rx = bank.reply().split()
        if tag != "core" or len(rx) != 4:
            raise RuntimeError("native CAN counter provider unavailable")
        providers = {f"System.Can.{bus}.Rx": (int(count), now) for bus, count in enumerate(rx)}
    if recorder_stats is not None:
        providers["System.Logging.Dropped"] = (recorder_stats["lost"], now)
        providers["System.Logging.Committed"] = (recorder_stats["committed_bytes"], now)
        if recorder_stats.get("session_id_bytes") is not None:
            providers["System.Logging.SessionId"] = (recorder_stats["session_id_bytes"], now)
        if recorder_stats.get("state_code") is not None:
            providers["System.Logging.State"] = (recorder_stats["state_code"], now)
        if recorder_stats.get("free_space_bytes") is not None:
            providers["System.Logging.FreeSpace"] = (recorder_stats["free_space_bytes"], now)
    if extra:
        providers.update(extra)
    return core_samples(providers, now)


class NativeCore:
    def __init__(self, root, binary, session_id=None):
        self.root, self.binary, self.session_id = root, binary, session_id
        self.writer = None
        self.segments = []
        self.failure = None
        self.layout = None
        self.channels = None
        self.next_ns = 0
        self.samples = 0
        self.missed_intervals = 0
        self.lost = 0

    def sample(self, now, bank, recorder_stats, *, expected_owner=None):
        if now < self.next_ns:
            return
        if self.next_ns:
            self.missed_intervals += (now - self.next_ns) // 1_000_000_000
        self.next_ns = (now // 1_000_000_000 + 1) * 1_000_000_000
        samples = sample_runtime_core(now, bank, recorder_stats, expected_owner=expected_owner)
        sample_ns = max(now, *(sample.source_ns for sample in samples))
        fields = ["f\t8\ttime", "u\t8\tCaptureNs"]
        payload = bytearray(pack("<dQ", sample_ns / 1e9, sample_ns))
        for sample in samples:
            kind, width, fmt = {"array": ("b", 16, "16s"), "u64": ("u", 8, "Q"),
                                "u32": ("u", 4, "I"), "u8": ("u", 1, "B"),
                                "bool": ("u", 1, "B")}[sample.kind]
            if self.layout is None:
                fields.extend((f"{kind}\t{width}\t{sample.name}", f"u\t1\t{sample.name}.Quality",
                               f"u\t8\t{sample.name}.SourceNs"))
            payload.extend(pack("<" + fmt + "BQ", sample.value, sample.quality, sample.source_ns))
        if self.layout is None:
            self.layout = ("\n".join(fields) + "\n").encode()
            self.channels = [{"name": s.name, "uuid": s.uuid, "unit": s.unit, "type": s.kind} for s in samples]
            layout_path = self.root / "system-core.tsv"
            persist(layout_path, self.layout)
            self.writer = subprocess.Popen(
                [self.binary, self.root / "system-core.pending", layout_path, "60"],
                stdin=subprocess.PIPE, bufsize=0)
            os.set_blocking(self.writer.stdin.fileno(), False)
        try:
            if len(payload) > os.fpathconf(self.writer.stdin.fileno(), "PC_PIPE_BUF"):
                raise ValueError("System Core row exceeds the atomic pipe admission")
            if os.write(self.writer.stdin.fileno(), payload) != len(payload):
                raise OSError("short System Core row write")
        except OSError as error:
            self.lost += 1
            if not isinstance(error, BlockingIOError):
                self.failure = str(error)
        else:
            self.samples += 1
        self.publish_ready()

    def publish_ready(self):
        while True:
            index = len(self.segments)
            ready = self.root / f"system-core.pending.{index}"
            if not ready.is_file():
                return
            name = "system-core.mf4" if index == 0 else f"system-core-{index:06d}.mf4"
            final = self.root / name
            ready.rename(final)
            self.segments.append({"name": name, "sha256": hashlib.sha256(final.read_bytes()).hexdigest()})
            # Preserve a crash-verifiable index before publishing any more segments.
            persist(self.root / "system-core-index.json",
                    json.dumps({"recording_session_id": str(self.session_id) if self.session_id else None,
                                "segments": self.segments}, sort_keys=True).encode())

    def finalize(self):
        self.writer.stdin.close()
        try:
            rc = self.writer.wait(timeout=10)
        finally:
            self.abort()
        self.publish_ready()
        if rc or self.failure or not self.segments:
            raise OSError(self.failure or "System Core writer did not finalize")
        return {"sha256": self.segments[0]["sha256"], "segments": self.segments,
                "channels": self.channels, "samples": self.samples, "lost": self.lost,
                "missed_intervals": self.missed_intervals}

    def abort(self):
        if self.writer is not None and self.writer.poll() is None:
            self.writer.kill()
            self.writer.wait()
