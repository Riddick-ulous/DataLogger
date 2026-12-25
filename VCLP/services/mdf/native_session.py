"""Control plane for one admitted Linux Virtual ECU native recording."""
import hashlib
import json
import os
from pathlib import Path
from struct import pack
import subprocess
from threading import RLock
from time import monotonic, monotonic_ns, sleep
from uuid import UUID, uuid4, uuid5

from core.diagnostics.events import CoreEvent, RECORD
from core.diagnostics.profiles import logging_plan
from services.calibration.journal import CalibrationEvents
from services.mdf.native.profile_b import compile_group
from services.mdf.native_can_session import NativeCanSession
from services.mdf.native_core import NativeCore
from services.mdf.native_diagnostics import NativeDiagnostic
from services.mdf.native_segments import NativeSegments, manifest_prefix_hash, persist
from services.mdf.session_probe import publish_manifest, scan_probe_session
from services.session.run_identity import reserve_run
from services.storage.retention import Retention, RetentionRequest

CORE_CHANNEL_IDS = {row["name"]: UUID(row["uuid"])
                    for row in logging_plan([])["system_core"]["periodic"]}


def raw_can_failed(result):
    return bool(result and any(result.get(key) for key in
                               ("lost", "terminal_loss", "error", "writer_exit")))


