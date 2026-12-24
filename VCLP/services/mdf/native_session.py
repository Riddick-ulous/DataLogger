"""Control plane for one admitted Linux Virtual ECU native recording."""
import hashlib
import json
import os
from struct import pack
import subprocess
from time import monotonic, monotonic_ns, sleep
from uuid import UUID, uuid4, uuid5

from core.diagnostics.events import CoreEvent, RECORD
from services.calibration.journal import CalibrationEvents
from services.mdf.native.profile_b import compile_group
from services.mdf.native_can_session import NativeCanSession
from services.mdf.native_core import NativeCore
from services.mdf.native_diagnostics import NativeDiagnostic
from services.mdf.native_segments import NativeSegments, manifest_prefix_hash, persist
from services.mdf.session_probe import publish_manifest


def raw_can_failed(result):
    return bool(result and any(result.get(key) for key in
                               ("lost", "terminal_loss", "error", "writer_exit")))


class NativeSession:
    def __init__(self, path, binary, bank, handles, active, boot, interval, now, segment_rows=0, event_capacity=256, can_writer=None, fifo_bytes=4096, profile="B", periodic=False, phase_ns=0, group=0, diagnostics=(), block_count=0, diagnostic_segment_rows=0, can_segment_rows=0, online_events=False, authored_task=None, parent_session_id=None, parent_event_start_index=0, provider_observations=None, linux_metrics=None):
        self.bank = bank
        self.provider_observations = provider_observations
        self.linux_metrics = linux_metrics
        self.group = group
        self.authored_task = authored_task
        self.parent_session_id = str(parent_session_id) if parent_session_id else None
        self.parent_event_start_index = parent_event_start_index
        self.parent_event_end_index = None
        self.session_global = group == 0
        self.authored_group = False
        self.authored_bindings = None
        self.authored_contexts = ()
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
        elif periodic and profile == "B" and hasattr(bank, "capture_group_for"):
            self.authored_bindings, self.authored_contexts = bank.capture_group_for(handles)
            if bank.revision() != active.identity:
                raise ValueError("authored native Dataset changed during recording admission")
            owner = bank.core_counters()
            if owner["boot"] != boot:
                raise ValueError("authored Profile B owner boot changed during admission")
            owner_generation = owner["generation"]
            self.authored_group = True
        else:
            owner_generation = 3
        self.fifo_bytes = fifo_bytes
        self.binary = binary
        self.event_file_sha256 = None
        self.lifecycle_sha256 = None
        self.session_id = uuid4()
        self.lifecycle_events = []
        self.online_events = online_events
        self.event_streams = {}
        self.event_errors = {}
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
        self.references = {}
        self.events = []
        self.calibration_event_count = 0
        self.event_capacity = event_capacity
        self.event_exhausted = False
        self.encoder = CalibrationEvents(UUID(hex=boot), UUID(int=4), UUID(int=5),
                                         generation=owner_generation,
                                         domain=1 if authored_task is not None or self.authored_group else 10,
                                         node=1, core=0)
        plan = compile_group(bank.catalog, handles, profile=profile)
        if not block_count and plan.record_bytes > min(fifo_bytes, 4096):
            raise ValueError("native recording row exceeds atomic FIFO write capacity")
        objects = [bank.catalog.resolve(handle)["object_id"] for handle in handles]
        slots = " ".join(str(bank.record_outputs[identity]) for identity in objects)
        task_core = (bank.capture_core_for(authored_task) if authored_task is not None else
                     bank.capture_core_for(self.authored_contexts[0]['task']) if self.authored_group else 0)
        self.owner_identity = (boot, owner_generation)
        self.context = {"boot": boot, "generation": owner_generation,
                        "recording_session_id": str(self.session_id),
                        "parent_recording_session_id": self.parent_session_id,
                        "node": 1, "domain": 1 if authored_task is not None or self.authored_group else 10,
                        "core": task_core, "task": authored_task or 9, "epoch": 0, "id": 1,
                        "catalog": plan.catalog_sha256, "interval_ns": interval,
                        "objects": objects, "profile": profile,
                        "capture_phase_ns": self.next_sample_ns if periodic else None}
        if self.authored_group:
            objects_by_context = {entry["id"]: [] for entry in self.authored_contexts}
            for handle, (_, _, _, context_id) in zip(handles, self.authored_bindings, strict=True):
                objects_by_context[context_id].append(bank.catalog.resolve(handle)["object_id"])
            self.contexts = [dict(context, recording_session_id=str(self.session_id),
                                  parent_recording_session_id=self.parent_session_id,
                                  catalog=plan.catalog_sha256, interval_ns=interval,
                                  profile=profile, capture_phase_ns=self.next_sample_ns,
                                  objects=objects_by_context[context["id"]])
                             for context in self.authored_contexts]
            self.source_context = self.contexts[0]
        else:
            self.contexts = [self.context, dict(self.context, id=2, core=1, task=10)]
            self.source_context = (self.contexts[1] if profile == "A" and
                                   bank.catalog.resolve(handles[0])["owner"] == "Task10" else self.context)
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
                                             self.authored_contexts)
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
        except BaseException:
            for endpoint in self.diagnostics.values():
                endpoint.close()
            self._command("14")
            self.writer.kill()
            self.writer.wait()
            raise
        self.status = {"status": "OPEN"}
        self._logging_transition(now, 0, 2)
        persist(path / "recording-status.json", json.dumps(self.status).encode())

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
        persist(self.path / f"dataset-{digest}.json", dataset.serialized)
        if self.authored_task is not None:
            self.bank.capture_revision(self.authored_task, digest)
        elif self.authored_group:
            self.bank.capture_group_revision(self.group, digest)
        else:
            self._command(f"15 {digest}", "record 1")
        self.references[digest] = len(self.references) + 1
        self._persist_context()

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
            "calibration_mdf_sha256": self.event_file_sha256,
            "lifecycle_mdf_sha256": self.lifecycle_sha256,
            "recording_session_id": str(self.session_id),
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
        if self.authored_group and "scheduled" in native:
            result.update(scheduled_acquisition_intervals=native["scheduled"],
                          missed_acquisition_intervals=native["missed"],
                          unavailable_acquisition_intervals=native["unavailable"],
                          fresh_values=native.get("fresh_values", 0),
                          distinct_source_commits=native.get("distinct_source_commits", 0),
                          last_capture_attempt_ns=native["last_capture_ns"],
                          last_capture_monotonic_ns=native["last_capture_monotonic_ns"],
                          max_dispatch_late_ns=native["max_lateness_ns"])
        return result

    def fence_user_acquisition(self):
        """Detach User Capture on the native owner strand without draining."""
        if self.user_acquisition_fence is not None:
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
        if self.can:
            self.can.publish_ready(self.context)
        plan = (self.path / "capture-plan.json").read_bytes() if self.diagnostics else None
        for diagnostic in self.diagnostics.values():
            diagnostic.publish_ready(plan)
        if not self.segment_rows:
            return 0
        # The owner thread alone publishes; the producer and writer never
        # wait on file hashing or manifest synchronization.
        number = len(self.segments.committed)
        ready = self.pending.with_name(f"{self.pending.name}.{number}")
        if ready.is_file() and not self.event_exhausted and not self.event_errors and not self.stats()["lost"]:
            plan = (self.path / "capture-plan.json").read_bytes()
            while self.segments.publish(number, ready, segment_plan=plan):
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
        if name in self.event_errors:
            return
        try:
            if name not in self.event_streams:
                root = self.path / name
                root.mkdir()
                self.event_streams[name] = NativeSegments(root)
            stream = self.event_streams[name]
            number = len(stream.committed)
            ready = stream.root / f"writer-{number:06d}.open.mf4"
            self._write_events(name, events, ready=ready)
            plan = json.dumps({"source": self.context, "events": events,
                               "revision_references": self.references},
                              sort_keys=True).encode()
            stream.publish(number, ready, segment_plan=plan)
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
        self._persist_context()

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
        owner_snapshot = None
        timestamp_offset = 0
        if getattr(self.bank, "autonomous_mode", False):
            actual_ns = monotonic_ns()
            if self.core_next_acquisition_monotonic_ns and actual_ns < self.core_next_acquisition_monotonic_ns:
                return
            if self.core_next_acquisition_monotonic_ns:
                missed = (actual_ns - self.core_next_acquisition_monotonic_ns) // 1_000_000_000
                self.core_missed_intervals += missed
                self.core_next_acquisition_monotonic_ns += (missed + 1) * 1_000_000_000
            else:
                self.core_next_acquisition_monotonic_ns = actual_ns + 1_000_000_000
            now = self.start_ns + actual_ns - self.core_clock_origin_monotonic_ns
            # NativeCore obtains the owner snapshot after reading Linux
            # metrics, then maps both into this recording clock at one anchor.
            owner_snapshot = None
            timestamp_offset = None
        if not (self.user_acquisition_fence is not None and self.raw_acquisition_fence is not None) and \
                self.core and now >= self.core.next_ns:
            stats = self.core_provider_stats()
            extra = (self.provider_observations if self.provider_observations is not None and
                     getattr(self.bank, "autonomous_mode", False) else
                     self.provider_observations() if self.provider_observations is not None else None)
            self.core.sample(now, self.bank, stats, extra=extra,
                             expected_owner=(self.owner_identity if
                                             self.authored_task is not None or self.authored_group else None),
                             linux_metrics=self.linux_metrics, owner_snapshot=owner_snapshot,
                             timestamp_offset=timestamp_offset)

    def core_provider_stats(self):
        """Return cached session facts plus one bounded transport status read."""
        values = self.stats()
        committed = self.segments.committed_bytes
        if self.core is not None:
            committed += self.core.committed_bytes
        if self.can is not None:
            committed += self.can.committed_bytes
        result = {"lost": values["lost"], "committed_bytes": committed,
                  "session_id_bytes": self.session_id.bytes,
                  "state_code": 2 if self.status.get("status") == "OPEN" else None}
        try:
            volume = os.statvfs(self.path)
        except OSError:
            return result
        result["free_space_bytes"] = volume.f_bavail * volume.f_frsize
        result["storage_state_code"] = 3 if result["free_space_bytes"] == 0 else 1
        return result

    def close(self, *, now_ns, invalidated=False):
        try:
            if self.core:
                if not self.core.samples:
                    self.sample_core(self.start_ns)
            if not self.acquisition_fenced:
                self.fence_acquisition()
            self.status["acquisition_fence"] = self.acquisition_fence
            self._logging_transition(now_ns, 2, 3)
            self.status.update(self.stats(close=True))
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
            if self.diagnostics:
                self.status["lookup_diagnostics"] = self.diagnostic_results
            if self.can is not None:
                try:
                    self.can_result = self.can.close(self.context)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    self.can_result = {"error": str(error)}
                self.status["raw_can"] = self.can_result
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
                    self.status["system_core_samples"] = self.core.samples
                    self.status["system_core_lost"] = self.core.lost
                    self.status["system_core_missed_intervals"] = self.core.missed_intervals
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
                "raw_can": ("CONNECTED" if self.can is not None else
                            "OWNED_BY_PARENT" if not self.session_global else "NOT_ADMITTED"),
            }
            self.status["calibration_event_count"] = self.calibration_event_count
            self.status["lifecycle_event_count"] = len(self.lifecycle_events)
            if self.event_errors:
                self.status["mandatory_stream_errors"] = self.event_errors
            if self.event_exhausted:
                self.status["mandatory_event_reservation_exhausted"] = True
            can_failed = raw_can_failed(self.can_result)
            direct_missing_core = self.session_global and self.authored_task is not None and not self.core
            if (self.event_errors or can_failed or (self.core and self.core.lost) or rc or self.status["lost"] or
                    self.status.get("transport_failed") or invalidated or self.event_exhausted or
                    any(key in self.status for key in ("mandatory_writer_error", "system_core_writer_error",
                                                       "lifecycle_writer_error"))):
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
                    # Every completed group gets an immutable plan beside its
                    # committed segment. Child calibration history resolves
                    # the parent by session identity through this artifact.
                    self.segments.publish(0, self.pending, plan_sha256=plan_hash,
                                          segment_plan=(self.path / "capture-plan.json").read_bytes())
                # The user data segment is independently committed even when
                # an authored direct profile lacks a mandatory companion
                # stream. Session status remains incomplete for that gap.
                self.status["status"] = "INCOMPLETE" if direct_missing_core else "COMPLETE"
            self.status["committed_segments"] = len(self.segments.committed)
            return self.status
        finally:
            for diagnostic in self.diagnostics.values():
                diagnostic.abort()
            if self.core:
                self.core.abort()
            if self.writer.poll() is None:
                self.writer.kill()
                self.writer.wait()
            if self.status["status"] == "OPEN":
                self.status["status"] = "INCOMPLETE"
            persist(self.path / "recording-status.json", json.dumps(self.status).encode())
