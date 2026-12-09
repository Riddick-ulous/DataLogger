"""Bounded host segment writer using the shared MDF commit protocol."""
from dataclasses import dataclass
import json
import os
from queue import Full, Queue
from threading import Thread

from services.mdf.committed import write_committed
from services.mdf.session_probe import _sync_directory, commit_segment


@dataclass(frozen=True)
class Window:
    observations: tuple = ()
    raw: tuple = ()
    core: tuple = ()
    end_ns: int = 0
    terminal_loss: int = 0


class SegmentWriter:
    """Single submitter and one writer worker. Only finalization can wait."""
    def __init__(self, root, names, *, depth=8, window_limit=256, stage_hook=None):
        if depth < 1 or window_limit < 1:
            raise ValueError("invalid Capture bounds")
        root.mkdir(parents=True, exist_ok=False)
        self.root = root
        self.names = dict(names)
        self.limit = window_limit
        self.stage_hook = stage_hook
        self.queue = Queue(depth)
        self.dropped = self.dropped_observations = self.dropped_raw = 0
        self.terminal_loss = 0
        self.bytes_committed = 0
        self.segments = 0
        self.failure = None
        self.closed = False
        self.worker = Thread(target=self._write, name="vclp-mdf-writer")
        self.worker.start()

    def submit(self, window):
        if self.closed:
            raise RuntimeError("recording is closed")
        if (len(window.observations) > self.limit or len(window.raw) > self.limit
                or len(window.core) > 76):
            raise ValueError("Capture window exceeds admission")
        self.terminal_loss += window.terminal_loss
        try:
            self.queue.put_nowait(window)
            return True
        except Full:
            self.dropped += 1
            self.dropped_observations += len(window.observations)
            self.dropped_raw += len(window.raw)
            return False

    def _write(self):
        while (window := self.queue.get()) is not None:
            if self.failure:
                continue
            try:
                path = commit_segment(
                    self.root, self.segments,
                    lambda path: write_committed(
                        path, window.observations, self.names, raw_frames=window.raw,
                        core=window.core, terminal_loss=window.terminal_loss,
                        session_end_ns=window.end_ns),
                    stage_hook=self.stage_hook)
                self.bytes_committed += path.stat().st_size
                self.segments += 1
            except Exception as error:
                self.failure = error

    def close(self):
        if self.closed:
            raise RuntimeError("recording is closed")
        self.closed = True
        self.queue.put(None)
        self.worker.join()
        report = {"segments": self.segments, "bytes_committed": self.bytes_committed,
                  "dropped_windows": self.dropped, "dropped_observations": self.dropped_observations,
                  "dropped_raw": self.dropped_raw, "terminal_capture_loss": self.terminal_loss,
                  "status": "INCOMPLETE" if self.failure or self.dropped or self.terminal_loss else "COMPLETE"}
        if self.failure:
            report["error"] = str(self.failure)
        pending = self.root / "capture_status.json.tmp"
        with pending.open("w", encoding="utf-8") as file:
            json.dump(report, file, sort_keys=True)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        pending.replace(self.root / "capture_status.json")
        _sync_directory(self.root)
        return report
