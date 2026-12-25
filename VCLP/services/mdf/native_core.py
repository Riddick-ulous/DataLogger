"""Bounded host export of the approved System Core V1 profile."""
import hashlib
import json
import os
from struct import pack
import subprocess
from time import monotonic_ns

from core.diagnostics.core_samples import core_samples
from services.mdf.native_segments import persist


class LinuxNodeMetrics:
    """Bounded observations for this Linux node only; never used for RT nodes."""

    def __init__(self):
        self.previous_cpu = None
        self.previous_time_ns = 0
        self.cpu_source_ns = 0
        self.ram_source_ns = 0
        self.cached_cpu_ppm = None
        self.cached_ram_used = None
        self.last_errors = {}

    @staticmethod
    def _read_cpu():
        with open("/proc/stat", encoding="ascii") as stream:
            fields = stream.readline().split()
        if not fields or fields[0] != "cpu" or len(fields) < 5:
            raise OSError("Linux aggregate CPU counters unavailable")
        values = tuple(map(int, fields[1:]))
        return sum(values), values[3] + (values[4] if len(values) > 4 else 0)

    @staticmethod
    def _read_ram():
        values = {}
        with open("/proc/meminfo", encoding="ascii") as stream:
            for line in stream:
                key, _, remainder = line.partition(":")
                if key in {"MemTotal", "MemAvailable"}:
                    values[key] = int(remainder.split()[0]) * 1024
        if set(values) != {"MemTotal", "MemAvailable"} or values["MemAvailable"] > values["MemTotal"]:
            raise OSError("Linux memory inventory unavailable")
        return values["MemTotal"] - values["MemAvailable"]

    def observe(self):
        timestamp = monotonic_ns()
        if self.previous_time_ns and timestamp - self.previous_time_ns < 1_000_000_000:
            result = {}
            if self.cached_ram_used is not None:
                result["System.Node.0.RamUsed"] = (self.cached_ram_used, self.ram_source_ns)
            if self.cached_cpu_ppm is not None:
                result["System.Node.0.CpuBusy"] = (self.cached_cpu_ppm, self.cpu_source_ns)
            return result
        self.previous_time_ns = timestamp
        self.last_errors = {}
        try:
            self.cached_ram_used = self._read_ram()
            self.ram_source_ns = timestamp
        except (OSError, ValueError, IndexError) as error:
            self.last_errors['System.Node.0.RamUsed'] = str(error)
        try:
            cpu = self._read_cpu()
        except (OSError, ValueError, IndexError) as error:
            self.last_errors['System.Node.0.CpuBusy'] = str(error)
        else:
            if self.previous_cpu is not None:
                total = cpu[0] - self.previous_cpu[0]
                idle = cpu[1] - self.previous_cpu[1]
                if total > 0 and 0 <= idle <= total:
                    self.cached_cpu_ppm = (total - idle) * 1_000_000 // total
                    self.cpu_source_ns = timestamp
            self.previous_cpu = cpu
        result = {}
        if self.cached_ram_used is not None:
            result['System.Node.0.RamUsed'] = (self.cached_ram_used, self.ram_source_ns)
        if self.cached_cpu_ppm is not None:
            result["System.Node.0.CpuBusy"] = (self.cached_cpu_ppm, self.cpu_source_ns)
        return result


def sample_runtime_core(now, bank, recorder_stats=None, *, extra=None, expected_owner=None,
                        linux_metrics=None, linux_observations=None, owner_snapshot=None,
                        timestamp_offset=0):
    providers = (dict(linux_observations) if linux_observations is not None else
                 linux_metrics.observe() if linux_metrics is not None else {})
    snapshot = owner_snapshot
    if hasattr(bank, "core_snapshot"):
        if snapshot is None:
            snapshot = bank.core_snapshot()
        if expected_owner is not None and (snapshot["boot"], snapshot["generation"]) != expected_owner:
            raise RuntimeError("native System Core provider changed owner during recording")
        if snapshot["version"] != 1 or len(snapshot["can_rx"]) != 4:
            raise RuntimeError("native System Core snapshot version or bus set is invalid")
        if timestamp_offset is None:
            timestamp_offset = now - snapshot["source_time_ns"]
        provider_time = snapshot["source_time_ns"] + timestamp_offset
        monotonic_offset = provider_time - snapshot["monotonic_ns"]
        for name in ("System.Node.0.CpuBusy", "System.Node.0.RamUsed"):
            if name in providers:
                value, source_ns = providers[name]
                mapped_source = source_ns + monotonic_offset
                if 0 <= mapped_source <= provider_time:
                    providers[name] = (value, mapped_source)
                else:
                    providers.pop(name)
        state_name = f"System.Node.{snapshot['node']}.State"
        if snapshot["started"]:
            state = 9 if snapshot["faulted"] else (4 if snapshot["running"] else 3)
            providers[state_name] = (state, provider_time)
        for bus, (count, source_ns) in enumerate(zip(snapshot["can_rx"], snapshot["can_rx_last_ns"], strict=True)):
            owned_bus = snapshot["node"] == 0 or snapshot["node"] == 1 + bus // 2
            if not owned_bus:
                continue
            if snapshot["started"]:
                # This is a cumulative software ingress counter. Its source
                # time is the owner snapshot, not the last frame arrival.
                providers[f"System.Can.{bus}.Rx"] = (count, provider_time)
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
        providers.update({f"System.Can.{bus}.Rx": (int(count), now) for bus, count in enumerate(rx)})
    else:
        # Compatibility path for the existing reference Virtual ECU owner.
        bank.send("20")
        tag, *rx = bank.reply().split()
        if tag != "core" or len(rx) != 4:
            raise RuntimeError("native CAN counter provider unavailable")
        providers.update({f"System.Can.{bus}.Rx": (int(count), now) for bus, count in enumerate(rx)})
    if recorder_stats is not None:
        providers["System.Logging.Dropped"] = (recorder_stats["lost"], now)
        providers["System.Logging.Committed"] = (recorder_stats["committed_bytes"], now)
        if recorder_stats.get("session_id_bytes") is not None:
            providers["System.Logging.SessionId"] = (recorder_stats["session_id_bytes"], now)
        if recorder_stats.get("state_code") is not None:
            providers["System.Logging.State"] = (recorder_stats["state_code"], now)
        if recorder_stats.get("free_space_bytes") is not None:
            providers["System.Logging.FreeSpace"] = (recorder_stats["free_space_bytes"], now)
        if recorder_stats.get("storage_state_code") is not None:
            providers["System.Storage.State"] = (recorder_stats["storage_state_code"], now)
        if recorder_stats.get("armed") is not None:
            providers["System.Logging.Armed"] = (int(recorder_stats["armed"]), now)
        if recorder_stats.get("oldest_retained_ns") is not None:
            providers["System.Logging.OldestRetained"] = (recorder_stats["oldest_retained_ns"], now)
        if recorder_stats.get("triggered") is not None:
            providers["System.Logging.Triggered"] = (int(recorder_stats["triggered"]), now)
        if recorder_stats.get("config_generation") is not None:
            providers["System.Logging.ConfigGeneration"] = (recorder_stats["config_generation"], now)
    if callable(extra) and snapshot is not None:
        extra = extra(snapshot["source_time_ns"])
    if extra:
        providers.update({name: (value, source_ns + timestamp_offset)
                          for name, (value, source_ns) in extra.items()})
    if snapshot is None and linux_metrics is not None:
        for name in ("System.Node.0.CpuBusy", "System.Node.0.RamUsed"):
            if name in providers:
                providers[name] = (providers[name][0], now)
    return core_samples(providers, now)


