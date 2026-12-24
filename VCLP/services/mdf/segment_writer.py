"""Bounded host segment writer using the shared MDF commit protocol."""
from dataclasses import dataclass
import json
import os
from time import perf_counter
from queue import Full, Queue
from threading import BoundedSemaphore, Thread
from uuid import UUID, uuid4

from core.datasets.revision import Dataset
from core.diagnostics.events import CoreEvent

from services.mdf.committed import write_committed
from services.mdf.native_segments import persist
from services.mdf.session_probe import _sync_directory, commit_segment, publish_manifest, scan_probe_session
from services.session.library import read_object
from services.session.run_identity import reserve_run
from services.storage.retention import Retention, RetentionRequest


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
    def __init__(self, root, names, *, depth=8, window_limit=256, stage_hook=None, catalog=None, datasets=(), dataset_group=None, activation_events=False, anchor_groups=8, group_channels=1, profile=False, dataset_limit=256, session_context=None, core_depth=0, retention_profile=None):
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
        self.artifact_budget = retention_profile.artifact_bytes if retention_profile else None
        self.artifact_bytes = (len(catalog.export()) if catalog is not None else 0) + sum(
            len(item.serialized) for item in self.datasets.values())
        if self.artifact_budget is not None and self.artifact_bytes > self.artifact_budget:
            raise ValueError("Initial immutable artifacts exceed retention admission")
        self.reserved_dataset = None
        run_counter = reserve_run(root.parent) if session_context is not None else None
        root.mkdir(parents=True, exist_ok=False)
        self.root = root
        self.session_id = uuid4()
        self.retention = Retention(retention_profile, session_context['started_ns']) if retention_profile else None
        if session_context is not None:
            manifest = {'schema_version': 1, 'session_id': str(self.session_id), 'segments': [], 'context': session_context,
                        'run_counter': run_counter}
            if catalog is not None:
                persist(root / f'catalog-{catalog.sha256}.json', catalog.export())
                manifest['catalog_sha256'] = catalog.sha256
            if self.retention:
                manifest['retention'] = {'events': {}, 'evicted_segments': 0, 'retained_bytes': 0,
                                         'confirmed_through_ns': self.retention.latest_ns}
            publish_manifest(root, manifest)
        self.names = dict(names)
        self.limit = window_limit
        self.stage_hook = stage_hook
        calibration_depth = 2 if core_depth else 0
        control_depth = 2 if self.retention else 0
        critical_depth = 2 if core_depth else 0
        self.queue = Queue(depth + core_depth + calibration_depth + control_depth + critical_depth)
        self.critical_slots = BoundedSemaphore(critical_depth) if critical_depth else None
        self.control_slots = BoundedSemaphore(control_depth) if control_depth else None
        self.calibration_slots = BoundedSemaphore(calibration_depth) if calibration_depth else None
        self.user_slots = BoundedSemaphore(depth) if core_depth else None
        self.core_slots = BoundedSemaphore(core_depth) if core_depth else None
        self.dropped_core = 0
        self.losses = {}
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
        if verified.identity not in self.datasets:
            if len(self.datasets) >= self.dataset_limit:
                raise ValueError("dataset registry exceeds admission")
            size = len(verified.serialized)
            if self.artifact_budget is not None and self.artifact_bytes + size > self.artifact_budget:
                raise ValueError("calibration artifact retention reservation exhausted")
            self.datasets[verified.identity] = verified
            self.artifact_bytes += size

    def reserve_calibration(self, dataset):
        """Reserve one window for the complete activation audit before arming."""
        if (self.calibration_reserved or self.queue.full() or self.failure is not None
                or self.input_error is not None or self.limit < 4):
            raise ValueError('Recording calibration reservation exhausted')
        if self.calibration_slots and not self.calibration_slots.acquire(blocking=False):
            raise ValueError('Recording calibration reservation exhausted')
        known = dataset.identity in self.datasets
        try:
            self.register_dataset(dataset)
        except Exception:
            if self.calibration_slots:
                self.calibration_slots.release()
            raise
        self.reserved_dataset = None if known else dataset.identity
        self.calibration_reserved = True

    def finish_calibration(self, window=None):
        if not self.calibration_reserved:
            raise RuntimeError('No calibration window reserved')
        self.calibration_reserved = False
        digest, self.reserved_dataset = self.reserved_dataset, None
        if window is None and digest is not None:
            self.artifact_bytes -= len(self.datasets.pop(digest).serialized)
        if window is None and self.calibration_slots:
            self.calibration_slots.release()
        if window is not None and not self._submit(window, reserved=bool(self.calibration_slots)):
            raise RuntimeError('Reserved calibration window was unavailable')

    def submit(self, window):
        return self._submit(window)

    def _submit(self, window, *, reserved=False):
        if self.closed:
            raise RuntimeError("recording is closed")
        if (len(window.observations) > self.limit or len(window.raw) > self.limit
                or len(window.core) > 76 or len(window.events) > self.limit or len(window.lookups) > self.limit):
            raise ValueError("Capture window exceeds admission")
        self.terminal_loss += window.terminal_loss
        slots = self._slots(window)
        admitted = reserved
        try:
            if slots and not admitted:
                admitted = slots.acquire(blocking=False)
                if not admitted:
                    raise Full
            if not slots and self.calibration_reserved and self.queue.qsize() >= self.queue.maxsize - 1:
                raise Full
            self.queue.put_nowait(window)
            self.peak_depth = max(self.peak_depth, self.queue.qsize())
            return True
        except Full:
            if slots and admitted:
                slots.release()
            self._loss("queue", window)
            self.dropped_core += bool(window.core or self._system_events(window))
            self.dropped += 1
            self.dropped_observations += len(window.observations)
            self.dropped_raw += len(window.raw)
            return False

    @staticmethod
    def _system_events(window):
        return bool(window.events) and all(event.kind not in (13, 16) for _, event in window.events)

    def _slots(self, item):
        if isinstance(item, RetentionRequest):
            return self.control_slots
        if self._system_events(item) and self.critical_slots:
            return self.critical_slots
        if item.core and self.core_slots:
            return self.core_slots
        if item.events and self.calibration_slots:
            return self.calibration_slots
        return self.user_slots

    def request_retention(self, request):
        if self.closed or self.failure or not self.control_slots:
            raise ValueError('Retention service unavailable')
        if not self.control_slots.acquire(blocking=False):
            raise ValueError('Retention request queue is full')
        self.queue.put_nowait(request)

    def _items(self):
        while True:
            item = self.queue.get()
            try:
                if item is None:
                    return
                slots = self._slots(item)
                if slots:
                    slots.release()
                yield item
            finally:
                self.queue.task_done()

    def lease_snapshot(self, identity):
        if not self.retention:
            raise ValueError('This recording has no active snapshot support')
        with self.retention.reader_lock:
            if self.closed or self.failure:
                raise ValueError('Recording is no longer an active lease source')
            manifest = json.loads((self.root / 'manifest.json').read_bytes())
            if manifest.get('session_id') != identity:
                raise ValueError('Recording identity changed')
            return manifest, self.retention.admit_reader(manifest)

    def _retain(self, request):
        operation = {'operation': request.operation, 'event': request.event, 'timestamp_ns': request.timestamp_ns}
        try:
            if self.failure:
                raise ValueError('Writer unavailable')
            with self.retention.reader_lock:
                manifest = json.loads((self.root / 'manifest.json').read_bytes())
                self.retention.request(manifest, request)
                removed = self.retention.trim(manifest, manifest['segments'], self.retention.latest_ns)
                publish_manifest(self.root, manifest)
                self._retained(manifest, removed)
            operation['status'] = 'COMMITTED'
        except ValueError as error:
            operation.update(status='REJECTED', reason=str(error))
        except OSError as error:
            self.failure = error
            operation.update(status='FAILED', reason=str(error))
        self.retention.last_operation = operation

    def _retained(self, manifest, removed):
        self.retention.update_status(manifest)
        for item in removed:
            (self.root / item['name']).unlink()
        if removed:
            _sync_directory(self.root)

    def _write(self):
        for window in self._items():
            if isinstance(window, RetentionRequest):
                self._retain(window)
                continue
            if self.failure:
                self._count_failed(window)
                continue
            lock_acquired = False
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
                retained = None

                def update(manifest, entry, size):
                    nonlocal retained, lock_acquired
                    if self.retention is None:
                        entry.update(start_ns=self._start_ns(window), end_ns=window.end_ns, size=size)
                        manifest['segments'].append(entry)
                        return
                    self.retention.reader_lock.acquire()
                    lock_acquired = True
                    removed = self.retention.commit(manifest, entry, self._start_ns(window), window.end_ns, size)
                    retained = manifest, removed

                path = commit_segment(
                    self.root, self.segments,
                    lambda path: write_committed(
                        path, window.observations, self.names, raw_frames=window.raw,
                        core=window.core, terminal_loss=window.terminal_loss,
                        session_end_ns=window.end_ns, core_events=events, lookups=window.lookups, anchors=anchors,
                        group_channels=self.group_channels, timings=timings),
                    stage_hook=self.stage_hook, update_manifest=update)
                if timings is not None:
                    timings["artifact_prepare_s"] = prepared - work_start
                    timings["manifest_and_sync_s"] = max(0., perf_counter() - prepared - sum(
                        value for key, value in timings.items() if key != "artifact_prepare_s"))
                    self.timings.append(timings)
                self.bytes_committed += path.stat().st_size
                self.segments += 1
                if retained:
                    self._retained(*retained)
                if self.activation_events:
                    self.group_anchors.update(checkpoints)
                    self.last_boundary_ns = window.end_ns
            except Exception as error:
                self.failure = error
                self._count_failed(window)
            finally:
                if lock_acquired:
                    self.retention.reader_lock.release()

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

    @staticmethod
    def _start_ns(window):
        observation = min((row.capture_ns if row.capture_ns is not None else row.dispatch_ns
                           for row in window.observations), default=window.end_ns)
        return min(observation, window.lookups[0][0]) if window.lookups else observation

    def _loss(self, kind, window):
        # Each kind is updated by exactly one owner. Keep the aggregate span
        # and count rather than expanding records during a prolonged stall.
        previous = self.losses.get(kind)
        start = self._start_ns(window)
        self.losses[kind] = {"first_ns": min(previous["first_ns"], start) if previous else start,
                             "last_ns": max(previous["last_ns"], window.end_ns) if previous else window.end_ns,
                             "windows": previous["windows"] + 1 if previous else 1}

    def _count_failed(self, window):
        self._loss("writer", window)
        self.failed_windows += 1
        self.failed_observations += len(window.observations)
        self.failed_raw += len(window.raw)

    def fail_input(self, error):
        """Mark producer failure before finalization of already admitted data."""
        if self.closed:
            raise RuntimeError("recording is closed")
        self.input_error = str(error) or type(error).__name__

    def close(self, *, logging_report=None):
        if self.closed:
            raise RuntimeError("recording is closed")
        self.closed = True
        self.queue.put(None)
        self.worker.join()
        incomplete = self.failure or self.input_error or self.dropped or self.terminal_loss
        report = {"segments": self.segments, "bytes_committed": self.bytes_committed,
                  "dropped_windows": self.dropped, "dropped_observations": self.dropped_observations,
                  "dropped_raw": self.dropped_raw, "dropped_core": self.dropped_core, "failed_windows": self.failed_windows,
                  "failed_observations": self.failed_observations, "failed_raw": self.failed_raw,
                  "observed_queue_peak": self.peak_depth,
                  "terminal_capture_loss": self.terminal_loss, "loss_spans": self.losses,
                  "status": "INCOMPLETE" if incomplete else "COMPLETE"}
        if self.failure:
            report["error"] = str(self.failure)
        if self.input_error:
            report["input_error"] = self.input_error
        if logging_report is not None:
            report["logging"] = logging_report
            if logging_report["missed_core"] or any(
                data["missed"] or data["unavailable"] for data in logging_report["sources"].values()
            ):
                report["status"] = "INCOMPLETE"
        if self.retention:
            report["retention"] = {**self.retention.status, "artifact_bytes": self.artifact_bytes,
                                   "artifact_budget_bytes": self.artifact_budget}
            report["segments"] = report["retention"]["retained_segments"]
            report["last_retention_operation"] = self.retention.last_operation
            if (self.failure or report["status"] == "INCOMPLETE"
                    or any(event["status"] in ("COLLECTING", "MISSING_PREHISTORY")
                           for event in report["retention"]["events"].values())):
                report["status"] = "INCOMPLETE"
            manifest_path = self.root / "manifest.json"
            try:
                manifest = json.loads(manifest_path.read_bytes())
                manifest["recording_outcome"] = {"status": report["status"], "loss_spans": self.losses,
                                                 "logging": logging_report}
                publish_manifest(self.root, manifest)
            except OSError as error:
                report.update(status="INCOMPLETE", manifest_error=str(error))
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
    """Report durable history and any unverified tail without altering old files."""
    try:
        try:
            manifest = read_object(root / "manifest.json")
        except FileNotFoundError:
            manifest = {"schema_version": 1, "segments": []}
        scan = scan_probe_session(root, manifest=manifest)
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
    segments = tuple(sorted(scan["complete"]))
    last_end = None
    if segments:
        final = next(item for item in manifest["segments"] if item["name"] == segments[-1])
        end_ns = final.get("end_ns")
        if type(end_ns) is int and end_ns >= 0:
            last_end = end_ns
    return {
        "status": "COMPLETE" if complete else "INCOMPLETE",
        "segments": segments,
        "scan": scan,
        "capture_report": report,
        "session_id": manifest.get("session_id"),
        "discontinuity": None if complete else {
            "reason": "UNFINALIZED_WRITER" if report.get("status") in (None, "OPEN") else "INCOMPLETE_CAPTURE",
            "last_verified_segment": segments[-1] if segments else None,
            "last_verified_end_ns": last_end,
            "terminal_loss_reported": report.get("terminal_capture_loss"),
            "unverified_tail_end_ns": None,
        },
    }
