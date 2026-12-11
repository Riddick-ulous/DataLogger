"""Control plane for one admitted Linux Virtual ECU native recording."""
import hashlib
import json
import os
import subprocess
from uuid import UUID

from services.calibration.journal import CalibrationEvents
from services.mdf.native.profile_b import compile_group
from services.mdf.session_probe import _sync_directory, commit_segment


def persist(path, data):
    pending = path.with_suffix(".tmp")
    with pending.open("xb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    pending.replace(path)
    _sync_directory(path.parent)


class NativeSession:
    def __init__(self, path, binary, bank, handle, active, boot, interval, now):
        self.bank = bank
        self.path = path
        self.references = {}
        self.events = []
        self.encoder = CalibrationEvents(UUID(hex=boot), UUID(int=4), UUID(int=5),
                                         generation=3, domain=10, node=1, core=0)
        plan = compile_group(bank.catalog, [handle])
        self.context = {"boot": boot, "generation": 3, "node": 1, "domain": 10,
                        "core": 0, "task": 9, "epoch": 0, "id": 1,
                        "catalog": plan.catalog_sha256, "interval_ns": interval,
                        "object": bank.catalog.resolve(handle)["object_id"]}
        path.mkdir()
        persist(path / "capture.tsv", plan.writer_layout().encode())
        fifo = path / "capture.fifo"
        os.mkfifo(fifo, 0o600)
        # Keep the FIFO connected during handoff so the sink cannot see EOF
        # before the Virtual ECU installs its nonblocking write endpoint.
        self.pending = path / "native.pending.mf4"
        opened = False
        with os.fdopen(os.open(fifo, os.O_RDWR | os.O_NONBLOCK), "rb"):
            with fifo.open("rb", buffering=0) as capture:
                self.writer = subprocess.Popen([binary, self.pending, path / "capture.tsv"], stdin=capture)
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
        }, sort_keys=True).encode())

    def _events(self, observations):
        # Control-plane events are independent of measurement delivery and
        # remain available even if there is no subsequent publication.
        self.events.extend({"time_ns": ns, "record_v1": event.encode().hex()} for ns, event in observations)
        self._persist_context()

    def reserve_activation(self):
        # ACTIVATE and COMMIT each emit one audit record, plus the active
        # checkpoint. This control-plane reservation is separate from FIFO.
        if len(self.events) + 3 > 256:
            raise ValueError("mandatory calibration event reservation exhausted")

    def transition(self, entry):
        self._events(self.encoder.transition(entry))

    def stats(self, close=False):
        accepted, lost, pending, capacity = map(int, self._command("14" if close else "13"))
        return {"values": accepted, "lost": lost, "queue_pending_bytes": pending, "queue_capacity_bytes": capacity}

    def close(self, *, invalidated=False):
        try:
            self.status.update(self.stats(close=True))
            try:
                rc = self.writer.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.writer.kill()
                self.writer.wait()
                raise
            if rc or self.status["lost"] or invalidated:
                self.status["status"] = "INCOMPLETE"
            else:
                plan_hash = hashlib.sha256((self.path / "capture-plan.json").read_bytes()).hexdigest()
                commit_segment(self.path, 0, self.pending.rename, plan_sha256=plan_hash)
                self.status["status"] = "COMPLETE"
            return self.status
        finally:
            if self.writer.poll() is None:
                self.writer.kill()
                self.writer.wait()
            if self.status["status"] == "OPEN":
                self.status["status"] = "INCOMPLETE"
            persist(self.path / "recording-status.json", json.dumps(self.status).encode())