class NativeCore:
    def __init__(self, root, binary, session_id=None):
        self.root, self.binary, self.session_id = root, binary, session_id
        self.writer = None
        self.segments = []
        self.next_sequence = 0
        self.evicted_segments = 0
        self.ready_index = 0
        self.failure = None
        self.layout = None
        self.channels = None
        self.next_ns = 0
        self.samples = 0
        self.missed_intervals = 0
        self.lost = 0
        self.committed_bytes = 0

    def sample(self, now, bank, recorder_stats, *, extra=None, expected_owner=None,
               linux_metrics=None, linux_observations=None, owner_snapshot=None,
               timestamp_offset=0, count_missed=True):
        if now < self.next_ns:
            return
        if self.next_ns and count_missed:
            self.missed_intervals += (now - self.next_ns) // 1_000_000_000
        self.next_ns = (now // 1_000_000_000 + 1) * 1_000_000_000
        samples = sample_runtime_core(now, bank, recorder_stats, extra=extra,
                                      expected_owner=expected_owner, linux_metrics=linux_metrics,
                                      linux_observations=linux_observations,
                                      owner_snapshot=owner_snapshot,
                                      timestamp_offset=timestamp_offset)
        sample_ns = now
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
            ready = self.root / f"system-core.pending.{self.ready_index}"
            if not ready.is_file():
                return
            sequence = self.next_sequence
            name = "system-core.mf4" if sequence == 0 else f"system-core-{sequence:06d}.mf4"
            final = self.root / name
            metadata_path = ready.with_name(ready.name + ".metadata.json")
            metadata = json.loads(metadata_path.read_bytes()) if metadata_path.is_file() else {}
            ready.rename(final)
            final_metadata = final.with_name(final.name + ".metadata.json")
            if metadata_path.is_file():
                metadata_path.rename(final_metadata)
            with final.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            size = final.stat().st_size
            self.committed_bytes += size
            self.segments.append({"name": name, "sha256": digest, "sequence": sequence,
                                  "stream_id": "system-core", "file_size": size, **metadata})
            # Preserve a crash-verifiable index before publishing any more segments.
            persist(self.root / "system-core-index.json",
                    json.dumps({"recording_session_id": str(self.session_id) if self.session_id else None,
                                "segments": self.segments, "next_sequence": sequence + 1,
                                "evicted_segments": self.evicted_segments}, sort_keys=True).encode())
            self.ready_index += 1
            self.next_sequence = sequence + 1

    def evict(self, sequence):
        index_path = self.root / "system-core-index.json"
        index = json.loads(index_path.read_bytes())
        row = next((item for item in self.segments if item.get("sequence") == sequence), None)
        if row is None:
            return False
        self.segments = [item for item in self.segments if item.get("sequence") != sequence]
        evicted = int(index.get("evicted_segments", 0)) + 1
        self.evicted_segments = evicted
        persist(index_path, json.dumps({"recording_session_id": str(self.session_id) if self.session_id else None,
                                        "segments": self.segments,
                                        "next_sequence": self.next_sequence,
                                        "evicted_segments": evicted}, sort_keys=True).encode())
        path = self.root / row["name"]
        size = path.stat().st_size
        path.unlink()
        metadata = path.with_name(path.name + ".metadata.json")
        if metadata.exists():
            metadata.unlink()
        self.committed_bytes -= size
        return True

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
