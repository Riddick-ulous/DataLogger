"""Control plane for one admitted Linux Virtual ECU native recording."""
import hashlib
import json
import os
from struct import pack
import subprocess
from uuid import UUID

from core.diagnostics.events import RECORD
from services.calibration.journal import CalibrationEvents
from services.mdf.native.profile_b import compile_group
from services.mdf.native_can_session import NativeCanSession
from services.mdf.native_core import NativeCore
from services.mdf.native_segments import NativeSegments, persist
from services.mdf.session_probe import publish_manifest


class NativeSession:
    def __init__(self, path, binary, bank, handle, active, boot, interval, now, segment_rows=0, event_capacity=256, can_writer=None):
        self.bank = bank
        self.binary = binary
        self.event_file_sha256 = None
        self.can_result = None
        self.core = NativeCore(path, binary)
        self.core_result = None
        self.start_ns = now
        self.path = path
        self.references = {}
        self.events = []
        self.event_capacity = event_capacity
        self.event_exhausted = False
        self.encoder = CalibrationEvents(UUID(hex=boot), UUID(int=4), UUID(int=5),
                                         generation=3, domain=10, node=1, core=0)
        plan = compile_group(bank.catalog, [handle])
        self.context = {"boot": boot, "generation": 3, "node": 1, "domain": 10,
                        "core": 0, "task": 9, "epoch": 0, "id": 1,
                        "catalog": plan.catalog_sha256, "interval_ns": interval,
                        "object": bank.catalog.resolve(handle)["object_id"]}
        path.mkdir()
        self.segments = NativeSegments(path)
        self.segment_rows = segment_rows
        persist(path / "capture.tsv", plan.writer_layout().encode())
        fifo = path / "capture.fifo"
        os.mkfifo(fifo, 0o600)
        # Keep the FIFO connected during handoff so the sink cannot see EOF
        # before the Virtual ECU installs its nonblocking write endpoint.
        self.pending = path / "native.pending.mf4"
        opened = False
        with os.fdopen(os.open(fifo, os.O_RDWR | os.O_NONBLOCK), "rb"):
            with fifo.open("rb", buffering=0) as capture:
                command = [binary, self.pending, path / "capture.tsv"]
                if self.segment_rows:
                    command.append(str(self.segment_rows))
                self.writer = subprocess.Popen(command, stdin=capture)
            try:
                self._command(f"12 {os.fsencode(fifo.resolve()).hex()} {interval}", "record 1")
                opened = True
                self.add_dataset(active)
                self._events([self.encoder.checkpoint(now, active.identity)])
            except BaseException:
                if opened:
                    self._command("14")
                self.writer.kill()
                self.writer.wait()
                raise
            finally:
                fifo.unlink()
        try:
            self.can = NativeCanSession(path, can_writer, bank) if can_writer else None
        except BaseException:
            self._command("14")
            self.writer.kill()
            self.writer.wait()
            raise
        self.status = {"status": "OPEN"}
        persist(path / "recording-status.json", json.dumps(self.status).encode())

    def _command(self, command, expected=None):
        self.bank.send(command)
        reply = self.bank.reply()
        if not reply.startswith("record ") or (expected is not None and reply != expected):
            raise RuntimeError(f"native recording control rejected: {reply}")
        return reply.split()[1:]

    def add_dataset(self, dataset):
        digest = dataset.identity
        if digest in self.references:
            return
        if len(self.references) >= 32 or hashlib.sha256(dataset.serialized).hexdigest() != digest:
            raise ValueError("native recording revision admission failed")
        persist(self.path / f"dataset-{digest}.json", dataset.serialized)
        self._command(f"15 {digest}", "record 1")
        self.references[digest] = len(self.references) + 1
        self._persist_context()

    def _persist_context(self):
        persist(self.path / "capture-plan.json", json.dumps({
            "source": self.context, "revision_references": self.references,
            "calibration_events": self.events,
            "calibration_mdf_sha256": self.event_file_sha256,
            "raw_can": self.can_result,
            "system_core": self.core_result,
        }, sort_keys=True).encode())

    def _events(self, observations):
        # Control-plane events are independent of measurement delivery and
        # remain available even if there is no subsequent publication.
        self.events.extend({"time_ns": ns, "record_v1": event.encode().hex()} for ns, event in observations)
        self._persist_context()

    def reserve_activation(self):
        # ACTIVATE and COMMIT each emit one audit record, plus the active
        # checkpoint. This control-plane reservation is separate from FIFO.
        if self.event_exhausted or len(self.events) + 3 > self.event_capacity:
            self.event_exhausted = True
            raise ValueError("mandatory calibration event reservation exhausted")

    def transition(self, entry):
        self._events(self.encoder.transition(entry))

    def stats(self, close=False):
        accepted, lost, pending, capacity = map(int, self._command("14" if close else "13"))
        return {"values": accepted, "lost": lost, "queue_pending_bytes": pending, "queue_capacity_bytes": capacity}

    def publish_ready(self):
        if not self.segment_rows:
            return 0
        # The owner thread alone publishes; the producer and writer never
        # wait on file hashing or manifest synchronization.
        number = len(self.segments.committed)
        ready = self.pending.with_name(f"{self.pending.name}.{number}")
        if ready.is_file() and not self.event_exhausted and not self.stats()["lost"]:
            plan = (self.path / "capture-plan.json").read_bytes()
            while self.segments.publish(number, ready, segment_plan=plan):
                number += 1
                ready = self.pending.with_name(f"{self.pending.name}.{number}")
        return number

    def _finalize_events(self):
        # The admitted mandatory reservation bounds this control-plane batch.
        layout = self.path / "calibration-events.tsv"
        pending = self.path / "calibration-events.open.mf4"
        persist(layout, f"f\t8\ttime\nu\t8\tCaptureNs\nb\t{RECORD.size}\tSystem.Event.RecordV1\n".encode())
        payload = bytearray()
        for event in self.events:
            ns = event["time_ns"]
            payload.extend(pack("<dQ", ns / 1e9, ns))
            payload.extend(bytes.fromhex(event["record_v1"]))
        subprocess.run([self.binary, pending, layout], input=payload, check=True, timeout=10)
        pending.rename(self.path / "calibration-events.mf4")
        # Persisting the sidecar syncs the event-file rename before any
        # measurement manifest starts referring to this artifact.
        self.event_file_sha256 = hashlib.sha256((self.path / "calibration-events.mf4").read_bytes()).hexdigest()
        self._persist_context()

    def sample_core(self, now):
        if now >= self.core.next_ns:
            stats = self.stats()
            stats["committed_bytes"] = sum(path.stat().st_size for path in self.segments.committed.values())
            self.core.sample(now, self.bank, stats)

    def close(self, *, invalidated=False):
        try:
            if not self.core.samples:
                self.sample_core(self.start_ns)
            self.status.update(self.stats(close=True))
            if self.can is not None:
                try:
                    self.can_result = self.can.close()
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    self.can_result = {"error": str(error)}
                self.status["raw_can"] = self.can_result
            try:
                rc = self.writer.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.writer.kill()
                self.writer.wait()
                raise
            try:
                self.core_result = self.core.finalize()
                self.status["system_core_samples"] = self.core.samples
                self.status["system_core_lost"] = self.core.lost
            except (OSError, subprocess.SubprocessError) as error:
                self.status["system_core_writer_error"] = str(error)
            try:
                self._finalize_events()
            except (OSError, subprocess.SubprocessError) as error:
                self.status["mandatory_writer_error"] = str(error)
            if self.event_exhausted:
                self.status["mandatory_event_reservation_exhausted"] = True
            can_failed = self.can_result and any(self.can_result.get(key) for key in ("lost", "error", "writer_exit"))
            if (can_failed or self.core.lost or rc or self.status["lost"] or invalidated or self.event_exhausted or
                    "mandatory_writer_error" in self.status or "system_core_writer_error" in self.status):
                self.status["status"] = "INCOMPLETE"
            else:
                plan_hash = hashlib.sha256((self.path / "capture-plan.json").read_bytes()).hexdigest()
                if self.segment_rows:
                    self.publish_ready()
                    expected = ((self.status["values"] + self.segment_rows - 1) //
                                self.segment_rows)
                    if len(self.segments.committed) != expected:
                        raise ValueError("native writer segment count mismatch")
                    manifest_path = self.path / "manifest.json"
                    manifest = (json.loads(manifest_path.read_bytes()) if manifest_path.exists()
                                else {"schema_version": 1, "segments": []})
                    manifest["plan_sha256"] = plan_hash
                    publish_manifest(self.path, manifest)
                else:
                    self.segments.publish(0, self.pending, plan_sha256=plan_hash)
                self.status["status"] = "COMPLETE"
            self.status["committed_segments"] = len(self.segments.committed)
            return self.status
        finally:
            self.core.abort()
            if self.writer.poll() is None:
                self.writer.kill()
                self.writer.wait()
            if self.status["status"] == "OPEN":
                self.status["status"] = "INCOMPLETE"
            persist(self.path / "recording-status.json", json.dumps(self.status).encode())