class NativeSession:
    def __init__(self, path, binary, bank, handles, active, boot, interval, now, segment_rows=0, event_capacity=256, can_writer=None, fifo_bytes=4096, profile="B", periodic=False, phase_ns=0, group=0, diagnostics=(), block_count=0, diagnostic_segment_rows=0, can_segment_rows=0, online_events=False, authored_task=None, parent_session_id=None, parent_event_start_index=0, provider_observations=None, linux_metrics=None, logging_generation=None, logging_table=None, logging_selections=None, retention_profile=None, retention_owner=None):
        self.bank = bank
        self.provider_observations = provider_observations
        self.linux_metrics = linux_metrics
        self.group = group
        self.authored_task = authored_task
        if logging_generation is not None and (type(logging_generation) is not int or
                                               not 1 <= logging_generation < 2**32):
            raise ValueError("invalid active Logging Table generation")
        self.logging_generation = logging_generation
        self.logging_table = logging_table
        self.logging_selections = tuple(logging_selections) if logging_selections is not None else None
        self.burst_admitted = bool(self.logging_selections and any(
            item.get("burst_interval_ns", 0) and item.get("burst_duration_ns", 0)
            for item in self.logging_selections))
        self.trigger_requests = []
        self.mandatory_only = group == 0 and not handles
        self.parent_session_id = str(parent_session_id) if parent_session_id else None
        self.child_sessions = {}
        self.parent_event_start_index = parent_event_start_index
        self.parent_event_end_index = None
        self.session_global = group == 0
        self.authored_group = False
        self.authored_bindings = None
        self.authored_contexts = ()
        self.authored_conditions = ()
        owner = None
        if authored_task is not None:
            actual_task, self.authored_bindings = bank.capture_task_for(handles)
            if actual_task != authored_task or profile != "A" or periodic:
                raise ValueError("Authored direct Capture requires one coherent publication group")
            if bank.revision() != active.identity:
                raise ValueError("authored native Dataset changed during recording admission")
            owner = bank.core_counters()
            if owner["boot"] != boot:
                raise ValueError("authored Capture owner boot changed during admission")
            owner_generation = owner["generation"]
        elif profile == "B" and hasattr(bank, "capture_group_for") and (periodic or self.logging_selections is not None):
            if self.logging_selections is not None:
                self.authored_bindings, self.authored_contexts, self.authored_conditions = \
                    bank.capture_logging_group_for(handles, self.logging_selections)
            else:
                raw_bindings, self.authored_contexts = bank.capture_group_for(handles)
                self.authored_bindings = tuple((*binding, 0xFFFFFFFF) for binding in raw_bindings)
            if bank.revision() != active.identity:
                raise ValueError("authored native Dataset changed during recording admission")
            owner = bank.core_counters()
            if owner["boot"] != boot:
                raise ValueError("authored Profile B owner boot changed during admission")
            owner_generation = owner["generation"]
            self.authored_group = True
        elif self.mandatory_only and hasattr(bank, "core_counters"):
            if bank.revision() != active.identity:
                raise ValueError("mandatory recording Dataset changed during admission")
            owner = bank.core_snapshot() if hasattr(bank, "core_snapshot") else bank.core_counters()
            if owner["boot"] != boot:
                raise ValueError("mandatory recording owner boot changed during admission")
            owner_generation = owner["generation"]
        else:
            owner_generation = 3
        self.fifo_bytes = fifo_bytes
        self.binary = binary
        self.event_file_sha256 = None
        self.lifecycle_sha256 = None
        self.session_id = uuid4()
        self.retention_owner = retention_owner if retention_owner is not None else self
        self.retention = (self.retention_owner.retention if retention_owner is not None else
                          Retention(retention_profile, now, segment_key="retention_segments")
                          if retention_profile is not None else None)
        self.retention_streams = {} if retention_owner is None else None
        # Every writer publishes a contiguous sequence. Retaining one high
        # watermark per admitted stream avoids a per-segment history set.
        self.retention_committed = {} if retention_owner is None else None
        self.retention_stopped = False
        self.retention_error = None
        self.retention_rejections = 0
        self.retention_reserved_bps = 0
        self.run_counter = reserve_run(path.parent) if self.session_global else None
        self.lifecycle_events = []
        self.online_events = online_events
        self.event_streams = {}
        self.event_errors = {}
        self.event_produced = {}
        self.event_persisted = {}
        self.system_events = []
        self.system_event_count = 0
        self.system_event_capacity = event_capacity
        self.system_event_exhausted = False
        self.system_event_sequences = {}
        self.last_core_misses = None
        self.last_core_snapshot_ns = None
        self.last_storage_state = None
        self.system_event_file_sha256 = None
        self.can_result = None
        self.diagnostic_results = {}
        self.diagnostics = {}
        self.core = NativeCore(path, binary, self.session_id) if group == 0 else None
        self.core_result = None
        self.start_ns = now
        self.core_clock_origin_monotonic_ns = monotonic_ns()
        self.core_next_acquisition_monotonic_ns = 0
        self.core_missed_intervals = 0
        self.period_ns = interval if periodic else 0
        self.next_sample_ns = now + phase_ns
        self.missed_samples = 0
        self.rejected_samples = 0
        self.selected_channels = len(handles)
        candidate_period = interval if periodic else (
            bank.task_period_ns(authored_task) if authored_task is not None else max(1, interval))
        if self.logging_selections is not None:
            self.reserved_rate = sum((1_000_000_000 + item['interval_ns'] - 1) // item['interval_ns']
                                     for item in self.logging_selections)
        else:
            self.reserved_rate = ((len(handles) * 1_000_000_000 + candidate_period - 1) // candidate_period
                                  if candidate_period else 0)
        self.max_dispatch_late_ns = 0
        self.unavailable_samples = 0
        self.last_schedule_ns = None
        self.last_capture_ns = None
        self.acquisition_fenced = False
        self.acquisition_fence = None
        self.user_capture_start_fence = None
        self.user_acquisition_fence = None
        self.raw_acquisition_fence = None
        self.path = path
        self.root = path
        self.reader_lock = RLock()
        self.reader_leases = {}
        self.retention_reader_leases = {}
        self.references = {}
        self.events = []
        self.calibration_event_count = 0
        self.event_capacity = event_capacity
        self.event_exhausted = False
        event_node = owner["node"] if self.mandatory_only and owner and "node" in owner else 1
        self.encoder = CalibrationEvents(UUID(hex=boot), UUID(int=4), UUID(int=5),
                                         generation=owner_generation,
                                         domain=1 if authored_task is not None or self.authored_group or
                                         self.mandatory_only else 10,
                                         node=event_node, core=0)
        plan = compile_group(bank.catalog, handles, profile=profile) if handles else None
        if plan is not None and not block_count and plan.record_bytes > min(fifo_bytes, 4096):
            raise ValueError("native recording row exceeds atomic FIFO write capacity")
        objects = [bank.catalog.resolve(handle)["object_id"] for handle in handles]
        slots = " ".join(str(bank.record_outputs[identity]) for identity in objects)
        task_core = (bank.capture_core_for(authored_task) if authored_task is not None else
                     bank.capture_core_for(self.authored_contexts[0]['task']) if self.authored_group else 0)
        self.owner_identity = (boot, owner_generation)
        owner_node = owner["node"] if self.mandatory_only and owner and "node" in owner else 1
        owner_core = 0
        self.context = {"boot": boot, "generation": owner_generation,
                        "recording_session_id": str(self.session_id),
                        "run_counter": self.run_counter,
                        "parent_recording_session_id": self.parent_session_id,
                        "node": owner_node, "domain": 1 if authored_task is not None or self.authored_group or self.mandatory_only else 10,
                        "core": owner_core if self.mandatory_only else task_core,
                        "task": 0 if self.mandatory_only else authored_task or 9,
                        "epoch": 0, "id": 1,
                        "catalog": plan.catalog_sha256 if plan else bank.catalog.sha256, "interval_ns": interval,
                        "logging_config_generation": logging_generation,
                        "objects": objects, "profile": profile,
                        "capture_phase_ns": self.next_sample_ns if periodic else None}
        if self.authored_group:
            objects_by_context = {entry["id"]: [] for entry in self.authored_contexts}
            for handle, (_, _, _, context_id, _) in zip(handles, self.authored_bindings, strict=True):
                objects_by_context[context_id].append(bank.catalog.resolve(handle)["object_id"])
            self.contexts = [dict(context, recording_session_id=str(self.session_id),
                                  parent_recording_session_id=self.parent_session_id,
                                  catalog=plan.catalog_sha256, interval_ns=interval,
                                  profile=profile, capture_phase_ns=self.next_sample_ns,
                                  objects=objects_by_context[context["id"]])
                             for context in self.authored_contexts]
            self.source_context = self.contexts[0]
        elif self.mandatory_only:
            self.contexts = [self.context]
            self.source_context = self.context
        else:
            self.contexts = [self.context, dict(self.context, id=2, core=1, task=10)]
            self.source_context = (self.contexts[1] if profile == "A" and
                                   bank.catalog.resolve(handles[0])["owner"] == "Task10" else self.context)
        path.mkdir()
        self.segments = NativeSegments(path, stream_id=f"user-group:{group}")
        if self.session_global and self.retention is not None:
            manifest_path = path / "manifest.json"
            manifest = json.loads(manifest_path.read_bytes()) if manifest_path.exists() else {
                "schema_version": 1, "segments": []}
            manifest.setdefault("retention_segments", [])
            manifest.setdefault("retention", {"events": {}, "evicted_segments": 0,
                                              "retained_bytes": 0,
                                              "confirmed_through_ns": now})
            persist(path / "manifest.json", json.dumps(manifest, sort_keys=True).encode())
            self._register_retention_stream("system-core", self.core)
            self._register_retention_stream("system-events", None)
            self._register_retention_stream("logging-events", None)
        if self.retention is not None and not self.mandatory_only:
            self._register_retention_stream(self.segments.stream_id, self.segments)
        self.segment_rows = segment_rows
        self.pending = None
        self.writer = None
        opened = False
        if self.mandatory_only:
            # Mandatory streams own their writers. No empty User layout, FIFO,
            # native User process, or fabricated User segment is created.
            self.references[active.identity] = 1
            persist(path / f"dataset-{active.identity}.json", active.serialized)
            self._persist_context()
            self._events([self.encoder.checkpoint(now, active.identity)])
        else:
            persist(path / "capture.tsv", plan.writer_layout().encode())
            fifo = path / "capture.fifo"
            os.mkfifo(fifo, 0o600)
            # Keep the FIFO connected during handoff so the sink cannot see EOF
            # before the Virtual ECU installs its nonblocking write endpoint.
            self.pending = path / "native.pending.mf4"
            with os.fdopen(os.open(fifo, os.O_RDWR | os.O_NONBLOCK), "rb"):
                with fifo.open("rb", buffering=0) as capture:
                    command = [binary, self.pending, path / "capture.tsv"]
                    if self.segment_rows:
                        command.append(str(self.segment_rows))
                    self.writer = subprocess.Popen(command, stdin=capture)
                try:
                    if authored_task is not None:
                        self.user_capture_start_fence = bank.capture_start(
                            authored_task, fifo, self.authored_bindings, active.identity, block_count or 32)
                        opened = True
                        self.references[active.identity] = 1
                        persist(path / f"dataset-{active.identity}.json", active.serialized)
                        self._persist_context()
                    elif self.authored_group:
                        bank.capture_group_start(group, fifo, interval, phase_ns, fifo_bytes,
                                                 block_count or 32, self.authored_bindings,
                                                 self.authored_contexts, self.logging_selections,
                                                 self.authored_conditions)
                        opened = True
                        self.add_dataset(active)
                    else:
                        self._command(f"12 {os.fsencode(fifo.resolve()).hex()} {0 if periodic else interval} {fifo_bytes} {int(profile == 'A')} {int(periodic)} {block_count} {len(handles)} {slots}", "record 1")
                        self.add_dataset(active)
                    opened = True
                    if self.session_global:
                        self._events([self.encoder.checkpoint(now, active.identity)])
                    elif self.parent_session_id:
                        # A child group's own immutable start anchor is not a
                        # second CAL-D stream. Later history is resolved through
                        # the verified parent segment plan and event artifacts.
                        self.events = [self._checkpoint_event(now, active.identity)]
                        self._persist_context()
                except BaseException:
                    if opened:
                        self._command("14")
                    self.writer.kill()
                    self.writer.wait()
                    raise
                finally:
                    fifo.unlink()
        try:
            self.can = None
            for kind in diagnostics:
                self.diagnostics[kind] = NativeDiagnostic(path, binary, bank, kind, diagnostic_segment_rows)
            self.can = NativeCanSession(path, can_writer, bank, can_segment_rows) if can_writer else None
            if self.can is not None:
                self.raw_capture_start_fence = dict(self.can.start_status)
                self._register_retention_stream("raw-can", self.can.segments)
            for kind, diagnostic in self.diagnostics.items():
                if diagnostic.segments is not None:
                    self._register_retention_stream(f"diagnostic:{kind}", diagnostic.segments)
        except BaseException:
            for endpoint in self.diagnostics.values():
                endpoint.close()
            if not self.mandatory_only:
                self._command("14")
                self.writer.kill()
                self.writer.wait()
            raise
        self.status = {"status": "OPEN"}
        self._logging_transition(now, 0, 2)
        persist(path / "recording-status.json", json.dumps(self.status).encode())

    def _retention_manifest(self):
        root = self.retention_owner
        path = root.path / "manifest.json"
        manifest = json.loads(path.read_bytes()) if path.is_file() else {
            "schema_version": 1, "segments": []}
        manifest.setdefault("retention_segments", [])
        manifest.setdefault("retention", {"events": {}, "evicted_segments": 0,
                                          "retained_bytes": 0, "confirmed_through_ns": root.start_ns})
        return manifest

    def _register_retention_stream(self, stream_id, owner):
        root = self.retention_owner
        if root.retention is None:
            return
        stream_root = getattr(owner, "root", root.path) if owner is not None else root.path
        prefix = ("" if stream_root == root.path else
                  stream_root.relative_to(root.path).as_posix())
        root.retention_streams[stream_id] = (owner, prefix)
        with root.reader_lock:
            manifest = root._retention_manifest()
            root.retention.register_stream(manifest, stream_id)
            root.retention.update_status(manifest)
            publish_manifest(root.path, manifest)

    def _register_retention_entries(self, stream_id, owner):
        root = self.retention_owner
        if root.retention is None or owner is None or root.retention_stopped:
            return
        if isinstance(owner, NativeSegments):
            manifest_path = owner.root / "manifest.json"
            entries = json.loads(manifest_path.read_bytes()).get("segments", []) if manifest_path.exists() else []
        else:
            entries = tuple(owner.segments)
        for item in entries:
            sequence = item.get("sequence")
            if type(sequence) is not int or sequence < 0:
                root.retention_error = f"invalid retention sequence for {stream_id}"
                root.retention_rejections += 1
                root._retention_fail_closed()
                continue
            if sequence <= root.retention_committed.get(stream_id, -1):
                continue
            start_ns, end_ns = item.get("capture_min_ns"), item.get("capture_max_ns")
            count = item.get("record_count")
            if (type(start_ns) is not int or type(end_ns) is not int or
                    type(count) is not int or count < 0):
                root.retention_rejections += 1
                root.retention_error = f"retention metadata unavailable for {stream_id} segment {sequence}"
                root.retention.last_operation = {"operation": "segment-commit", "stream": stream_id,
                                                 "sequence": sequence, "status": "FAILED",
                                                 "reason": root.retention_error}
                if hasattr(root, "status"):
                    root.status["status"] = "INCOMPLETE"
                root.retention_committed[stream_id] = sequence
                root._retention_fail_closed()
                continue
            try:
                local_name = item["name"]
                owner_obj, prefix = root.retention_streams[stream_id]
                relative = str(Path(prefix) / local_name) if prefix else local_name
                manifest_name = ("system-core-index.json" if isinstance(owner_obj, NativeCore) else
                                 str(Path(prefix) / "manifest.json") if prefix else "manifest.json")
                artifact_path = (owner_obj.root / local_name if isinstance(owner_obj, NativeSegments) else
                                 root.path / local_name)
                size = item.get("file_size", artifact_path.stat().st_size)
                digest = item.get("sha256")
                if (not artifact_path.is_file() or type(size) is not int or size != artifact_path.stat().st_size or
                        not isinstance(digest, str) or len(digest) != 64):
                    raise ValueError("retention artifact commit metadata or file is unavailable")
                retained = {"name": relative, "local_name": local_name,
                            "stream_manifest": manifest_name, "sequence": sequence,
                            "stream_id": stream_id, "record_count": count,
                            "sha256": digest, "plan_sha256": item.get("plan_sha256"),
                            "session_dependency": stream_id in
                            ("calibration-events", "logging-events", "system-events"),
                            "dependencies": [str(Path(prefix) / dependency) if prefix else dependency
                                             for dependency in item.get("dependencies", [])]}
                with root.reader_lock:
                    manifest = root._retention_manifest()
                    removed = root.retention.commit(manifest, retained, start_ns, end_ns, size,
                                                    stream_id=stream_id)
                    root.retention.update_status(manifest)
                    publish_manifest(root.path, manifest)
                    for obsolete in removed:
                        target, _ = root.retention_streams.get(obsolete["stream_id"], (None, ""))
                        if target is None or not target.evict(obsolete["sequence"]):
                            raise ValueError("retention eviction target is unavailable")
            except (OSError, ValueError, KeyError, TypeError) as error:
                root.retention_rejections += 1
                root.retention_error = str(error)
                root.retention.last_operation = {"operation": "segment-commit", "stream": stream_id,
                                                 "sequence": sequence, "status": "FAILED",
                                                 "reason": str(error)}
                if hasattr(root, "status"):
                    root.status["status"] = "INCOMPLETE"
                root.retention_committed[stream_id] = sequence
                root._retention_fail_closed()
                continue
            root.retention_committed[stream_id] = sequence

    def _retention_fail_closed(self):
        """Stop optional recording producers after a protection failure."""
        root = self.retention_owner
        if root.retention_stopped or root.retention_error is None:
            return
        root.retention_stopped = True
        root.status['status'] = 'INCOMPLETE'
        sessions = (root, *root.child_sessions.values())
        for session in sessions:
            try:
                session.fence_user_acquisition()
            except (OSError, RuntimeError, ValueError) as error:
                root.retention_error += f'; capture fence failed: {error}'
            if session.can is not None:
                try:
                    session.can.fence()
                except (OSError, RuntimeError, ValueError) as error:
                    root.retention_error += f'; Raw CAN fence failed: {error}'

    def _advance_retention_stream(self, stream_id, through_ns, *, idle=False, fence=None):
        root = self.retention_owner
        if root.retention is None or stream_id not in root.retention_streams:
            return
        with root.reader_lock:
            manifest = root._retention_manifest()
            root.retention.advance_stream(manifest, stream_id, through_ns, idle=idle, fence=fence)
            root.retention.update_status(manifest)
            publish_manifest(root.path, manifest)

    def request_retention(self, request):
        root = self.retention_owner
        if root.retention is None:
            raise ValueError("Native hybrid retention is not admitted")
        if root.retention_error is not None:
            raise ValueError("Native retention stopped after a committed-stream failure")
        with root.reader_lock:
            manifest = root._retention_manifest()
            try:
                root.retention.request(manifest, request)
            except ValueError as error:
                root.retention_rejections += 1
                root.retention.last_operation = {"operation": request.operation, "event": request.event,
                                                 "timestamp_ns": request.timestamp_ns,
                                                 "status": "REJECTED", "reason": str(error)}
                raise
            removed = root.retention.trim(manifest, root.retention._segments(manifest),
                                          root.retention.latest_ns)
            root.retention.update_status(manifest)
            publish_manifest(root.path, manifest)
            for obsolete in removed:
                target, _ = root.retention_streams.get(obsolete["stream_id"], (None, ""))
                if target is None or not target.evict(obsolete["sequence"]):
                    root.retention_error = "retention eviction target is unavailable"
                    root.retention_rejections += 1
                    raise ValueError(root.retention_error)
            root.retention.last_operation = {"operation": request.operation, "event": request.event,
                                             "timestamp_ns": request.timestamp_ns, "status": "COMMITTED"}
        return root.retention.status

    def _command(self, command, expected=None):
        if self.authored_task is not None:
            if command == "13":
                accepted, lost, high_water, pool_bytes = self.bank.capture_status(self.authored_task)
                return list(map(str, (accepted, lost, 0, 0, high_water, pool_bytes)))
            if command == "14":
                accepted, lost, high_water, pool_bytes = self.bank.capture_status(self.authored_task, stop=True)
                return list(map(str, (accepted, lost, 0, 0, high_water, pool_bytes)))
            if command.startswith("15 "):
                digest = command.split(" ", 1)[1]
                self.bank.capture_revision(self.authored_task, digest)
                return ["1"]
            raise RuntimeError("Unsupported authored direct-capture control command")
        if self.authored_group:
            if command == "13":
                status = self.bank.capture_group_status(self.group)
            elif command == "14":
                status = self.bank.capture_group_status(self.group, stop=True)
            elif command == "burst":
                if not self.burst_admitted:
                    raise ValueError("native capture group has no admitted burst reservation")
                return ["1" if self.bank.capture_group_burst(self.group) else "0"]
            elif command.startswith("15 "):
                self.bank.capture_group_revision(self.group, command.split(" ", 1)[1])
                return ["1"]
            elif command.startswith("21 "):
                result = self.bank.capture_group_sample(self.group, int(command.split(" ", 1)[1]))
                return ["sampled", str(result)]
            else:
                raise RuntimeError("Unsupported authored Profile B group control command")
            return list(map(str, (int(status["accepted"]), int(status["lost"]), 0,
                                  int(status["pool_bytes"]), int(status["high_water"]),
                                  int(status["pool_bytes"]))))
        action, _, args = command.partition(" ")
        self.bank.send(f"{action} {self.group} {args}".rstrip())
        reply = self.bank.reply()
        if not reply.startswith("record ") or (expected is not None and reply != expected):
            raise RuntimeError(f"native recording control rejected: {reply}")
        return reply.split()[1:]

    def add_dataset(self, dataset):
        self.validate_dataset_reference(dataset)
        digest = dataset.identity
        if digest in self.references:
            return
        root = self.retention_owner
        if root.retention is not None:
            artifact_paths = []
            sessions = (root, *root.child_sessions.values())
            for session in sessions:
                artifact_paths.extend(session.path / f"dataset-{identity}.json"
                                      for identity in session.references)
            candidate_path = self.path / f"dataset-{digest}.json"
            used = sum(item.stat().st_size for item in set(artifact_paths) if item.is_file())
            if candidate_path not in artifact_paths:
                used += len(dataset.serialized)
            if used > root.retention.profile.artifact_bytes:
                raise ValueError("native Dataset artifacts exceed retention reservation")
        persist(self.path / f"dataset-{digest}.json", dataset.serialized)
        if self.mandatory_only:
            pass
        elif self.authored_task is not None:
            self.bank.capture_revision(self.authored_task, digest)
        elif self.authored_group:
            self.bank.capture_group_revision(self.group, digest)
        else:
            self._command(f"15 {digest}", "record 1")
        self.references[digest] = len(self.references) + 1
        self._persist_context()

    def activate_burst(self, timestamp_ns, rule, *, source=None):
        """Activate this group's pre-admitted native burst reservation."""
        if not self.authored_group or not self.burst_admitted:
            return False
        if type(timestamp_ns) is not int or timestamp_ns < self.start_ns:
            raise ValueError("native trigger timestamp predates the recording")
        if len(self.trigger_requests) >= self.event_capacity:
            raise ValueError("native trigger event reservation exhausted")
        if not isinstance(rule, str) or not rule or len(rule) > 24:
            raise ValueError("invalid native trigger rule identity")
        source_record = None
        if source is not None:
            source_record = {
                "boot": source.boot.hex(), "node": source.node, "core": source.core,
                "task": source.task, "time_domain": source.domain, "epoch": source.epoch,
                "generation": source.generation, "release": source.release,
                "commit": source.commit, "dispatch_ns": source.dispatch_ns,
                "slot": source.slot, "scalar_type": source.type, "bits": source.bits,
                "quality": source.quality, "source_ns": source.source_ns,
                "source_seq": source.source_seq,
                "parameter_revision": source.parameter_revision.hex()
                if source.parameter_revision else None,
            }
        retention_state = "NOT_ADMITTED"
        if self.retention_owner.retention is not None:
            self.request_retention(RetentionRequest("trigger", rule, timestamp_ns, rule))
            retention_state = "PROTECTED"
        burst_reply = self._command("burst")
        if not burst_reply or burst_reply[0] != "1":
            raise RuntimeError("native Burst activation was rejected")
        self.trigger_requests.append({"time_ns": timestamp_ns, "rule": rule,
                                      "group": self.group, "status": "BURST_ACCEPTED",
                                      "retention": retention_state,
                                      "configuration_generation": self.logging_generation,
                                      "activation_monotonic_ns": getattr(
                                          self.bank, "last_burst_activation_monotonic_ns", None),
                                      "source": source_record})
        self._persist_context()
        return True

    def lease_snapshot(self, identity):
        """Pin a bounded immutable view of artifacts already finalized by this session."""
        if identity != str(self.session_id):
            raise ValueError("active native session identity changed")
        with self.reader_lock:
            now = monotonic()
            self.reader_leases = {token: deadline for token, deadline in self.reader_leases.items()
                                  if deadline > now}
            if len(self.reader_leases) >= 8:
                raise ValueError("active native reader lease capacity exhausted")
            manifest_path = self.path / "manifest.json"
            manifest = (json.loads(manifest_path.read_bytes()) if manifest_path.is_file()
                        else {"schema_version": 1, "segments": []})
            if not manifest.get("segments") and self.segments.committed:
                plan = (self.path / "capture-plan.json").read_bytes() if (self.path / "capture-plan.json").is_file() else None
                for number, final in sorted(self.segments.committed.items()):
                    with final.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    entry = {"name": final.name, "sha256": digest, "status": "COMPLETE"}
                    if plan is not None:
                        entry["plan_sha256"] = hashlib.sha256(plan).hexdigest()
                    manifest["segments"].append(entry)
            manifest.update(session_id=str(self.session_id), recording_session_id=str(self.session_id),
                            run_counter=self.run_counter,
                            status="OPEN", mode="MANDATORY_ONLY" if self.mandatory_only else "NATIVE")
            # Active downloads expose only immutable artifacts. The root plan,
            # indexes and manifests can still change while acquisition runs.
            candidates = []
            candidates.extend(f"dataset-{digest}.json" for digest in self.references)
            if self.core is not None:
                candidates.extend(item["name"] for item in self.core.segments)
            if self.can is not None and self.can.segments is not None:
                for item in self.can.segments.committed.values():
                    candidates.append(str(Path("raw-can") / item.name))
            for stream in self.event_streams.values():
                for item in stream.committed.values():
                    candidates.append(str(item.relative_to(self.path)))
                    candidates.append(str(item.with_suffix(".plan.json").relative_to(self.path)))
            artifacts = []
            for name in dict.fromkeys(candidates):
                artifact = self.path / name
                if artifact.is_file() and not artifact.is_symlink():
                    with artifact.open("rb") as stream:
                        artifacts.append({"name": name, "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
                                          "status": "COMPLETE"})
            manifest["mandatory_artifacts"] = artifacts
            child_groups, child_candidates = [], []
            for group, child in sorted(self.child_sessions.items()):
                prefix = child.path.relative_to(self.path).as_posix()
                child_groups.append({"group": group, "session_id": str(child.session_id),
                                     "path": prefix, "status": child.status.get("status", "OPEN")})
                child_candidates.extend(str(Path(prefix) / f"dataset-{digest}.json")
                                        for digest in child.references)
                if child.segments is not None:
                    for final in child.segments.committed.values():
                        child_candidates.extend((str(Path(prefix) / final.name),
                                                 str(Path(prefix) / final.with_suffix(".plan.json").name)))
            child_artifacts = []
            for name in dict.fromkeys(child_candidates):
                artifact = self.path / name
                if artifact.is_file() and not artifact.is_symlink():
                    with artifact.open("rb") as stream:
                        child_artifacts.append({"name": name,
                                                "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
                                                "status": "COMPLETE"})
            manifest["child_groups"] = child_groups
            manifest["child_artifacts"] = child_artifacts
            token = uuid4().hex
            self.reader_leases[token] = now + 30.0
            retention_owner = self.retention_owner
            if retention_owner.retention is not None:
                try:
                    with retention_owner.reader_lock:
                        retention_manifest = retention_owner._retention_manifest()
                        retained_token = retention_owner.retention.admit_reader(
                            retention_manifest, ttl_ns=30 * 1_000_000_000)
                except BaseException:
                    self.reader_leases.pop(token, None)
                    raise
                self.retention_reader_leases[token] = retained_token
            return manifest, token

    def reader_valid(self, token):
        with self.reader_lock:
            deadline = self.reader_leases.get(token)
            if deadline is None or deadline <= monotonic():
                self.reader_leases.pop(token, None)
                retained_token = self.retention_reader_leases.pop(token, None)
                if retained_token is not None:
                    self.retention_owner.retention.release_reader(retained_token)
                return False
            retained_token = self.retention_reader_leases.get(token)
            return (retained_token is None or
                    self.retention_owner.retention.reader_valid(retained_token))

    def release_reader(self, token):
        with self.reader_lock:
            self.reader_leases.pop(token, None)
            retained_token = self.retention_reader_leases.pop(token, None)
            if retained_token is not None:
                self.retention_owner.retention.release_reader(retained_token)

    def validate_dataset_reference(self, dataset):
        """Check immutable artifact and native dictionary capacity without mutation."""
        digest = dataset.identity
        if (not isinstance(digest, str) or hashlib.sha256(dataset.serialized).hexdigest() != digest or
                dataset.catalog_hash != self.context["catalog"]):
            raise ValueError("native recording revision artifact or Catalog admission failed")
        if digest not in self.references and len(self.references) >= 32:
            raise ValueError("native recording revision dictionary capacity exhausted")
        return digest

    def _persist_context(self):
        plan = {
            "source": self.source_context,
            "contexts": self.contexts, "revision_references": self.references,
            "calibration_events": self.events,
            "calibration_event_count": self.calibration_event_count,
            "online_events": {
                name: {"count": len(stream.committed), "prefix_sha256": manifest_prefix_hash(
                    json.loads((stream.root / "manifest.json").read_bytes())["segments"])}
                for name, stream in self.event_streams.items() if stream.committed
            },
            "system_event_count": self.system_event_count,
            "system_event_file_sha256": getattr(self, "system_event_file_sha256", None),
            "calibration_mdf_sha256": self.event_file_sha256,
            "lifecycle_mdf_sha256": self.lifecycle_sha256,
            "recording_session_id": str(self.session_id),
            "logging_table": self.logging_table,
            "native_trigger_requests": (
                list(self.trigger_requests) +
                [{**request, "group": group} for group, child in sorted(self.child_sessions.items())
                 for request in child.trigger_requests]
            ),
            "raw_can": self.can_result,
            "system_core": self.core_result,
            "lookup_diagnostics": self.diagnostic_results,
        }
        if self.parent_session_id:
            plan["parent_calibration_history"] = {
                "recording_session_id": self.parent_session_id,
                "event_start_index": self.parent_event_start_index,
                "event_end_index": self.parent_event_end_index,
            }
        persist(self.path / "capture-plan.json", json.dumps(plan, sort_keys=True).encode())

    def _events(self, observations):
        # Control-plane events are independent of measurement delivery and
        # remain available even if there is no subsequent publication.
        batch = [{"time_ns": ns, "record_v1": event.encode().hex()} for ns, event in observations]
        self.calibration_event_count += len(batch)
        if self.online_events:
            if len(batch) > self.event_capacity:
                self.event_exhausted = True
            elif batch:
                self._publish_events("calibration-events", batch)
        else:
            self.events.extend(batch)
        self._persist_context()

    def record_system_event(self, kind, *, time_ns, subject, producer, arg0=0, arg1=0,
                            node=None, core=0, count=1, first_ns=None, quality=1):
        """Append one bounded typed software event to the parent-owned event stream."""
        if not self.session_global:
            return False
        if (type(kind) is not int or not 1 <= kind <= 19 or type(count) is not int or
                not 1 <= count <= 0xFFFFFFFF or type(arg0) is not int or not 0 <= arg0 < 2**64 or
                type(arg1) is not int or not 0 <= arg1 < 2**64 or type(core) is not int or
                not 0 <= core <= 255 or time_ns is not None and
                (type(time_ns) is not int or not 0 <= time_ns < 2**64)):
            raise ValueError("System Core event fields are outside their admitted ranges")
        subject_id = subject if isinstance(subject, UUID) else UUID(str(subject))
        producer_id = producer if isinstance(producer, UUID) else UUID(str(producer))
        node_id = self.context["node"] if node is None else node
        if type(node_id) is not int or not 0 <= node_id <= 255:
            raise ValueError("System Core event node is outside the profile")
        key = (kind, node_id, core, subject_id, producer_id)
        sequence = self.system_event_sequences.get(key, 0) + 1
        if self.system_event_count >= self.system_event_capacity:
            self.system_event_exhausted = True
            return False
        known_time = time_ns is not None
        last_ns = time_ns if known_time else 0
        first = (last_ns if first_ns is None else first_ns) if known_time else 0
        if not 0 <= first <= last_ns:
            raise ValueError("System Core event interval is invalid")
        flags = (1 if known_time else 0) | (2 if count > 1 else 0)
        event = CoreEvent(quality if known_time else quality | 8, kind, flags,
                          self.context["generation"], self.context.get("epoch", 0), first,
                          sequence, UUID(hex=self.context["boot"]), self.context["domain"],
                          node_id, core, count, last_ns, subject_id, bytes(32), arg0, arg1, producer_id)
        row = {"time_ns": last_ns, "record_v1": event.encode().hex()}
        if self.online_events:
            self._publish_events("system-events", [row])
            if "system-events" in self.event_errors:
                return False
        else:
            self.system_events.append(row)
        self.system_event_sequences[key] = sequence
        self.system_event_count += 1
        if self.online_events:
            self._persist_context()
        return True

    def observe_core_snapshot(self, snapshot, recording_ns):
        """Turn observed per-core counter deltas into bounded aggregate events."""
        current = tuple(snapshot["core_misses"])
        if self.last_core_misses is not None:
            for core, (previous, value) in enumerate(zip(self.last_core_misses, current, strict=True)):
                delta = value - previous
                if delta <= 0:
                    continue
                name = f"System.Core.{core}.DeadlineMiss"
                self.record_system_event(
                    3, time_ns=recording_ns, first_ns=self.last_core_snapshot_ns if delta > 1 else recording_ns,
                    subject=CORE_CHANNEL_IDS[name], producer=uuid5(UUID(hex=self.context["boot"]),
                                                                    f"scheduler:{core}"),
                    node=snapshot["node"], core=core, count=delta, arg0=0,
                    arg1=snapshot["core_releases"][core])
        self.last_core_misses = current
        self.last_core_snapshot_ns = recording_ns

    def _checkpoint_event(self, time_ns, revision):
        """Use CalibrationEvents' typed timestamp/event serialization pair."""
        effective_ns, event = self.encoder.checkpoint(time_ns, revision)
        return {"time_ns": effective_ns, "record_v1": event.encode().hex()}

    def reserve_activation(self, dataset=None):
        if dataset is not None:
            self.validate_dataset_reference(dataset)
        # Child groups refer to the parent's mandatory CAL-D stream; they
        # reserve only their own immutable revision dictionary entries.
        if not self.session_global:
            return
        # Online writes drain one journal batch at a time. COMMIT needs
        # room for the audit record and its checkpoint in the same batch.
        needed = 2 if self.online_events else len(self.events) + 4
        if (self.event_exhausted or "calibration-events" in self.event_errors or
                needed > self.event_capacity):
            raise ValueError("mandatory calibration event reservation exhausted")

    def transition(self, entry):
        if self.session_global:
            self._events(self.encoder.transition(entry))

    def stats(self, close=False):
        if self.mandatory_only:
            result = {"values": 0, "lost": 0, "queue_pending_bytes": 0,
                      "queue_capacity_bytes": 0, "block_high_water": 0,
                      "block_pool_bytes": 0, "transport_failed": False,
                      "user_capture": "NOT_ADMITTED"}
            return self._add_retention_stats(result)
        transport_failed = False
        if self.authored_group:
            native = self.bank.capture_group_status(
                self.group, stop=close and not self.acquisition_fenced)
            if close:
                # The native dispatch strand detaches immediately. Its bounded
                # drain worker is reaped by subsequent control requests, so
                # poll the status boundary before waiting for FIFO EOF.
                deadline = monotonic() + 3.5
                while not native['drained'] and monotonic() < deadline:
                    sleep(0.001)
                    native = self.bank.capture_group_status(self.group)
                if not native['drained']:
                    native['failed'] = True
            accepted, lost = native["accepted"], native["lost"]
            pending, capacity = 0, native["pool_bytes"]
            peak, pool_bytes = native["high_water"], native["pool_bytes"]
            transport_failed = native["failed"]
        elif self.authored_task is not None:
            native = self.bank.capture_status_details(
                self.authored_task, stop=close and self.user_acquisition_fence is None)
            if close:
                # Profile A detaches on the owner strand. Polling its bounded
                # drain status keeps the application dispatch independent of
                # the FIFO consumer and prevents premature session completion.
                deadline = monotonic() + 3.5
                while not native['drained'] and monotonic() < deadline:
                    sleep(0.001)
                    native = self.bank.capture_status_details(self.authored_task)
                if not native['drained']:
                    native['failed'] = True
            accepted, lost = native['accepted'], native['lost']
            pending = 0 if native['drained'] else 1
            capacity = native['pool_bytes']
            peak, pool_bytes = native['high_water'], native['pool_bytes']
            transport_failed = native['failed']
        else:
            accepted, lost, pending, capacity, peak, pool_bytes = map(int, self._command("14" if close else "13"))
        result = {"values": accepted, "lost": lost, "queue_pending_bytes": pending,
                  "queue_capacity_bytes": capacity, "block_high_water": peak,
                  "block_pool_bytes": pool_bytes, "transport_failed": transport_failed}
        if self.authored_group:
            result['event_rate_suppressed'] = native.get('event_suppressed', 0)
        if self.authored_group and "scheduled" in native:
            result.update(scheduled_acquisition_intervals=native["scheduled"],
                          missed_acquisition_intervals=native["missed"],
                          unavailable_acquisition_intervals=native["unavailable"],
                          fresh_values=native.get("fresh_values", 0),
                          distinct_source_commits=native.get("distinct_source_commits", 0),
                          last_capture_attempt_ns=native["last_capture_ns"],
                          last_capture_monotonic_ns=native["last_capture_monotonic_ns"],
                          max_dispatch_late_ns=native["max_lateness_ns"])
        return self._add_retention_stats(result)

    def _add_retention_stats(self, result):
        root = self.retention_owner
        if root.retention is None:
            return result
        total = sum(sequence + 1 for sequence in root.retention_committed.values())
        retained = int(root.retention.status.get('retained_segments', 0))
        evicted = int(root.retention.status.get('evicted_segments', 0))
        result["retention"] = {**root.retention.status,
                               "total_segments_committed": total,
                               "total_segments_retained": retained,
                               "total_segments_evicted": evicted,
                               "segments_unclassified": max(0, total - retained - evicted),
                               "rejections": root.retention_rejections,
                               "error": root.retention_error,
                               "last_operation": root.retention.last_operation}
        return result

    def fence_user_acquisition(self):
        """Detach User Capture on the native owner strand without draining."""
        if self.user_acquisition_fence is not None:
            return dict(self.user_acquisition_fence)
        if self.mandatory_only:
            self.user_acquisition_fence = {"not_admitted": True}
            return dict(self.user_acquisition_fence)
        if self.authored_task is not None:
            result = self.bank.capture_status_details(self.authored_task, stop=True)
        elif self.authored_group:
            result = self.bank.capture_group_status(self.group, stop=True)
        else:
            self._command("14")
            result = {"stopped": True}
        self.user_acquisition_fence = dict(result)
        return dict(self.user_acquisition_fence)

    def fence_raw_acquisition(self):
        """Detach Raw CAN at its own native monotonic boundary."""
        if self.raw_acquisition_fence is not None:
            return dict(self.raw_acquisition_fence)
        if self.can is not None:
            self.raw_acquisition_fence = self.can.fence()
        else:
            self.raw_acquisition_fence = {"not_admitted": True}
        return dict(self.raw_acquisition_fence)

    def fence_acquisition(self):
        """Fence all admitted source streams without waiting for writer drain."""
        if self.acquisition_fenced:
            return dict(self.acquisition_fence or {})
        fence = {"user_capture": self.fence_user_acquisition(),
                 "raw_can": self.fence_raw_acquisition()}
        self.acquisition_fenced = True
        self.acquisition_fence = fence
        return dict(fence)

    def publish_ready(self):
        if self.core is not None:
            self._register_retention_entries("system-core", self.core)
        if self.can:
            self.can.publish_ready(dict(self.context, revision_references=self.references))
            if self.can.segments is not None:
                self._register_retention_entries("raw-can", self.can.segments)
        plan = (self.path / "capture-plan.json").read_bytes() if self.diagnostics else None
        for diagnostic in self.diagnostics.values():
            diagnostic.publish_ready(plan)
            if diagnostic.segments is not None:
                self._register_retention_entries(diagnostic.segments.stream_id, diagnostic.segments)
        if not self.segment_rows:
            return 0
        # The owner thread alone publishes; the producer and writer never
        # wait on file hashing or manifest synchronization.
        number = self.segments.next_sequence
        ready = self.pending.with_name(f"{self.pending.name}.{number}")
        if ready.is_file():
            plan = (self.path / "capture-plan.json").read_bytes()
            while self.segments.publish(
                    number, ready, segment_plan=plan,
                    dependencies=tuple(f"dataset-{digest}.json" for digest in self.references)):
                self._register_retention_entries(self.segments.stream_id, self.segments)
                number += 1
                ready = self.pending.with_name(f"{self.pending.name}.{number}")
        return number

    def _logging_transition(self, now, old, new):
        if not self.session_global:
            return
        # This host recorder emits exactly two transitions. These use their
        # own critical capacity, independently of CAL-D and the user FIFO.
        event = CoreEvent(1, 18, 1, self.context["generation"], 0, now, 1 if old == 0 else 2,
                          UUID(hex=self.context["boot"]), self.context["domain"],
                          self.context["node"], self.context["core"], 1, now, self.session_id,
                          bytes(32), old, new, uuid5(UUID(hex=self.context["boot"]), "virtual-ecu-logger"))
        row = {"time_ns": now, "record_v1": event.encode().hex()}
        if self.online_events:
            self._publish_events("logging-events", [row])
            self._persist_context()
        else:
            self.lifecycle_events.append(row)

    def _publish_events(self, name, events):
        if self.retention_owner.retention_stopped:
            self.event_errors[name] = "retention stopped after a committed-stream failure"
            return
        if name in self.event_errors:
            return
        self.event_produced[name] = self.event_produced.get(name, 0) + len(events)
        try:
            if name not in self.event_streams:
                root = self.path / name
                root.mkdir()
                self.event_streams[name] = NativeSegments(root, stream_id=name)
            stream = self.event_streams[name]
            self._register_retention_stream(stream.stream_id, stream)
            number = stream.next_sequence
            ready = stream.root / f"writer-{number:06d}.open.mf4"
            self._write_events(name, events, ready=ready)
            plan = json.dumps({"source": self.context, "events": events,
                               "revision_references": self.references},
                              sort_keys=True).encode()
            times = [event["time_ns"] for event in events]
            metadata = {"record_count": len(events), "capture_min_ns": min(times),
                        "capture_max_ns": max(times), "source_min_ns": min(times),
                        "source_max_ns": max(times)}
            stream.publish(number, ready, segment_plan=plan, metadata=metadata,
                           dependencies=tuple(f"dataset-{digest}.json" for digest in self.references))
            self._register_retention_entries(stream.stream_id, stream)
            self.event_persisted[name] = self.event_persisted.get(name, 0) + len(events)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self.event_errors[name] = str(error)

    def _write_events(self, name, events, *, ready=None):
        layout = self.path / f"{name}.tsv"
        pending = self.path / f"{name}.open.mf4"
        if not layout.exists():
            persist(layout, f"f\t8\ttime\nu\t8\tCaptureNs\nb\t{RECORD.size}\tSystem.Event.RecordV1\n".encode())
        payload = bytearray()
        for event in events:
            ns = event["time_ns"]
            payload.extend(pack("<dQ", ns / 1e9, ns))
            payload.extend(bytes.fromhex(event["record_v1"]))
        subprocess.run([self.binary, ready or pending, layout], input=payload, check=True, timeout=10)
        if ready is not None:
            return None
        final = self.path / f"{name}.mf4"
        pending.rename(final)
        return hashlib.sha256(final.read_bytes()).hexdigest()

    def _finalize_events(self):
        self.event_file_sha256 = self._write_events("calibration-events", self.events)
        if self.system_events:
            self.system_event_file_sha256 = self._write_events("system-events", self.system_events)
        self._persist_context()

    def _publish_mandatory_manifest(self, plan_hash):
        artifacts = []
        candidates = ["capture-plan.json", "system-core.mf4", "calibration-events.mf4", "logging-events.mf4",
                      "system-events.mf4", "system-events/manifest.json",
                      "system-core-index.json", "raw-can.mf4", "raw-can/manifest.json"]
        candidates.extend(f"dataset-{digest}.json" for digest in self.references)
        if self.core is not None:
            candidates.extend(item["name"] for item in self.core.segments)
        if self.can is not None and self.can.segments is not None:
            for item in self.can.segments.committed.values():
                candidates.extend(("raw-can/" + item.name,
                                   "raw-can/" + item.with_suffix(".plan.json").name))
        for stream in self.event_streams.values():
            candidates.append(str(stream.root.relative_to(self.path) / "manifest.json"))
            for item in stream.committed.values():
                candidates.extend((str(item.relative_to(self.path)),
                                   str(item.with_suffix(".plan.json").relative_to(self.path))))
        child_groups = []
        child_candidates = []
        child_artifacts = []
        for group, child in sorted(self.child_sessions.items()):
            prefix = child.path.relative_to(self.path).as_posix()
            plan_path = child.path / "capture-plan.json"
            child_groups.append({"group": group, "session_id": str(child.session_id),
                                 "path": prefix, "status": child.status.get("status", "INCOMPLETE"),
                                 "plan_sha256": (hashlib.sha256(plan_path.read_bytes()).hexdigest()
                                                 if plan_path.is_file() else None)})
            for name in ("manifest.json", "capture-plan.json", "recording-status.json", "capture_status.json"):
                candidate = child.path / name
                if candidate.is_file() and not candidate.is_symlink():
                    child_candidates.append(str(Path(prefix) / name))
            child_candidates.extend(str(Path(prefix) / f"dataset-{digest}.json")
                                    for digest in child.references)
            if child.segments is not None:
                for final in child.segments.committed.values():
                    child_candidates.append(str(Path(prefix) / final.name))
                    plan = final.with_suffix(".plan.json")
                    if plan.is_file():
                        child_candidates.append(str(Path(prefix) / plan.name))
        for name in dict.fromkeys(child_candidates):
            artifact = self.path / name
            if artifact.is_file() and not artifact.is_symlink():
                with artifact.open("rb") as stream:
                    child_artifacts.append({"name": name,
                                            "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
                                            "status": "COMPLETE"})
        for name in dict.fromkeys(candidates):
            artifact = self.path / name
            if not artifact.is_file() or artifact.is_symlink():
                continue
            with artifact.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            artifacts.append({"name": name, "sha256": digest, "status": "COMPLETE"})
        manifest_path = self.path / "manifest.json"
        manifest = json.loads(manifest_path.read_bytes()) if manifest_path.is_file() else {
            "schema_version": 1, "segments": []}
        manifest.update(plan_sha256=plan_hash, session_id=str(self.session_id),
                        recording_session_id=str(self.session_id),
                        run_counter=self.run_counter,
                        mode="MANDATORY_ONLY" if self.mandatory_only else "NATIVE",
                        mandatory_artifacts=artifacts, child_groups=child_groups,
                        child_artifacts=child_artifacts,
                        status=("INCOMPLETE" if any(item["status"] != "COMPLETE" for item in child_groups)
                                else self.status.get("status", "INCOMPLETE")))
        publish_manifest(self.path, manifest)

    def sample_periodic(self, now):
        # Autonomous authored owners own Profile B deadlines and CaptureNs.
        # Python continues to drain session/consumer work, but never issues a
        # per-sample command into that native owner.
        if getattr(self.bank, "autonomous_mode", False) or not self.period_ns or now < self.next_sample_ns:
            return
        skipped = (now - self.next_sample_ns) // self.period_ns
        self.missed_samples += skipped
        self.last_schedule_ns = self.next_sample_ns + skipped * self.period_ns
        self.last_capture_ns = now
        self.max_dispatch_late_ns = max(self.max_dispatch_late_ns, now - self.last_schedule_ns)
        self.next_sample_ns = self.last_schedule_ns + self.period_ns
        outcome = self._command(f"21 {now}")
        if outcome == ["sampled", "0"]:
            self.unavailable_samples += 1
        elif outcome == ["sampled", "2"]:
            self.rejected_samples += 1
        elif outcome != ["sampled", "1"]:
            raise RuntimeError("native periodic sampling failed")

    def sample_core(self, now):
        if self.retention_owner.retention_stopped:
            return
        owner_snapshot = None
        linux_observations = None
        timestamp_offset = 0
        autonomous = getattr(self.bank, "autonomous_mode", False)
        if autonomous:
            actual_ns = monotonic_ns()
            if self.core_next_acquisition_monotonic_ns and actual_ns < self.core_next_acquisition_monotonic_ns:
                return
            if self.core_next_acquisition_monotonic_ns:
                previous_deadline = self.core_next_acquisition_monotonic_ns
                missed = (actual_ns - self.core_next_acquisition_monotonic_ns) // 1_000_000_000
                self.core_missed_intervals += missed
                self.core_next_acquisition_monotonic_ns += (missed + 1) * 1_000_000_000
                if missed:
                    first_missed = self.start_ns + previous_deadline - self.core_clock_origin_monotonic_ns
                    last_missed = first_missed + (missed - 1) * 1_000_000_000
                    self.record_system_event(
                        19, time_ns=last_missed, first_ns=first_missed,
                        subject=self.session_id,
                        producer=uuid5(UUID(hex=self.context["boot"]), "logger:system-core-acquisition"),
                        count=missed, arg0=missed)
            else:
                self.core_next_acquisition_monotonic_ns = actual_ns + 1_000_000_000
            now = self.start_ns + actual_ns - self.core_clock_origin_monotonic_ns
            # Map the owner snapshot into the acquisition clock from one paired
            # native/logical and Host monotonic observation.
            owner_snapshot = None
            timestamp_offset = None
        elif self.core and now < self.core.next_ns:
            return
        if self.core and self.linux_metrics is not None:
            linux_observations = self.linux_metrics.observe()
        if self.core and hasattr(self.bank, "core_snapshot"):
            owner_snapshot = self.bank.core_snapshot()
            if timestamp_offset is None:
                timestamp_offset = now - owner_snapshot["source_time_ns"]
            self.observe_core_snapshot(owner_snapshot,
                                       owner_snapshot["source_time_ns"] + timestamp_offset)
        if not (self.user_acquisition_fence is not None and self.raw_acquisition_fence is not None) and \
                self.core and now >= self.core.next_ns:
            stats = self.core_provider_stats(now)
            if callable(self.provider_observations):
                extra = (self.provider_observations(owner_snapshot["source_time_ns"])
                         if owner_snapshot is not None else self.provider_observations())
            else:
                extra = self.provider_observations
            self.core.sample(now, self.bank, stats, extra=extra,
                             expected_owner=(self.owner_identity if
                                             self.authored_task is not None or self.authored_group or
                                             self.mandatory_only else None),
                             linux_metrics=self.linux_metrics, linux_observations=linux_observations,
                             owner_snapshot=owner_snapshot,
                             timestamp_offset=timestamp_offset,
                             count_missed=not getattr(self.bank, "autonomous_mode", False))
            self._register_retention_entries("system-core", self.core)
            if self.online_events:
                for stream_id in ("system-events", "logging-events", "calibration-events"):
                    if stream_id not in self.retention_owner.retention_streams:
                        continue
                    produced = self.event_produced.get(stream_id, 0)
                    persisted = self.event_persisted.get(stream_id, 0)
                    self._advance_retention_stream(
                        stream_id, now, idle=True,
                        fence={"stream_id": stream_id, "through_ns": now,
                               "producer_sequence": produced, "persisted_sequence": persisted,
                               "pending_records": produced - persisted})

    def core_provider_stats(self, sample_ns=None):
        """Return cached session facts plus one bounded transport status read."""
        retention_owner = self.retention_owner
        values = self.stats()
        committed = self.segments.committed_bytes
        if self.core is not None:
            committed += self.core.committed_bytes
        if self.can is not None:
            committed += self.can.committed_bytes
        result = {"lost": values["lost"], "committed_bytes": committed,
                  "session_id_bytes": self.session_id.bytes,
                  "state_code": 2 if self.status.get("status") == "OPEN" else None,
                  "triggered": bool(self.trigger_requests or any(
                      child.trigger_requests for child in self.child_sessions.values()) or
                      retention_owner.retention is not None and any(
                          event.get("triggers_ns") and not event.get("released", False)
                          for event in retention_owner.retention.status.get("events", {}).values()))}
        if retention_owner.retention is not None:
            result["armed"] = self.status.get("status") == "OPEN" and retention_owner.retention_error is None
            manifest = retention_owner._retention_manifest()
            starts = [item["start_ns"] for item in manifest.get("retention_segments", [])
                      if type(item.get("start_ns")) is int]
            if starts:
                result["oldest_retained_ns"] = min(starts)
        if self.logging_generation is not None:
            result["config_generation"] = self.logging_generation
        try:
            volume = os.statvfs(self.path)
        except OSError:
            return result
        result["free_space_bytes"] = volume.f_bavail * volume.f_frsize
        result["storage_state_code"] = 3 if result["free_space_bytes"] == 0 else 1
        current_state = result["storage_state_code"]
        if sample_ns is not None and self.last_storage_state is not None and current_state != self.last_storage_state:
            self.record_system_event(
                8, time_ns=sample_ns, subject=CORE_CHANNEL_IDS["System.Storage.State"],
                producer=uuid5(UUID(hex=self.context["boot"]), "storage:logging-volume"),
                arg0=self.last_storage_state, arg1=current_state)
        self.last_storage_state = current_state
        return result

    def close(self, *, now_ns, invalidated=False):
        try:
            if self.core:
                if not self.core.samples:
                    sample_time = (self.start_ns if getattr(self.bank, "autonomous_mode", False)
                                   else max(self.start_ns, getattr(self.bank, "sample_time", self.start_ns)))
                    self.sample_core(sample_time)
            if not self.acquisition_fenced:
                self.fence_acquisition()
            self.status["acquisition_fence"] = self.acquisition_fence
            self._logging_transition(now_ns, 2, 3)
            self.status.update(self.stats(close=True))
            if self.status.get("lost", 0):
                lost = self.status["lost"]
                self.record_system_event(
                    7, time_ns=None, subject=self.session_id,
                    producer=uuid5(UUID(hex=self.context["boot"]), "capture:user"),
                    count=min(lost, 0xFFFFFFFF), arg0=self.status.get("block_high_water", 0),
                    arg1=lost)
            if self.period_ns and not self.authored_group:
                self.status.update(missed_acquisition_intervals=self.missed_samples,
                                   unavailable_acquisition_intervals=self.unavailable_samples,
                                   transport_rejected_acquisition_intervals=self.rejected_samples,
                                   last_scheduled_ns=self.last_schedule_ns,
                                   last_capture_attempt_ns=self.last_capture_ns,
                                   max_dispatch_late_ns=self.max_dispatch_late_ns)
            for kind, diagnostic in self.diagnostics.items():
                try:
                    self.diagnostic_results[f"D{kind}"] = diagnostic.close((self.path / "capture-plan.json").read_bytes())
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    self.diagnostic_results[f"D{kind}"] = {"error": str(error)}
                if diagnostic.segments is not None:
                    self._register_retention_entries(diagnostic.segments.stream_id, diagnostic.segments)
            if self.diagnostics:
                self.status["lookup_diagnostics"] = self.diagnostic_results
            if self.can is not None:
                try:
                    self.can_result = self.can.close(self.context)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    self.can_result = {"error": str(error)}
                if self.can.segments is not None:
                    self._register_retention_entries("raw-can", self.can.segments)
                self.status["raw_can"] = self.can_result
                raw_lost = int(self.can_result.get("lost", 0)) + int(self.can_result.get("terminal_loss", 0))
                if raw_lost:
                    self.record_system_event(
                        7, time_ns=None, subject=self.session_id,
                        producer=uuid5(UUID(hex=self.context["boot"]), "capture:raw-can"),
                        count=min(raw_lost, 0xFFFFFFFF), arg1=raw_lost)
            rc = 0
            if self.writer is not None:
                try:
                    rc = self.writer.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.writer.kill()
                    rc = self.writer.wait()
                    self.status["native_writer_exit"] = rc
                    raise
            self.status["native_writer_exit"] = rc
            if self.core:
                try:
                    self.core_result = self.core.finalize()
                    self._register_retention_entries("system-core", self.core)
                    self.status["system_core_samples"] = self.core.samples
                    self.status["system_core_lost"] = self.core.lost
                    if self.core.lost:
                        self.record_system_event(
                            7, time_ns=None, subject=self.session_id,
                            producer=uuid5(UUID(hex=self.context["boot"]), "capture:system-core"),
                            count=min(self.core.lost, 0xFFFFFFFF), arg1=self.core.lost)
                except (OSError, subprocess.SubprocessError) as error:
                    self.status["system_core_writer_error"] = str(error)
            try:
                if self.session_global and not self.online_events:
                    self._finalize_events()
            except (OSError, subprocess.SubprocessError) as error:
                self.status["mandatory_writer_error"] = str(error)
            try:
                if self.session_global and not self.online_events:
                    self.lifecycle_sha256 = self._write_events("logging-events", self.lifecycle_events)
                self._persist_context()
            except (OSError, subprocess.SubprocessError) as error:
                self.status["lifecycle_writer_error"] = str(error)
            self.status["mandatory_streams"] = {
                "system_core": ("CONNECTED" if self.core else "OWNED_BY_PARENT" if not self.session_global else "UNAVAILABLE"),
                "calibration_events": ("CONNECTED" if self.online_events or self.event_file_sha256 else
                                       "OWNED_BY_PARENT" if not self.session_global else "UNAVAILABLE"),
                "lifecycle_events": ("CONNECTED" if self.online_events or self.lifecycle_sha256 else
                                     "OWNED_BY_PARENT" if not self.session_global else "UNAVAILABLE"),
                "system_events": ("CONNECTED" if self.system_event_file_sha256 or
                                  "system-events" in self.event_streams else "NO_EVENTS"),
                "raw_can": ("CONNECTED" if self.can is not None else
                            "OWNED_BY_PARENT" if not self.session_global else "NOT_ADMITTED"),
            }
            self.status["calibration_event_count"] = self.calibration_event_count
            self.status["lifecycle_event_count"] = len(self.lifecycle_events)
            self.status["system_event_count"] = self.system_event_count
            if self.event_errors:
                self.status["mandatory_stream_errors"] = self.event_errors
            if self.event_exhausted:
                self.status["mandatory_event_reservation_exhausted"] = True
            if self.system_event_exhausted:
                self.status["mandatory_system_event_reservation_exhausted"] = True
            can_failed = raw_can_failed(self.can_result)
            retention_owner = self.retention_owner
            retention_incomplete = bool(retention_owner.retention_error or
                                        retention_owner.retention is not None and any(
                                            event.get("status") in ("COLLECTING", "MISSING_PREHISTORY")
                                            for event in retention_owner.retention.status.get("events", {}).values()))
            direct_missing_core = self.session_global and self.authored_task is not None and not self.core
            core_missed = (self.core_missed_intervals if getattr(self.bank, "autonomous_mode", False)
                           else self.core.missed_intervals) if self.core else 0
            self.status["system_core_missed_intervals"] = core_missed
            self.status["system_core_coverage"] = "INCOMPLETE" if core_missed else "COMPLETE"
            if (self.event_errors or can_failed or (self.core and self.core.lost) or rc or self.status["lost"] or
                    self.status.get("transport_failed") or invalidated or self.event_exhausted or
                    self.system_event_exhausted or
                    retention_incomplete or
                    any(key in self.status for key in ("mandatory_writer_error", "system_core_writer_error",
                                                       "lifecycle_writer_error"))):
                self.status["status"] = "INCOMPLETE"
            elif self.mandatory_only:
                self.status["status"] = "INCOMPLETE" if self.status.get("system_core_coverage") == "INCOMPLETE" else "COMPLETE"
            if not self.mandatory_only:
                plan_hash = hashlib.sha256((self.path / "capture-plan.json").read_bytes()).hexdigest()
                if self.segment_rows:
                    self.publish_ready()
                    expected = ((self.status["values"] + self.segment_rows - 1) //
                                self.segment_rows)
                    total_committed = self.segments.next_sequence
                    self.status['expected_segments'] = expected
                    manifest_path = self.path / "manifest.json"
                    manifest = (json.loads(manifest_path.read_bytes()) if manifest_path.exists()
                                else {"schema_version": 1, "segments": []})
                    manifest["plan_sha256"] = plan_hash
                    publish_manifest(self.path, manifest)
                else:
                    # Every completed group gets an immutable plan beside its
                    # committed segment. Child calibration history resolves
                    # the parent by session identity through this artifact.
                    self.segments.publish(
                        self.segments.next_sequence, self.pending, plan_sha256=plan_hash,
                        segment_plan=(self.path / "capture-plan.json").read_bytes(),
                        dependencies=tuple(f"dataset-{digest}.json" for digest in self.references))
                    self._register_retention_entries(self.segments.stream_id, self.segments)
                integrity = scan_probe_session(self.segments.root)
                total_committed = self.segments.next_sequence
                self.status.update(committed_segments=total_committed,
                                   retained_segments=len(self.segments.committed),
                                   evicted_segments=self.segments.evicted_segments,
                                   missing_segments=len(integrity['missing']) +
                                   max(0, self.status.get('expected_segments', total_committed) - total_committed),
                                   corrupt_segments=len(integrity['checksum_mismatch']),
                                   orphan_segments=len(integrity['orphan']))
                if (total_committed != self.status.get('expected_segments', total_committed) or
                        any(integrity[key] for key in ('missing', 'checksum_mismatch', 'orphan', 'open'))):
                    self.status['status'] = 'INCOMPLETE'
                    self.status['segment_integrity'] = integrity
                # The user data segment is independently committed even when
                # an authored direct profile lacks a mandatory companion
                # stream. Session status remains incomplete for that gap.
                if self.status.get("status") != "INCOMPLETE":
                    self.status["status"] = "INCOMPLETE" if direct_missing_core or core_missed else "COMPLETE"
            if self.session_global:
                plan_hash = hashlib.sha256((self.path / "capture-plan.json").read_bytes()).hexdigest()
                self._publish_mandatory_manifest(plan_hash)
            self.status.setdefault("committed_segments", self.segments.next_sequence)
            self.status.setdefault("retained_segments", len(self.segments.committed))
            self.status.setdefault("evicted_segments", self.segments.evicted_segments)
            return self.status
        finally:
            for diagnostic in self.diagnostics.values():
                diagnostic.abort()
            if self.core:
                self.core.abort()
            if self.writer is not None and self.writer.poll() is None:
                self.writer.kill()
                self.writer.wait()
            if self.status["status"] == "OPEN":
                self.status["status"] = "INCOMPLETE"
            status_bytes = json.dumps(self.status, sort_keys=True).encode()
            persist(self.path / "recording-status.json", status_bytes)
            persist(self.path / "capture_status.json", status_bytes)
