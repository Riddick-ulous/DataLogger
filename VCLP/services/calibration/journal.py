"""Append-only host transaction audit and typed Capture event translation."""
from dataclasses import asdict
import json
import os
from shutil import disk_usage

from core.diagnostics.events import CoreEvent

PHASES = ("STAGE", "VALIDATE", "PREPARE", "ACTIVATE", "VERIFY", "COMMIT",
          "ABORT", "ROLLBACK", "RECONCILE")
OUTCOMES = ("STARTED", "SUCCEEDED", "REJECTED", "FAILED", "IN_DOUBT")


class FileJournal:
    def __init__(self, path):
        self.path = path

    def recovered_requests(self):
        from services.calibration.recovery import recover_requests

        return recover_requests(self.path)

    def admit_activation(self):
        # One owner and bounded records. This is a conservative host
        # storage preflight. The durable STARTED append is the arm barrier.
        used = self.path.stat().st_size if self.path.exists() else 0
        headroom = 16 * 1024
        if used + headroom > 32 * 1024 * 1024 or disk_usage(self.path.parent).free < headroom:
            raise ValueError('Calibration journal admission exhausted')

    def __call__(self, transition):
        record = {key: value for key, value in asdict(transition).items() if value is not None}
        record["transaction"] = str(transition.transaction)
        created = not self.path.exists()
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, sort_keys=True) + "\n")
            file.flush()
            os.fsync(file.fileno())
        if created:
            directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)


class CalibrationEvents:
    def __init__(self, boot, group, producer, *, generation, domain, node, core, epoch=0):
        self.boot, self.group, self.producer = boot, group, producer
        self.generation, self.domain, self.node, self.core, self.epoch = (
            generation, domain, node, core, epoch)
        self.sequence = self.checkpoint_sequence = 0

    def _event(self, time_ns, kind, subject, digest, arg0, arg1):
        self.sequence += 1
        return time_ns, CoreEvent(1, kind, 5, self.generation, self.epoch, time_ns,
                                  self.sequence, self.boot, self.domain, self.node, self.core,
                                  1, time_ns, subject, bytes.fromhex(digest), arg0, arg1,
                                  self.producer)

    def checkpoint(self, time_ns, revision):
        self.checkpoint_sequence += 1
        return self._event(time_ns, 16, self.group, revision, 1, self.checkpoint_sequence)

    def transition(self, entry):
        event = self._event(entry.time_ns, 13, entry.transaction, entry.target,
                            PHASES.index(entry.phase), OUTCOMES.index(entry.outcome))
        if entry.phase in ("ACTIVATE", "RECONCILE") and entry.outcome == "SUCCEEDED":
            return event, self.checkpoint(entry.time_ns, entry.target)
        return (event,)
