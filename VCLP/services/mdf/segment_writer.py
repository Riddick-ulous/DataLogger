"""Bounded host segment writer using the shared MDF commit protocol."""
from dataclasses import dataclass
import json
import os
from time import perf_counter
from queue import Full, Queue
from threading import Thread
from uuid import UUID, uuid4

from core.datasets.revision import Dataset
from core.diagnostics.events import CoreEvent

from services.mdf.committed import write_committed
from services.mdf.native_segments import persist
from services.mdf.session_probe import _sync_directory, commit_segment, publish_manifest, scan_probe_session


@dataclass(frozen=True)
class Window:
    observations: tuple = ()
    raw: tuple = ()
    core: tuple = ()
    end_ns: int = 0
    terminal_loss: int = 0
    events: tuple = ()
    lookups: tuple = ()


class SegmentWriter:
    """Single submitter and one writer worker. Only finalization can wait."""
    def __init__(self, root, names, *, depth=8, window_limit=256, stage_hook=None, catalog=None, datasets=(), dataset_group=None, activation_events=False, anchor_groups=8, group_channels=1, profile=False, dataset_limit=256, session_context=None):
        if depth < 1 or window_limit < 1 or anchor_groups < 1 or dataset_limit < 1:
            raise ValueError("invalid Capture bounds")
        self.catalog, self.dataset_limit = catalog, dataset_limit
        self.datasets = {item.identity: Dataset.load(catalog, item.serialized, item.identity)
                         for item in datasets}
        if len(self.datasets) > self.dataset_limit:
            raise ValueError("dataset registry exceeds admission")
        if self.datasets and not activation_events and not isinstance(dataset_group, UUID):
            raise ValueError("dataset group identity is required")
        self.dataset_group = dataset_group
        self.activation_events = activation_events
        self.checkpoint_sequence = 0
        self.active_checkpoint = None
        self.group_channels = group_channels
        self.profile = profile
        self.timings = []
        self.anchor_groups = anchor_groups
        self.group_anchors = {}
        self.last_boundary_ns = 0
        root.mkdir(parents=True, exist_ok=False)
        self.root = root
        if session_context is not None:
            manifest = {'schema_version': 1, 'session_id': str(uuid4()), 'segments': [], 'context': session_context}
            if catalog is not None:
                persist(root / f'catalog-{catalog.sha256}.json', catalog.export())
                manifest['catalog_sha256'] = catalog.sha256
            publish_manifest(root, manifest)
        self.names = dict(names)
        self.limit = window_limit
        self.stage_hook = stage_hook
        self.queue = Queue(depth)
        self.calibration_reserved = False
        self.dropped = self.dropped_observations = self.dropped_raw = 0
        self.terminal_loss = 0
        self.bytes_committed = 0
        self.segments = 0
        self.failure = None
        self.closed = False
        self.input_error = None
        self.failed_windows = self.failed_observations = self.failed_raw = 0
        self.peak_depth = 0
        self._write_status({"status": "OPEN"})
        self.worker = Thread(target=self._write, name="vclp-mdf-writer")
        self.worker.start()

    def register_dataset(self, dataset):
        """One control owner adds an immutable artifact before submitting events."""
        if self.closed or not self.activation_events or self.catalog is None:
            raise RuntimeError("dynamic dataset admission unavailable")
        verified = Dataset.load(self.catalog, dataset.serialized, dataset.identity)
        if verified.identity not in self.datasets and len(self.datasets) >= self.dataset_limit:
            raise ValueError("dataset registry exceeds admission")
        self.datasets[verified.identity] = verified

    def reserve_calibration(self, dataset):
        """Reserve one window for the complete activation audit before arming."""
        if (self.calibration_reserved or self.queue.full() or self.failure is not None
                or self.input_error is not None or self.limit < 4):
            raise ValueError('Recording calibration reservation exhausted')
        self.register_dataset(dataset)
        self.calibration_reserved = True

    def finish_calibration(self, window=None):
        if not self.calibration_reserved:
            raise RuntimeError('No calibration window reserved')
        self.calibration_reserved = False
        if window is not None and not self.submit(window):
            raise RuntimeError('Reserved calibration window was unavailable')

    def submit(self, window):
        if self.closed:
            raise RuntimeError("recording is closed")
        if (len(window.observations) > self.limit or len(window.raw) > self.limit
                or len(window.core) > 76 or len(window.events) > self.limit or len(window.lookups) > self.limit):
            raise ValueError("Capture window exceeds admission")
        self.terminal_loss += window.terminal_loss
        try:
            if self.calibration_reserved and self.queue.qsize() >= self.queue.maxsize - 1:
                raise Full
            self.queue.put_nowait(window)
            self.peak_depth = max(self.peak_depth, self.queue.qsize())
            return True
        except Full:
            self.dropped += 1
            self.dropped_observations += len(window.observations)
            self.dropped_raw += len(window.raw)
            return False

    def _write(self):
        while (window := self.queue.get()) is not None:
            if self.failure:
                self._count_failed(window)
                continue
            try:
                work_start = perf_counter()
                events = window.events
                anchors = ()
                if self.activation_events:
                    checkpoints = {event.subject: event for _, event in events if event.kind == 16}
                    if len(self.group_anchors.keys() | checkpoints.keys()) > self.anchor_groups:
                        raise ValueError("calibration anchor groups exceed admission")
                    anchors = tuple((self.last_boundary_ns, event) for event in self.group_anchors.values())
                    for _, event in anchors:
                        self._persist_dataset(event.artifact.hex())
                if self.activation_events:
                    for _, event in events:
                        if event.kind in (13, 16):
                            self._persist_dataset(event.artifact.hex())
                else:
                    if events:
                        raise ValueError("explicit calibration events require admission")
                    events = self._checkpoints(window)
                timings = {} if self.profile else None
                prepared = perf_counter()
                path = commit_segment(
                    self.root, self.segments,
                    lambda path: write_committed(
                        path, window.observations, self.names, raw_frames=window.raw,
                        core=window.core, terminal_loss=window.terminal_loss,
                        session_end_ns=window.end_ns, core_events=events, lookups=window.lookups, anchors=anchors,
                        group_channels=self.group_channels, timings=timings),
                    stage_hook=self.stage_hook)
                if timings is not None:
                    timings["artifact_prepare_s"] = prepared - work_start
                    timings["manifest_and_sync_s"] = max(0., perf_counter() - prepared - sum(
                        value for key, value in timings.items() if key != "artifact_prepare_s"))
                    self.timings.append(timings)
                self.bytes_committed += path.stat().st_size
                self.segments += 1
                if self.activation_events:
                    self.group_anchors.update(checkpoints)
                    self.last_boundary_ns = window.end_ns
            except Exception as error:
                self.failure = error
                self._count_failed(window)

    def _checkpoints(self, window):
        if not self.datasets:
            return ()
        events = []
        for row in window.observations:
            if not row.parameter_revision:
                continue
            identity = (row.boot, row.parameter_revision)
            if identity == self.active_checkpoint:
                continue
            digest = row.parameter_revision.hex()
            self._persist_dataset(digest)
            self.checkpoint_sequence += 1
            event = CoreEvent(1, 16, 5, row.generation, row.epoch, row.dispatch_ns,
                              self.checkpoint_sequence, UUID(bytes=row.boot), row.domain,
                              row.node, row.core, 1, row.dispatch_ns, self.dataset_group,
                              row.parameter_revision, 1, self.checkpoint_sequence,
                              UUID("31fc0c9d-0b08-5110-aff5-2336f3519a64"))
            events.append((row.dispatch_ns, event))
            self.active_checkpoint = identity
        return events

    def _persist_dataset(self, digest):
        dataset = self.datasets.get(digest)
        if dataset is None:
            raise ValueError("unregistered active dataset revision")
        path = self.root / f"dataset-{digest}.json"
        if path.exists():
            if path.read_bytes() != dataset.serialized:
                raise ValueError("corrupted dataset artifact")
        else:
            pending = path.with_suffix(".tmp")
            with pending.open("wb") as file:
                file.write(dataset.serialized)
                file.flush()
                os.fsync(file.fileno())
            pending.replace(path)
            _sync_directory(self.root)

    def _count_failed(self, window):
        self.failed_windows += 1
        self.failed_observations += len(window.observations)
        self.failed_raw += len(window.raw)

    def fail_input(self, error):
        """Mark producer failure before finalization of already admitted data."""
        if self.closed:
            raise RuntimeError("recording is closed")
        self.input_error = str(error) or type(error).__name__

    def close(self):
        if self.closed:
            raise RuntimeError("recording is closed")
        self.closed = True
        self.queue.put(None)
        self.worker.join()
        incomplete = self.failure or self.input_error or self.dropped or self.terminal_loss
        report = {"segments": self.segments, "bytes_committed": self.bytes_committed,
                  "dropped_windows": self.dropped, "dropped_observations": self.dropped_observations,
                  "dropped_raw": self.dropped_raw, "failed_windows": self.failed_windows,
                  "failed_observations": self.failed_observations, "failed_raw": self.failed_raw,
                  "observed_queue_peak": self.peak_depth,
                  "terminal_capture_loss": self.terminal_loss,
                  "status": "INCOMPLETE" if incomplete else "COMPLETE"}
        if self.failure:
            report["error"] = str(self.failure)
        if self.input_error:
            report["input_error"] = self.input_error
        self._write_status(report)
        return report

    def _write_status(self, report):
        pending = self.root / "capture_status.json.tmp"
        with pending.open("w", encoding="utf-8") as file:
            json.dump(report, file, sort_keys=True)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        pending.replace(self.root / "capture_status.json")
        _sync_directory(self.root)


def recover_capture(root):
    """Report durable segments and explicit incompleteness after a host restart."""
    try:
        scan = scan_probe_session(root)
    except (ValueError, OSError) as exc:
        # A corrupt manifest cannot authorize any segment, even if a file
        # happens to be independently readable.
        return {"status": "INCOMPLETE", "segments": (), "scan": {},
                "capture_report": {}, "manifest_error": str(exc)}
    status_path = root / "capture_status.json"
    try:
        report = json.loads(status_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        report = {}
    if not isinstance(report, dict):
        report = {}
    failures = any(items for kind, items in scan.items() if kind != "complete")
    complete = (report.get("status") == "COMPLETE" and
                report.get("segments") == len(scan["complete"]) and not failures)
    return {
        "status": "COMPLETE" if complete else "INCOMPLETE",
        "segments": tuple(sorted(scan["complete"])),
        "scan": scan,
        "capture_report": report,
    }
