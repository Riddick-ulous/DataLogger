"""Local JSON-lines engineering CLI for the admitted Virtual ECU host runtime."""
import argparse
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import json
import os
import re
from select import select
from time import monotonic_ns
from struct import unpack
from pathlib import Path
import subprocess
import sys
from uuid import NAMESPACE_URL, UUID, uuid5

from core.can.frame import CanFrame
from core.datasets.revision import Dataset
from core.diagnostics.events import CoreEvent, RECORD
from core.diagnostics.profiles import logging_plan
from core.stimulation.selection import Selection
from engineering.common.session import EngineeringSession
from services.calibration.journal import CalibrationEvents, FileJournal
from services.calibration.local import LocalCalibration
from services.logging.capture import LoggingCapture
from services.logging.plan import (
    AUTHORED_USER_DEPTH, MIN_WINDOW_ROWS, SECOND_NS, LoggingTable, authored_window_rows,
)
from services.logging.rules import compile_rules
from services.capture.raw import RawFrame
from services.mdf.committed import InputOrigin, Observation
from services.mdf.native_core import LinuxNodeMetrics, sample_runtime_core
from services.mdf.native.profile_b import compile_group
from services.mdf.native_session import CORE_CHANNEL_IDS, NativeSession
from services.mdf.native_segments import persist
from services.mdf.segment_writer import SegmentWriter, Window
from services.measurement.acquisition import AcquisitionManager
from services.storage.retention import RetentionProfile, RetentionRequest
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.native_bank import NativeBank


class HostClient:
    def __init__(self, bank, dataset, boot, journal, principal, *, editable, native_writer=None, native_can_writer=None, tick_step_ns=1, authorize=None, extra_sources=(), stimulation=False,
                 primary_slot=1, generation=3):
        self.primary_slot = primary_slot
        self.bank, self.boot = bank, boot
        self.seq = 0
        self.stimulation = Selection() if stimulation else None
        self.stimulated_input = str(UUID(int=1))
        self.selected_stimulation = None
        self.sil_transport = None
        self.sil_tx_counts = [0] * 4
        self.linux_core_metrics = LinuxNodeMetrics()
        self.sil_event_sequence = 0
        self.tick = 0
        self.tick_step_ns = tick_step_ns
        self.journal = journal
        self.writer = self.recorder = self.encoder = None
        self.closed_recording = self.native_recording = None
        self.record_groups = {}
        self.closed_groups = {}
        self.native_writer = native_writer
        self.native_can_writer = native_can_writer
        self.record_rows = []
        self.record_window_rows = MIN_WINDOW_ROWS
        self.recorded_lookups = []
        self.record_lookups = False
        self.record_raw = []
        self.can_observer = None
        self.logging_capture = None
        self.next_core_ns = self.missed_core = 0
        self.trigger_rules = ()
        self.trigger_rejections = 0
        self.last_burst_trigger = -1
        self.calibration_window = None
        self.authorize = authorize or (lambda actor, action, _: actor == principal and (
            editable or action.lower() in {"read", "open", "subscribe", "status"}))
        self.service = LocalCalibration(bank.catalog, dataset, bank, authorize=self.authorize,
                                        journal=self)
        self.engineering = EngineeringSession(principal, calibration=self.service,
                                              authorize=self.authorize)
        self.source = ("signal", 1)
        self.observation = ("observation", 1)
        self.measurement_ids = {}
        self.measurement_routes = {}
        self.measurement_selection = ()
        self.native_publication_slots = set()
        for obj, slot in bank.record_outputs.items():
            entry = bank.catalog.resolve(bank.catalog.handle(obj))
            if "measurable" not in entry["capabilities"]:
                continue
            if slot == self.primary_slot:
                self.measurement_ids[obj] = self.observation
            else:
                self.measurement_routes[slot] = ("native-measurement", slot)
                self.measurement_ids[obj] = self.measurement_routes[slot]
        if not getattr(bank, 'inline_publications', False) and len(self.measurement_routes) > 128:
            raise ValueError("measurement Catalog exceeds the host selector capacity")
        self.record_source = ("committed", 1)
        self.native_sources = {obj: ("native-record", obj) for obj in bank.record_outputs}
        self.active_record_sources = ()
        self.diagnostic = ("D4", 1)
        self.operating_point = ("D3", 1)
        self.trace_losses = 0
        self.latest_lookups = {}
        self.acquisition = AcquisitionManager((boot, generation), [self.source, self.observation, self.record_source, self.diagnostic,
                                                          self.operating_point, *self.native_sources.values(),
                                                          *self.measurement_routes.values(), *extra_sources], self.authorize, max_slots=4099, max_queue_cells=8192)
        self.subscription = self.acquisition.open(principal, expires_ns=(1 << 64) - 1, now_ns=0)
        self.acquisition.subscribe(self.subscription, self.source, interval_ns=0, depth=16)
        self.acquisition.subscribe(self.subscription, self.diagnostic, interval_ns=0, depth=16)
        self.acquisition.subscribe(self.subscription, self.operating_point, interval_ns=0, depth=16)

    def recovered_requests(self):
        return self.journal.recovered_requests()

    def select_measurement_exports(self):
        selection = {slot for slot, route in self.measurement_routes.items() if self.acquisition.routes.get(route)}
        if self.logging_capture:
            selection.update(self.logging_capture.output_slots - {1})
            selection.update(rule.slot for rule in self.trigger_rules if rule.slot != 1)
        selection = tuple(sorted(selection))
        if selection != self.measurement_selection:
            self.bank.send(' '.join(map(str, (32, len(selection), *selection))))
            if self.bank.reply() != 'measurement selected':
                raise RuntimeError('Native measurement selection rejected')
            self.measurement_selection = selection

    def publish_measurement_exports(self):
        if not self.measurement_selection:
            return
        self.bank.send('33')
        for _ in range(2 * len(self.measurement_selection) + 1):
            line = self.bank.reply()
            if line == 'measurement drained':
                return
            if not line.startswith('data '):
                raise RuntimeError('Native measurement export unavailable')
            row = Observation.from_native_line(line[5:])
            route = self.measurement_routes.get(row.slot)
            if row.slot not in self.measurement_selection:
                raise RuntimeError('Unexpected native measurement slot')
            if route:
                self.acquisition.publish((row.boot.hex(), row.generation), route, row.source_ns, row, now_ns=self.tick)
            yield row
        raise RuntimeError('Native measurement transfer exceeds its admitted selection')

    def __call__(self, entry):
        self.journal(entry)
        if self.native_recording is not None and entry.phase in {"ACTIVATE", "COMMIT", "ROLLBACK"}:
            self.native_recording.transition(entry)
            for session, _, _ in self.record_groups.values():
                session.transition(entry)
        if self.writer is not None and entry.phase in {"ACTIVATE", "COMMIT", "RECONCILE"}:
            if self.calibration_window is None:
                raise RuntimeError('Calibration activation requires a Capture reservation')
            self.calibration_window.extend(self.encoder.transition(entry))

    def apply_calibration_boundary(self, eng, tx, now, *, reconcile=False):
        target = eng._own(tx, 'activate').target
        preflight = getattr(self.journal, 'admit_activation', None)
        if preflight is not None:
            preflight()
        writer = self.writer
        if writer is not None:
            writer.reserve_calibration(target)
            self.calibration_window = []
        try:
            if reconcile:
                eng.reconcile(tx, now)
            else:
                save_candidate = getattr(self.journal, 'save_candidate', None)
                if save_candidate is not None and eng.outcome(tx) == 'PREPARED':
                    save_candidate(target)
                eng.activate_at_boundary(tx, now)
        finally:
            if writer is not None:
                events, self.calibration_window = self.calibration_window, None
                window = None
                if events:
                    window = Window(tuple(self.record_rows), tuple(self.record_raw), events=tuple(events),
                                    lookups=tuple(self.recorded_lookups), end_ns=now)
                    self.recorded_lookups.clear()
                    self.record_rows.clear()
                    self.record_raw.clear()
                writer.finish_calibration(window)

    def _recording_deadline(self, lease):
        if type(lease) is not int or not 1 <= lease <= (1 << 64) - 1 - self.tick:
            raise ValueError("invalid native recording lease")
        return self.tick + lease

    def start_recording(self, path, args, *, group=0, engineering=None, logging_generation=None):
        eng = engineering or self.engineering
        eng._check("record", "capture")
        if self.writer is not None or (self.native_recording is not None and not group):
            raise RuntimeError("recording already open")
        active = self.service.active
        backend = "native" if group else args.get("backend", "python")
        if backend == "native":
            retention_profile = None
            retention_group_rates = []
            if group and self.native_recording is not None and self.native_recording.retention_stopped:
                raise ValueError("native recording group admission stopped after retention failure")
            if "retention" in args:
                if group or "logging_table" not in args:
                    raise ValueError("Native retention requires one root Logging Table session")
                retention_profile = RetentionProfile.admit(args["retention"], path.parent)
            rules = compile_rules(args.get("trigger_rules", []), self.bank.catalog,
                                  self.bank.record_outputs)
            if self.native_writer is None:
                raise ValueError("native backend was not configured by the host")
            table = None
            table_groups = ()
            logging_selections = args.get('logging_selections')
            if "logging_table" in args:
                if group or "objects" in args or args.keys() & {"profile", "periodic", "interval_ns", "phase_ns"}:
                    raise ValueError("Logging Table cannot be combined with direct native capture options")
                limits = getattr(self.bank, "logging_limits", {})
                table = LoggingTable.compile(args["logging_table"], self.bank.catalog, **limits)
                unsupported = tuple(item.object_id for item in table.selections
                                    if item.burst_interval_ns is not None and item.mode != 'periodic')
                if unsupported:
                    raise ValueError("Native burst admission requires periodic acquisition")
                grouped = {}
                for item in table.selections:
                    grouped.setdefault((item.mode, item.interval_ns, item.burst_interval_ns or 0,
                                        item.burst_duration_ns), []).append(item)
                table_groups = tuple((mode, interval_ns, burst_interval, burst_duration, tuple(items))
                                     for (mode, interval_ns, burst_interval, burst_duration), items
                                     in sorted(grouped.items()))
                if retention_profile is not None:
                    user_bytes_per_second = 0
                    for _, group_interval, group_burst, _, group_items in table_groups:
                        group_handles = tuple(self.bank.catalog.handle(item.object_id) for item in group_items)
                        group_plan = compile_group(self.bank.catalog, group_handles, profile="B")
                        period = group_burst or group_interval
                        row_rate = (1_000_000_000 + period - 1) // period
                        group_rate = group_plan.record_bytes * row_rate
                        retention_group_rates.append(group_rate)
                        user_bytes_per_second += group_rate
                group_limit = getattr(self.bank, "capture_group_limit", 3)
                if len(table_groups) > group_limit + 1:
                    raise ValueError("Logging Table exceeds native acquisition group admission")
                if rules and not any(burst_interval for _, _, burst_interval, _, _ in table_groups):
                    raise ValueError("Native trigger rules require a pre-admitted burst group")
                minimum = 500_000 if getattr(self.bank, "autonomous_mode", False) else 1_000_000
                if any(not minimum <= interval_ns <= 10**12
                       for _, interval_ns, _, _, _ in table_groups):
                    raise ValueError("Logging Table acquisition interval is outside native capture admission")
                if hasattr(self.bank, "capture_group_for"):
                    for _, _, _, _, items in table_groups:
                        handles_for_group = tuple(self.bank.catalog.handle(item.object_id) for item in items)
                        specs = [dict(object_id=item.object_id, mode=item.mode,
                                      interval_ns=item.interval_ns, delta=item.delta,
                                      hysteresis=item.hysteresis, condition=item.condition)
                                 for item in items]
                        self.bank.capture_logging_group_for(handles_for_group, specs)
                        compile_group(self.bank.catalog, handles_for_group, profile="B")
                limits = getattr(self.bank, "logging_limits", {})
                active_sessions = list(self._active_recordings())
                reserved_channels = sum(session.selected_channels for session in active_sessions)
                reserved_rate = sum(session.reserved_rate for session in active_sessions)
                if (reserved_channels + len(table.selections) > limits.get('channel_limit', 32768) or
                        reserved_rate + table.reserved_user_rate > limits.get('rate_limit', 2_048_000)):
                    raise ValueError('Aggregate native Logging Table admission rejected')
                if table_groups:
                    mode, interval, burst_interval, burst_duration, items = table_groups[0]
                    selection = [item.object_id for item in items]
                    logging_selections = [dict(object_id=item.object_id, mode=item.mode,
                                               interval_ns=item.interval_ns, delta=item.delta,
                                               hysteresis=item.hysteresis, condition=item.condition,
                                               burst_interval_ns=item.burst_interval_ns or 0,
                                               burst_duration_ns=item.burst_duration_ns)
                                           for item in items]
                    profile, periodic, phase = "B", mode == "periodic", 0
                    interval = interval if periodic else 0
                else:
                    interval, selection = 0, ()
                    profile, periodic, phase = "A", False, 0
                logging_generation = table.generation
            else:
                selection = args.get("objects")
                profile, periodic = args.get("profile", "B"), args.get("periodic", False)
                interval, phase = args.get("interval_ns", 0), args.get("phase_ns", 0)
            if isinstance(selection, tuple):
                selection = list(selection)
            mandatory_only = isinstance(selection, list) and not selection and not group
            if (not isinstance(selection, list) or len(selection) > 32768 or
                    not selection and not mandatory_only or
                    any(not isinstance(obj, str) or obj not in self.native_sources for obj in selection) or
                    len(set(selection)) != len(selection)):
                raise ValueError("invalid or unadmitted native Catalog selection")
            if mandatory_only and (profile != "A" or periodic):
                raise ValueError("mandatory-only recording requires the coherent parent session profile")
            handles = [self.bank.catalog.handle(obj) for obj in selection]
            routes = tuple(self.native_sources[obj] for obj in selection)
            diagnostics = args.get("diagnostics", [])
            if (not isinstance(diagnostics, list) or any(type(kind) is not int or kind not in (3, 4)
                                                         for kind in diagnostics) or
                    len(set(diagnostics)) != len(diagnostics) or group and diagnostics):
                raise ValueError("invalid native lookup diagnostics admission")
            diagnostic_segment_rows = args.get("diagnostic_segment_rows", 0)
            if type(diagnostic_segment_rows) is not int or not 0 <= diagnostic_segment_rows <= 1_000_000:
                raise ValueError("invalid native diagnostic segment row count")
            if retention_profile is not None and diagnostics and not diagnostic_segment_rows:
                diagnostic_segment_rows = 60
            capture_can = args.get("raw_can", False)
            if group and capture_can:
                raise ValueError("raw CAN is owned by the recording session")
            if type(capture_can) is not bool or (capture_can and self.native_can_writer is None):
                raise ValueError("native raw CAN backend was not configured by the host")
            can_segment_rows = args.get("can_segment_rows", 0)
            raw_can_max_frames_per_second = args.get("raw_can_max_frames_per_second", 0)
            if (type(raw_can_max_frames_per_second) is not int or
                    not 0 <= raw_can_max_frames_per_second <= 1_000_000 or
                    retention_profile is not None and capture_can and raw_can_max_frames_per_second < 1 or
                    (not capture_can or retention_profile is None) and raw_can_max_frames_per_second):
                raise ValueError("native retained Raw CAN requires an explicit admitted frames/s envelope")
            if retention_profile is not None and capture_can and not can_segment_rows:
                can_segment_rows = max(1, 10 * raw_can_max_frames_per_second)
            if (type(can_segment_rows) is not int or not 0 <= can_segment_rows <= 1_000_000 or
                    can_segment_rows and not capture_can):
                raise ValueError("invalid native CAN segment row count")
            fifo_bytes = args.get("fifo_bytes", 4096)
            if type(fifo_bytes) is not int or fifo_bytes not in (4096, 8192, 16384, 32768, 65536):
                raise ValueError("invalid native measurement FIFO size")
            authored_group = (profile == "B" and hasattr(self.bank, "capture_group_for") and
                              (periodic or logging_selections is not None))
            default_blocks = 32 if len(selection) > 64 or authored_group else 0
            block_count = args.get("block_count", default_blocks)
            if type(block_count) is not int or not 0 <= block_count <= 64:
                raise ValueError("invalid native block pool depth")
            if authored_group and not block_count:
                raise ValueError("Authored periodic Profile B requires its admitted bounded block pool")
            minimum_periodic_interval = 500_000 if getattr(self.bank, "autonomous_mode", False) else 1_000_000
            authored_task = None
            if (type(periodic) is not bool or type(phase) is not int or
                    profile not in ("A", "B") or
                    periodic and (profile != "B" or type(interval) is not int or
                                  not minimum_periodic_interval <= interval <= 10**12 or not 0 <= phase < interval) or
                    not periodic and (phase or profile == "B" and hasattr(self.bank, "capture_group_for") and
                                      logging_selections is None)):
                raise ValueError("invalid native periodic schedule")
            if hasattr(self.bank, "capture_group_for") and not mandatory_only:
                if profile == "A" and not periodic:
                    authored_task, _ = self.bank.capture_task_for(handles)
                elif profile == "B" and (periodic or logging_selections is not None):
                    # Full Catalog/task ownership is resolved before leases or
                    # a writer are opened. NativeSession repeats the same check
                    # at its construction boundary.
                    self.bank.capture_group_for(handles)
                else:
                    raise ValueError("Authored native recording requires coherent Profile A or periodic Profile B")
            if group and (profile != "B" or not (periodic or logging_selections is not None)):
                raise ValueError("Additional authored recording groups require periodic Profile B")
            if group and args.get("online_events", False):
                raise ValueError("CAL-D and lifecycle event streams are owned by the primary recording group")
            online_events = False if group else (retention_profile is not None or
                                                  args.get("online_events", False))
            if type(online_events) is not bool:
                raise ValueError("invalid online event admission")
            event_capacity = args.get("event_capacity", 256)
            if type(event_capacity) is not int or not 1 <= event_capacity <= 256:
                raise ValueError("invalid native calibration event capacity")
            if retention_profile is not None:
                core_widths = {'u8': 1, 'u16': 2, 'u32': 4, 'u64': 8,
                               'i8': 1, 'i16': 2, 'i32': 4, 'i64': 8,
                               'f32': 4, 'f64': 8, 'bool': 1, 'enum32': 4, 'array': 16}
                core_bps = 16 + sum(core_widths[row['type']['kind']] + 1 + 8
                                    for row in logging_plan([])['system_core']['periodic'])
                # The profile reserves each bounded mandatory event envelope
                # over the shortest 60-second protected window. This is a
                # conservative event burst budget, independent of User rows.
                event_bps = (3 * event_capacity * RECORD.size + 59) // 60
                raw_can_bps = raw_can_max_frames_per_second * 117
                mandatory_bps = core_bps + event_bps + raw_can_bps
                total_bps = sum(retention_group_rates) + mandatory_bps
                if total_bps > retention_profile.bytes_per_second:
                    raise ValueError("Native retention reservation is below aggregate User/Core/event/Raw CAN demand")
                root_group_rate = retention_group_rates[0] if retention_group_rates else 0
                self._native_retention_root_rate = root_group_rate + mandatory_bps
                self._native_retention_profile_rate = retention_profile.bytes_per_second
            retention_group_rate = 0
            retention_root = self.native_recording if group else None
            if retention_root is not None and retention_root.retention is not None:
                group_periods = ([item.get('burst_interval_ns') or item['interval_ns']
                                  for item in logging_selections]
                                 if logging_selections else [interval])
                if any(type(value) is not int or value < 1 for value in group_periods):
                    raise ValueError("Native child group has no admitted retention acquisition rate")
                row_rate = max((1_000_000_000 + value - 1) // value for value in group_periods)
                retention_group_rate = compile_group(self.bank.catalog, handles, profile='B').record_bytes * row_rate
                if (retention_root.retention_reserved_bps + retention_group_rate >
                        retention_root.retention.profile.bytes_per_second):
                    raise ValueError("Native child group exceeds aggregate retention stream reservation")
            segment_rows = args.get("segment_rows", 0)
            if type(segment_rows) is not int or not 0 <= segment_rows <= 1_000_000:
                raise ValueError("invalid native segment row count")
            if retention_profile is not None and table_groups and not segment_rows:
                group_mode, group_interval, group_burst, _, _ = table_groups[0]
                segment_rows = (max(1, (10_000_000_000 + (group_burst or group_interval) - 1) //
                                    (group_burst or group_interval)) if group_mode == "periodic" else 1)
            if hasattr(self.bank, "logging_limits") and not mandatory_only and (
                    authored_task is not None or (periodic and profile == "B" and
                                                  hasattr(self.bank, "capture_group_for")) or authored_group):
                if logging_selections is not None:
                    candidate_rate = sum((1_000_000_000 + item['interval_ns'] - 1) // item['interval_ns']
                                         for item in logging_selections)
                else:
                    candidate_period = (interval if periodic else self.bank.task_period_ns(authored_task))
                    candidate_rate = (len(handles) * 1_000_000_000 + candidate_period - 1) // candidate_period
                active_sessions = list(self._active_recordings())
                reserved_channels = sum(session.selected_channels for session in active_sessions)
                reserved_rate = sum(session.reserved_rate for session in active_sessions)
                limits = self.bank.logging_limits
                if (reserved_channels + len(handles) > limits['channel_limit'] or
                        reserved_rate + candidate_rate > limits['rate_limit']):
                    raise ValueError('Aggregate native recording rate/channel admission rejected')
            lease = args.get("lease_ns", (1 << 64) - 1 - self.tick)
            token = self.acquisition.open(eng.principal, expires_ns=self._recording_deadline(lease),
                                          now_ns=self.tick)
            try:
                if mandatory_only:
                    pass
                elif authored_task is not None or (periodic and profile == "B" and
                                                  hasattr(self.bank, "capture_group_for")):
                    # The native commit path has one admitted group endpoint;
                    # reserving an idle Python queue cell per signal would
                    # both waste memory and reintroduce per-value Python work.
                    self.acquisition.subscribe(token, self.record_source, interval_ns=interval, depth=1)
                elif authored_group:
                    self.acquisition.subscribe(token, self.record_source,
                                               interval_ns=min(item['interval_ns'] for item in logging_selections),
                                               depth=1)
                else:
                    for route in routes:
                        self.acquisition.subscribe(token, route, interval_ns=interval, depth=1)
                if interval > (1 << 64) - 1:
                    raise ValueError("recording interval out of range")
                session = NativeSession(path, self.native_writer, self.bank, handles,
                                                      active, self.boot, interval, self.tick, segment_rows, event_capacity,
                                                      self.native_can_writer if capture_can else None, fifo_bytes=fifo_bytes, profile=profile, periodic=periodic, phase_ns=phase, group=group, diagnostics=diagnostics, block_count=block_count,
                                                      diagnostic_segment_rows=diagnostic_segment_rows,
                                                      can_segment_rows=can_segment_rows, online_events=online_events,
                                                      authored_task=authored_task,
                                                      parent_session_id=(self.native_recording.session_id
                                                                         if group and self.native_recording else None),
                                                      parent_event_start_index=(
                                                          self.native_recording.calibration_event_count
                                                          if group and self.native_recording else 0),
                                                      provider_observations=self.core_provider_observations,
                                                      linux_metrics=self.linux_core_metrics,
                                                      logging_generation=(logging_generation if logging_generation is not None
                                                                          else args.get("logging_generation")),
                                                      logging_table=(json.loads(json.dumps(args["logging_table"]))
                                                                     if "logging_table" in args else None),
                                                      logging_selections=logging_selections,
                                                      retention_profile=retention_profile,
                                                      retention_owner=(self.native_recording
                                                                       if group and self.native_recording else None))
                if group and retention_root is not None and retention_root.retention is not None:
                    session.retention_reserved_bps = retention_group_rate
            except BaseException:
                self.acquisition.close(token)
                raise
            if group:
                self.record_groups[group] = session, token, routes
                if self.native_recording is not None:
                    self.native_recording.child_sessions[group] = session
                    if self.native_recording.retention is not None:
                        self.native_recording.retention_reserved_bps += retention_group_rate
                return {"status": "OPEN", "backend": "native", "group": group}
            self.native_recording = session
            if session.retention is not None:
                session.retention_reserved_bps = self._native_retention_root_rate
            self.closed_groups = {}
            self.active_record_sources = routes
            self.recorder = token
            if table is not None:
                try:
                    for child_group, (child_mode, child_interval, child_burst_interval,
                                      child_burst_duration, child_items) in enumerate(table_groups[1:], 1):
                        child_periodic = child_mode == "periodic"
                        child_segment_rows = args.get("segment_rows", 0)
                        if retention_profile is not None and not child_segment_rows:
                            child_period = child_burst_interval or child_interval
                            child_segment_rows = (max(1, (10_000_000_000 + child_period - 1) // child_period)
                                                  if child_mode == "periodic" else 1)
                        child = {"objects": [item.object_id for item in child_items], "profile": "B",
                                 "periodic": child_periodic,
                                 "interval_ns": child_interval if child_periodic else 0, "phase_ns": 0,
                                 "segment_rows": child_segment_rows,
                                 "logging_selections": [dict(object_id=item.object_id, mode=item.mode,
                                                              interval_ns=item.interval_ns, delta=item.delta,
                                                              hysteresis=item.hysteresis,
                                                              condition=item.condition,
                                                              burst_interval_ns=item.burst_interval_ns or 0,
                                                              burst_duration_ns=item.burst_duration_ns)
                                                        for item in child_items]}
                        self.start_recording(path / f"group-{child_group}", child, group=child_group,
                                             engineering=eng, logging_generation=table.generation)
                        child_session = self.record_groups[child_group][0]
                        child_session.logging_table = json.loads(json.dumps(args["logging_table"]))
                        child_session._persist_context()
                except BaseException:
                    self.stop_recording(invalidated=True)
                    raise
            if not group:
                self.trigger_rules = rules
                self.trigger_rejections = 0
                if rules and hasattr(self, "sync_native_publications"):
                    try:
                        self.sync_native_publications()
                    except BaseException:
                        self.trigger_rules = ()
                        self.stop_recording(invalidated=True)
                        raise
            return {"status": "OPEN", "backend": "native", "session_id": str(session.session_id)}
        if backend != "python":
            raise ValueError("unknown recording backend")
        record_lookups = args.get('record_lookups', False)
        if type(record_lookups) is not bool or record_lookups and not getattr(self.bank, 'active_cell', False):
            raise ValueError('Lookup recording requires admitted Active Cell support')
        retention = None
        if 'retention' in args:
            if 'logging_table' not in args:
                raise ValueError('Hybrid retention requires an admitted Logging Table')
            parent = next((candidate for candidate in path.parents if candidate.is_dir()), Path('.'))
            retention = RetentionProfile.admit(args['retention'], parent)
        if 'trigger_rules' in args and retention is None:
            raise ValueError('Automatic triggers require hybrid retention')
        rules = compile_rules(args.get('trigger_rules', []), self.bank.catalog, self.bank.record_outputs)
        names, logging = {self.primary_slot: "Derived"}, None
        self.record_window_rows = MIN_WINDOW_ROWS
        writer_profile = {}
        context = {'boot': self.boot, 'catalog_generation': self.acquisition.incarnation[1], 'started_ns': self.tick}
        if (deployment_id := getattr(self.bank, 'deployment_id', None)) is not None:
            context['deployment_id'] = deployment_id
        if record_lookups:
            context['record_lookups'] = True
        if self.sil_transport is not None:
            context['virtual_can_seed'] = self.sil_transport.seed
        if 'logging_table' in args:
            limits = getattr(self.bank, 'logging_limits', {'channel_limit': 16, 'rate_limit': 256})
            table = LoggingTable.compile(args['logging_table'], self.bank.catalog, **limits)
            if retention is None and any(item.burst_interval_ns for item in table.selections):
                raise ValueError('Burst capture requires hybrid retention')
            try:
                logging = LoggingCapture(table, self.bank.record_outputs, self.tick)
            except KeyError as error:
                raise ValueError('Logging Table source is not exported by the native runtime') from error
            if not getattr(self.bank, 'inline_publications', False):
                export_slots = (self.measurement_routes.keys() | logging.output_slots |
                                {rule.slot for rule in rules}) - {self.primary_slot}
                if len(export_slots) > 128:
                    raise ValueError('Combined native export selectors exceed admission')
            names = {self.bank.record_outputs[item.object_id]:
                     self.bank.catalog.resolve(self.bank.catalog.handle(item.object_id))['name']
                     for item in table.selections}
            if getattr(self.bank, 'inline_publications', False):
                self.record_window_rows = authored_window_rows(len(table.selections), table.reserved_user_rate)
                if self.record_window_rows > MIN_WINDOW_ROWS:
                    writer_profile = {'depth': AUTHORED_USER_DEPTH, 'window_limit': self.record_window_rows,
                                      'group_channels': 32}
            context['logging_table'] = args['logging_table']
            context['mandatory_core'] = table.mandatory_ids
            if retention:
                context['retention_profile'] = args['retention']
                context['trigger_rules'] = args.get('trigger_rules', [])
        else:
            self.recorder = self.acquisition.open(eng.principal, expires_ns=(1 << 64) - 1, now_ns=self.tick)
            try:
                self.acquisition.subscribe(self.recorder, self.record_source, interval_ns=0, depth=2)
            except Exception:
                self.acquisition.close(self.recorder)
                self.recorder = None
                raise
        try:
            self.writer = SegmentWriter(path, names, catalog=self.bank.catalog,
                                        datasets=(active,), activation_events=True, session_context=context,
                                        core_depth=2 if logging else 0, retention_profile=retention, **writer_profile)
        except Exception:
            if self.recorder is not None:
                self.acquisition.close(self.recorder)
                self.recorder = None
            raise
        self.record_lookups = record_lookups
        self.logging_capture = logging
        self.trigger_rules = rules
        self.trigger_rejections = 0
        self.last_burst_trigger = -1
        self.next_core_ns, self.missed_core = self.tick, 0
        self.encoder = CalibrationEvents(UUID(hex=self.boot), UUID(int=4), UUID(int=5),
                                         generation=self.acquisition.incarnation[1], domain=10, node=1, core=0)
        if not self.writer.submit(Window(events=(self.encoder.checkpoint(self.tick, active.identity),),
                                        end_ns=self.tick)):
            raise RuntimeError("initial recording checkpoint rejected")
        return {"status": "OPEN"}

    def flush_recording(self):
        if self.record_rows or self.record_raw or self.recorded_lookups:
            rows, raw, lookups = tuple(self.record_rows), tuple(self.record_raw), tuple(self.recorded_lookups)
            self.record_rows.clear()
            self.record_raw.clear()
            self.recorded_lookups.clear()
            last = max((row.capture_ns if row.capture_ns is not None else row.dispatch_ns for row in rows), default=0)
            end = max(last, raw[-1].rx_ns if raw else 0, lookups[-1][0] if lookups else 0)
            self.writer.submit(Window(rows, raw, end_ns=end, lookups=lookups))

    def _stop_group(self, group, *, invalidated=False):
        session, token, _ = self.record_groups.pop(group)
        parent_id = getattr(self.native_recording, 'session_id', None)
        if parent_id is not None and getattr(session, 'parent_session_id', None) == str(parent_id):
            session.parent_event_end_index = self.native_recording.calibration_event_count
            session._persist_context()
        try:
            status = session.close(now_ns=self.tick, invalidated=invalidated)
        finally:
            if token in self.acquisition.sessions:
                self.acquisition.close(token)
            self.closed_groups[group] = session.status
        return status

    def _active_recordings(self):
        if self.native_recording is not None:
            yield self.native_recording
        for session, _, _ in self.record_groups.values():
            yield session

    def stop_recording(self, *, invalidated=False):
        if self.native_recording is not None:
            native = self.native_recording
            parent_id = getattr(native, 'session_id', None)
            for group in tuple(self.record_groups):
                session = self.record_groups[group][0]
                if parent_id is not None and getattr(session, 'parent_session_id', None) == str(parent_id):
                    session.parent_event_end_index = native.calibration_event_count
                    session._persist_context()
            self.native_recording = None
            for group in tuple(self.record_groups):
                try:
                    self._stop_group(group, invalidated=invalidated)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    self.closed_groups[group] = {"status": "INCOMPLETE", "error": str(error)}
            if self.closed_groups:
                persist(native.path / "group-status.json", json.dumps(self.closed_groups).encode())
            try:
                self.closed_recording = native.close(now_ns=self.tick, invalidated=invalidated)
            finally:
                if self.recorder in self.acquisition.sessions:
                    self.acquisition.close(self.recorder)
                self.recorder = None
            if self.closed_groups:
                self.closed_recording = dict(self.closed_recording, groups=self.closed_groups)
                if any(value.get("status") != "COMPLETE" for value in self.closed_groups.values()):
                    self.closed_recording["status"] = "INCOMPLETE"
            self.trigger_rules = ()
            if hasattr(self, "sync_native_publications"):
                try:
                    self.sync_native_publications()
                except (OSError, RuntimeError, ValueError) as error:
                    self.native_publication_fault = str(error)
            return self.closed_recording
        if self.writer is None:
            return self.closed_recording or {"status": "IDLE"}
        self._advance_logging()
        self.flush_recording()
        status = self.writer.close(logging_report=self.logging_report())
        self.writer = self.logging_capture = None
        if self.recorder is not None:
            self.acquisition.close(self.recorder)
            self.recorder = None
        self.closed_recording = status
        return status

    def _expire_native_recording(self):
        if self.native_recording:
            native = self.native_recording
            if getattr(native, "mandatory_only", False):
                self.acquisition.expire(self.tick)
                if self.recorder not in self.acquisition.sessions:
                    self.stop_recording(invalidated=True)
                return
            native_authored = native.authored_task is not None or native.authored_group
            generation = 1 if native_authored else 3
            sources = ((self.record_source,) if native_authored
                       else self.active_record_sources)
            if not all(self.acquisition.admitted(self.recorder, route, (self.boot, generation), now_ns=self.tick)
                       for route in sources):
                self.stop_recording(invalidated=True)

        for group, (session, token, routes) in tuple(self.record_groups.items()):
            native_authored = session.authored_task is not None or session.authored_group
            generation = 1 if native_authored else 3
            sources = ((self.record_source,) if native_authored else routes)
            if not all(self.acquisition.admitted(token, route, (self.boot, generation), now_ns=self.tick)
                       for route in sources):
                self._stop_group(group, invalidated=True)

    def _record_samples(self, rows):
        for row in rows:
            self.record_rows.append(row)
            if len(self.record_rows) >= self.record_window_rows:
                self.flush_recording()

    def logging_report(self):
        if self.logging_capture is not None:
            return {'sources': self.logging_capture.stats(), 'missed_core': self.missed_core,
                    'trigger_queue_rejections': self.trigger_rejections}
        return None

    def record_sil_bus_transition(self, event):
        """Persist authoritative VirtualCan state/error/drop events when admitted."""
        kind = None
        old = new = 0
        request_number = getattr(getattr(event, "request", None), "number", 0)
        if event.state in {"BUS_OFF_ENTER", "RECOVERED"}:
            kind = 6
            old, new = (1, 3) if event.state == "BUS_OFF_ENTER" else (3, 1)
        elif event.state == "DROPPED" or event.state == "BUS_OFF" or event.rx == "RX_LOST":
            kind = 5
        elif event.rx == "RX_CORRUPTED":
            kind = 4
        if kind is None:
            return
        if not self.sil_transport or event.time_ns < self.tick:
            raise ValueError("Invalid virtual CAN event clock")
        self.tick = event.time_ns
        if self.native_recording is not None:
            if kind == 5:
                # The existing VirtualCan request number is the authoritative
                # source sequence for queue/bus drops; RX_LOST has no request
                # sequence and remains explicitly zero.
                old, new = request_number, request_number
            self.native_recording.record_system_event(
                kind, time_ns=self.tick,
                subject=CORE_CHANNEL_IDS[
                    f"System.Can.{event.bus}.State" if kind == 6 else
                    f"System.Can.{event.bus}.Drops" if kind == 5 else
                    f"System.Can.{event.bus}.Errors"],
                producer=uuid5(NAMESPACE_URL, f"vclp:virtual-can:{event.bus}"),
                node=self.native_recording.context["node"], core=0, arg0=old, arg1=new)
            return
        if kind != 6:
            return
        if self.writer is None:
            return
        name = f"System.Can.{event.bus}.State"
        subject = next(item['uuid'] for item in logging_plan([])['system_core']['periodic'] if item['name'] == name)
        self.sil_event_sequence += 1
        old, new = (1, 3) if event.state == "BUS_OFF_ENTER" else (3, 1)
        record = CoreEvent(1, 6, 1, self.bank.catalog.handle(self.stimulated_input).generation, 0,
                           self.tick, self.sil_event_sequence, UUID(hex=self.boot), 10, 1, 0, 1, self.tick,
                           UUID(subject), bytes(32), old, new, uuid5(NAMESPACE_URL, f"vclp:virtual-can:{event.bus}"))
        self.flush_recording()
        self.writer.submit(Window(events=((self.tick, record),), end_ns=self.tick))

    def core_diagnostics(self):
        return sample_runtime_core(self.tick, self.bank,
                                   self._core_recorder_stats(),
                                   extra=self.core_provider_observations(self.tick),
                                   linux_metrics=self.linux_core_metrics)

    def _core_recorder_stats(self):
        if self.native_recording is not None:
            return self.native_recording.core_provider_stats()
        if self.writer:
            stats = {'lost': self.writer.dropped_observations + self.writer.dropped_raw,
                     'committed_bytes': self.writer.bytes_committed,
                     'session_id_bytes': self.writer.session_id.bytes,
                     'state_code': 5 if self.writer.failure else 2}
            retention = self.writer.retention
            if retention is not None:
                stats['armed'] = self.writer.failure is None and not self.writer.closed
                stats['triggered'] = any(not event.get('released', False)
                                         for event in retention.status['events'].values())
            try:
                volume = os.statvfs(self.writer.root)
            except OSError:
                pass
            else:
                stats['free_space_bytes'] = volume.f_bavail * volume.f_frsize
                stats['storage_state_code'] = 3 if stats['free_space_bytes'] == 0 else 1
            return stats
        return None

    def core_provider_observations(self, source_ns=None):
        stamp = self.tick if source_ns is None else source_ns
        providers = {}
        if getattr(self.bank, 'autonomous_mode', False):
            providers['System.Time.0.State'] = (0, stamp)
        if self.sil_transport is not None:
            for bus in self.sil_transport.diagnostics()[:len(self.sil_tx_counts)]:
                index, outcomes = bus['bus'], bus['outcomes']
                providers[f'System.Can.{index}.State'] = (3 if bus['off'] else 1, stamp)
                providers[f'System.Can.{index}.Tx'] = (self.sil_tx_counts[index], stamp)
                providers[f'System.Can.{index}.Errors'] = (
                    outcomes.get('RX_CORRUPTED', 0) + outcomes.get('BUS_OFF_ENTER', 0), stamp)
                providers[f'System.Can.{index}.Drops'] = (
                    outcomes.get('DROPPED', 0) + outcomes.get('RX_LOST', 0), stamp)
        return providers

    def _advance_logging(self):
        if self.logging_capture is None:
            return
        if self.writer.retention:
            last = max((event['triggers_ns'][-1] for event in self.writer.retention.status['events'].values()
                        if not event['released']), default=-1)
            if last > self.last_burst_trigger:
                self.logging_capture.start_burst(last, self.tick)
                self.last_burst_trigger = last
        self._record_samples(self.logging_capture.advance(self.tick))
        if self.tick >= self.next_core_ns:
            self.missed_core += (self.tick - self.next_core_ns) // SECOND_NS
            self.next_core_ns += ((self.tick - self.next_core_ns) // SECOND_NS + 1) * SECOND_NS
            self.flush_recording()
            core = self.core_diagnostics()
            self.writer.submit(Window(core=tuple(core), end_ns=self.tick))

    def acquire(self, now):
        self.tick = max(now, self.tick)
        self._expire_native_recording()
        self._advance_logging()
        for session in self._active_recordings():
            session.sample_periodic(self.tick)
            session.sample_core(self.tick)
            session.publish_ready()

    def cancel_stimulation(self, engineering):
        if self.stimulation:
            self.stimulation.disable(engineering)

    def _select_stimulation(self):
        selected = self.stimulation.select(self.tick) if self.stimulation else None
        if selected != self.selected_stimulation:
            self.bank.send('34 ' + ' '.join(map(str, selected or (0, 0, 0, 0))))
            if self.bank.reply() != 'stimulation selected':
                raise RuntimeError('Native input selection failed')
            self.selected_stimulation = selected

    def receive_can(self, bus, frame, source_ns, time_ns, *, tx=False, esi=None):
        """Pass a completed SIL transfer through the fixture's existing DBC route."""
        if (not isinstance(frame, CanFrame) or type(bus) is not int or not 0 <= bus < 4 or frame.remote
                or not 0 <= source_ns <= time_ns < 2**64 or time_ns < self.tick):
            raise ValueError('CAN transfer outside the admitted native SIL profile')
        self.tick = time_ns
        if not tx:
            self._select_stimulation()
            self.select_measurement_exports()
        self.seq += 1
        flags = int(frame.extended) | (2 if tx else 0) | (4 if frame.fd else 0) | (8 if frame.brs else 0) | (16 if esi else 0)
        self.bank.send(f"{37 if tx else 36} {bus} {self.seq} 0 {source_ns} {time_ns} 1 {self.boot} "
                       f"{frame.payload.hex() or '-'} {frame.identifier} {frame.dlc} {len(frame.payload)} {flags}")
        answer = self.bank.reply().split()
        if len(answer) != 2 or answer[0] != 'rx':
            raise RuntimeError('Native SIL CAN result unavailable')
        if self.writer or self.can_observer:
            raw = RawFrame(self.boot, bus, self.seq, 0, source_ns, time_ns, 1, frame.payload,
                           frame.fd, frame.brs, frame.identifier, frame.dlc, frame.extended, tx)
            if self.can_observer:
                self.can_observer.observe(raw, esi)
        if self.writer:
            self.record_raw.append(raw)
            if len(self.record_raw) >= 128:
                self.flush_recording()
        if tx:
            self.sil_tx_counts[bus] += 1
        if tx or answer[1] != '0':
            return int(answer[1]), None
        evidence = self.bank.reply().split()
        if len(evidence) != 5 or evidence[0] != 'original':
            raise RuntimeError('Native original-input evidence unavailable')
        return 0, self._drain_committed(InputOrigin(*map(int, evidence[1:])))

    def _publish_committed(self, row, extra=()):
        self.acquisition.publish((row.boot.hex(), row.generation), self.source, row.source_ns,
                                 row.bits, now_ns=self.tick)
        if row.slot not in self.native_publication_slots:
            self.acquisition.publish((row.boot.hex(), row.generation), self.observation, row.source_ns,
                                     row, now_ns=self.tick)
        extra = tuple(extra)
        if self.logging_capture is not None:
            observed = (row, *extra)
            self.log_publications(observed)
        elif self.writer is not None:
            self.acquisition.publish((row.boot.hex(), row.generation), self.record_source,
                                     row.source_ns, row, now_ns=self.tick)
            pending, lost = self.acquisition.drain(self.recorder, self.record_source, now_ns=self.tick)
            if lost:
                self.writer.fail_input(RuntimeError("recording subscription overflow"))
            self.record_rows.extend(sample for _, sample in pending)
            if len(self.record_rows) >= 8:
                self.flush_recording()

    def log_publications(self, observed):
        self._record_samples(self.logging_capture.observe(observed, self.tick))
        self._advance_logging()
        for sample in observed:
            for rule in self.trigger_rules:
                if sample.slot == rule.slot and (request := rule.observe(sample, self.tick)):
                    self.flush_recording()
                    try:
                        self.writer.request_retention(request)
                    except ValueError:
                        self.trigger_rejections += 1

    def publish_lookup(self, row, binding, ordinal, status, payload):
        revision, x, y, tx, ty, result, xlo, xhi, ylo, yhi, flags, instance = unpack(
            "<32s5d6I", payload)
        trace = {"revision": revision.hex(), "x": x, "y": y, "weights": [tx, ty],
                 "result": result, "cells": [xlo, xhi, ylo, yhi], "flags": flags,
                 "instance": instance, "binding": int(binding), "ordinal": int(ordinal),
                 "release": row.release, "status": int(status)}
        trace.update(boot=row.boot.hex(), generation=row.generation, epoch=row.epoch,
                     domain=row.domain, node=row.node, core=row.core, task=row.task,
                     source_ns=row.dispatch_ns)
        key = (trace['task'], trace['binding'], trace['instance'])
        if key in self.latest_lookups or len(self.latest_lookups) < 64:
            self.latest_lookups[key] = trace
        self.acquisition.publish((row.boot.hex(), row.generation), self.diagnostic,
                                 row.dispatch_ns, trace, now_ns=self.tick)
        point = {key: trace[key] for key in ("revision", "x", "y", "result", "instance",
                                             "binding", "ordinal", "release", "status")}
        self.acquisition.publish((row.boot.hex(), row.generation), self.operating_point,
                                 row.dispatch_ns, point, now_ns=self.tick)
        if self.writer is not None and self.record_lookups:
            self.recorded_lookups.append((row.dispatch_ns, int(binding), int(ordinal),
                                          int(status), row.release, payload))
            if len(self.recorded_lookups) >= 128:
                self.flush_recording()

    def _drain_committed(self, origin=None):
        self.bank.send("2")
        tag, _, raw = self.bank.reply().partition(" ")
        if tag != "data":
            raise RuntimeError("expected native observation")
        row = Observation.from_native_line(raw)
        if origin is not None:
            row = replace(row, input_origin=origin)
        if self.bank.reply() != "drained":
            raise RuntimeError("native drain failed")
        self._publish_committed(row, self.publish_measurement_exports())
        self.bank.send("11")
        while True:
            fields = self.bank.reply().split()
            if len(fields) == 2 and fields[0] == "traces":
                self.trace_losses += int(fields[1])
                break
            if len(fields) != 5 or fields[0] != "trace":
                raise RuntimeError("native trace drain failed")
            _, binding, ordinal, status, raw = fields
            self.publish_lookup(row, binding, ordinal, status, bytes.fromhex(raw))
        if self.native_recording:
            self.native_recording.sample_core(self.tick)
            self.native_recording.publish_ready()
        return row

    def call(self, cmd, args, *, now=None, engineering=None):
        if cmd == "advance-clock":
            if now is not None:
                raise ValueError("logical advance is only available in SIL")
            delta = args["delta_ns"]
            if type(delta) is not int or not 0 <= delta <= 10**12:
                raise ValueError("invalid logical advance")
            self.acquire(self.tick + delta)
            return self.tick
        self.tick = self.tick + self.tick_step_ns if now is None else max(self.tick, now)
        eng = engineering or self.engineering
        self._expire_native_recording()
        if cmd in {"stim-start", "stim-stop", "stim-status"}:
            identity = args["object"]
            if self.stimulation is None or identity != self.stimulated_input:
                raise ValueError("Stimulation input is not admitted for this host")
            descriptor = self.bank.catalog.resolve(self.bank.catalog.handle(identity))
            if "override" not in descriptor["capabilities"] or descriptor["type"]["kind"] != "f64":
                raise ValueError("Stimulation requires the admitted typed Catalog binding")
            eng._check("read" if cmd == "stim-status" else "stimulate", identity)
            if cmd == "stim-stop":
                return {"cancelled": self.stimulation.disable(eng)}
            if cmd == "stim-start":
                token = self.stimulation.enable(eng, self.tick, args["priority"], args["ttl_ns"], args["points"])
                return {"source_id": token}
            selected = self.stimulation.select(self.tick)
            return {"source_id": selected[0] if selected else None}
        if cmd == "record-start":
            return self.start_recording(Path(args["path"]), args, engineering=eng)
        if cmd == "record-add-group":
            if self.native_recording is None:
                raise ValueError("no open native recording session")
            group = args["group"]
            group_limit = getattr(self.bank, "capture_group_limit", 3)
            if (type(group) is not int or group < 1 or group > group_limit or
                    group in self.record_groups or group in self.closed_groups):
                raise ValueError("invalid or already used native recording group")
            return self.start_recording(self.native_recording.path / f"group-{group}", args, group=group, engineering=eng)
        if cmd == "record-stop-group":
            eng._check("record", "capture")
            if type(args.get("group")) is not int or args["group"] not in self.record_groups:
                raise ValueError("native recording group is not active")
            return self._stop_group(args["group"])
        if cmd == "record-stop":
            eng._check("record", "capture")
            return self.stop_recording()
        if cmd == "record-renew":
            eng._check("record", "capture")
            deadline = self._recording_deadline(args["lease_ns"])
            group = args.get("group")
            if group is None:
                if self.native_recording is None:
                    raise ValueError("no open native recording lease")
                token = self.recorder
            else:
                if type(group) is not int or group not in self.record_groups:
                    raise ValueError("native recording group lease is not active")
                token = self.record_groups[group][1]
            self.acquisition.renew(token, expires_ns=deadline, now_ns=self.tick)
            return {"expires_ns": deadline}
        if cmd in {"record-trigger", "record-release"}:
            eng._check("record", "capture")
            if self.native_recording is not None:
                event = args.get('event')
                if not isinstance(event, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', event):
                    raise ValueError('Invalid native trigger event identity')
                if cmd == 'record-release':
                    if self.native_recording.retention is None:
                        raise ValueError('Native retention event release requires an admitted retention profile')
                    status = self.native_recording.request_retention(
                        RetentionRequest('release', event, self.tick))
                    return {'status': 'RELEASED', 'event': event, 'retention': status}
                accepted = False
                protected = False
                if self.native_recording.retention is not None:
                    self.native_recording.request_retention(
                        RetentionRequest('trigger', event, self.tick, event))
                    protected = True
                for session in (self.native_recording,
                                *(item[0] for _, item in sorted(self.record_groups.items()))):
                    try:
                        accepted = session.activate_burst(self.tick, event) or accepted
                    except (OSError, RuntimeError, ValueError):
                        self.trigger_rejections += 1
                if not accepted and not protected:
                    raise ValueError('No admitted native Burst group accepted the manual trigger')
                return {'status': 'BURST_ACCEPTED' if accepted else 'PROTECTED', 'event': event,
                        'burst': 'ACCEPTED' if accepted else 'NOT_ADMITTED',
                        'retention': 'PROTECTED' if protected else 'NOT_ADMITTED'}
            if not self.writer or not self.writer.retention:
                raise ValueError('No admitted hybrid recording session')
            event = args['event']
            if not isinstance(event, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', event):
                raise ValueError('Invalid retention event identity')
            self.flush_recording()
            operation = 'trigger' if cmd == 'record-trigger' else 'release'
            self.writer.request_retention(RetentionRequest(operation, event, self.tick))
            return {'status': 'QUEUED', 'event': event}
        if cmd == "record-status":
            eng._check("read", "recording")
            if self.native_recording:
                for session in self._active_recordings():
                    session.publish_ready()
                primary = self.native_recording
                group_status = {group: session.stats()
                                for group, (session, _, _) in self.record_groups.items()}
                failed_groups = {group: status for group, status in group_status.items()
                                 if status["transport_failed"] or status["lost"]}
                failed = (primary.event_exhausted or primary.event_errors or
                          (primary.can and primary.can.failed()) or bool(failed_groups))
                trigger_sessions = (primary, *(session for session, _, _ in self.record_groups.values()))
                trigger_requests = [request for session in trigger_sessions
                                    for request in session.trigger_requests]
                return {"status": "INCOMPLETE" if failed else "OPEN",
                        "backend": "native",
                        "session_id": str(primary.session_id),
                        "groups": group_status,
                        "failed_groups": failed_groups,
                        "triggers": {"accepted_bursts": len(trigger_requests),
                                     "rejected_rules": self.trigger_rejections,
                                     "rules": [rule.identity for rule in self.trigger_rules]},
                        "committed_segments": self.native_recording.segments.next_sequence,
                        "retained_segments": len(self.native_recording.segments.committed),
                        **self.native_recording.stats()}
            if self.writer:
                report = {"status": "INCOMPLETE" if self.writer.failure else "OPEN",
                          "committed_segments": self.writer.segments, "logging": self.logging_report()}
                if self.writer.retention:
                    report["retention"] = self.writer.retention.status.copy()
                    report["last_retention_operation"] = self.writer.retention.last_operation
                return report
            return self.closed_recording or {"status": "IDLE"}
        if cmd == "status":
            return eng.status()
        if cmd == "catalog":
            return eng.catalog_search(args.get("filter", ""), parameters_only=args.get("parameters_only", False))
        if cmd == "history":
            return eng.history()
        if cmd == "can-frame":
            eng._check("record", "capture")
            payload = bytes.fromhex(args["payload"])
            bus, identifier, dlc, flags = (args[key] for key in ("bus", "id", "dlc", "flags"))
            lengths = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)
            if (any(type(v) is not int for v in (bus, identifier, dlc, flags)) or
                    not 0 <= bus < 4 or not 0 <= dlc < 16 or not 0 <= flags < 32 or
                    not 0 <= identifier <= (0x1fffffff if flags & 1 else 0x7ff) or
                    len(payload) != lengths[dlc] or (len(payload) > 8 or flags & 24) and not flags & 4):
                raise ValueError("invalid virtual CAN frame")
            self.seq += 1
            self.bank.send(f"16 {bus} {self.seq} 0 {self.tick} {self.tick} 1 {self.boot} "
                           f"{payload.hex() or '-'} {identifier} {dlc} {len(payload)} {flags}")
            answer = self.bank.reply().split()
            if len(answer) != 2 or answer[0] != "rx":
                raise RuntimeError("native raw CAN ingress rejected")
            if self.native_recording:
                self.native_recording.sample_core(self.tick)
            return int(answer[1])
        if cmd == "frame":
            if self.stimulation is not None:
                frame = CanFrame(0x321, bytes.fromhex("0204000000000000"), 8)
                outcome, _ = self.receive_can(0, frame, self.tick, self.tick)
                if outcome != 0:
                    raise RuntimeError("native frame rejected")
                return self.seq
            self._select_stimulation()
            self.select_measurement_exports()
            self.seq += 1
            self.bank.send(f"1 0 {self.seq} 0 {self.tick} {self.tick} 1 {self.boot} 0204000000000000")
            if self.bank.reply() != "rx 0":
                raise RuntimeError("native frame rejected")
            self._drain_committed()
            return self.seq
        if cmd == "measure":
            values, drops = self.acquisition.drain(self.subscription, self.source, now_ns=self.tick)
            return {"samples": [(t, unpack("<d", bits.to_bytes(8, "little"))[0])
                                for t, bits in values], "dropped": drops}
        if cmd in {"active-cell", "operating-point"}:
            source = self.diagnostic if cmd == "active-cell" else self.operating_point
            values, drops = self.acquisition.drain(self.subscription, source, now_ns=self.tick)
            return {"samples": values, "dropped": drops, "native_trace_drops": self.trace_losses}
        if cmd == "parameter":
            catalog = eng.catalog(parameters_only=True)
            if not any(row["object_id"] == args["object"] for row in catalog["objects"]):
                raise ValueError("unknown calibration object")
            return self.service.active.read(args["object"])
        tx = UUID(args["tx"])
        now = args.get("time_ns", self.tick)
        if cmd == 'calibration-patch':
            return eng.stage_patch(tx, args['base'], args['edits'], now, expected=args.get('expected'))
        if cmd == "cell":
            return str(eng.stage_cell(tx, args["base"], args["object"], args["coordinates"],
                                      args["value"], now, operation=args.get("operation", "set")))
        if cmd == "scalar":
            return str(eng.stage_scalar(tx, args["base"], args["object"], args["value"], now))
        if cmd == "calibration-rollback":
            return str(eng.stage_rollback(tx, args["revision"], now))
        if cmd == "compare":
            return eng.compare(eng._own(tx, "read").target)
        if cmd == "outcome":
            return eng.outcome(tx)
        if cmd in {"validate", "prepare", "activate", "abort", "calibration-reconcile"}:
            eng._own(tx, "activate" if cmd == "calibration-reconcile" else cmd)
            status = eng.outcome(tx)
            if (cmd, status) in {('prepare', 'PREPARED'), ('prepare', 'APPLIED'), ('activate', 'APPLIED'), ('abort', 'ABORTED')}:
                return status
            if cmd == "activate" and self.native_recording:
                target = eng._own(tx, "activate").target
                for session in self._active_recordings():
                    session.reserve_activation(target)
                for session in self._active_recordings():
                    session.add_dataset(target)
            if cmd == "activate":
                self.apply_calibration_boundary(eng, tx, now)
            elif cmd == 'calibration-reconcile':
                if self.native_recording:
                    raise ValueError('Stop experimental native recording before local reconciliation')
                self.apply_calibration_boundary(eng, tx, now, reconcile=True)
            else:
                getattr(eng, cmd)(tx, now)
            return eng.outcome(tx)
        raise ValueError("unknown engineering command")


def realtime_requests(host):
    """Keep clock and command dispatch on the existing Engineering owner strand."""
    origin = monotonic_ns()
    pending = bytearray()
    fd = sys.stdin.fileno()
    while True:
        deadline = None
        if session := host.native_recording:
            deadline = session.core.next_ns
            for group in host._active_recordings():
                if group.period_ns:
                    deadline = min(deadline, group.next_sample_ns)
        if host.logging_capture is not None:
            candidates = (deadline, host.next_core_ns, host.logging_capture.deadline)
            deadline = min(value for value in candidates if value is not None)
        timeout = None if deadline is None else max(0, deadline - (monotonic_ns() - origin)) / 1e9
        ready, _, _ = select([fd], [], [], timeout)
        if ready:
            data = os.read(fd, 4096)
            if not data:
                if pending:
                    yield bytes(pending), monotonic_ns() - origin
                return
            pending.extend(data)
            while (end := pending.find(b"\n")) >= 0:
                line = bytes(pending[:end])
                del pending[:end + 1]
                yield line, monotonic_ns() - origin
                host.acquire(monotonic_ns() - origin)
            if len(pending) > 1024 * 1024:
                raise ValueError("engineering request exceeds host admission")
        else:
            host.acquire(monotonic_ns() - origin)


@contextmanager
def open_host(build, journal, boot, principal, *, editable=False, authorize=None,
              native_writer=None, native_can_writer=None, tick_step_ns=1, extra_sources=(), stimulation=False):
    """Own the native process independently of request and session sources."""
    with subprocess.Popen([build / "vclp_virtual_runtime", "--calibration-trace"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True, bufsize=1) as process:
        bank = NativeBank(process, build)
        raw = (build / "generated_virtual_bindings.dataset.json").read_bytes()
        initial = Dataset.load(bank.catalog, raw, sha256(raw).hexdigest())
        bank.send(boot)
        host = HostClient(bank, initial, boot, FileJournal(journal),
                          principal, editable=editable, authorize=authorize,
                          native_writer=native_writer.resolve(strict=True) if native_writer else None,
                          native_can_writer=native_can_writer.resolve(strict=True) if native_can_writer else None,
                          tick_step_ns=tick_step_ns, extra_sources=extra_sources, stimulation=stimulation)
        try:
            yield host
        finally:
            try:
                host.stop_recording()
                bank.send("3")
                bank.reply()
                process.stdin.close()
                if process.wait(timeout=5):
                    raise RuntimeError("native runtime exited with failure")
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=Path("build/host"))
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--editable", action="store_true", help="enable calibration for this local host operator")
    parser.add_argument("--native-writer", type=Path)
    parser.add_argument("--native-can-writer", type=Path)
    parser.add_argument("--tick-step-ns", type=int, default=1,
                        help="Virtual ECU logical time advanced by each CLI command")
    parser.add_argument("--enable-stimulation", action="store_true")
    parser.add_argument("--realtime", action="store_true", help="use the host monotonic clock")
    args = parser.parse_args()
    if not 1 <= args.tick_step_ns <= 1_000_000_000:
        parser.error("tick step must be between 1 ns and 1 s")
    model = VirtualECU(42)
    model.boot()
    boot = model.nodes[1].boot_id
    with open_host(args.build, args.journal, boot, str(os.getuid()), editable=args.editable,
                   native_writer=args.native_writer, native_can_writer=args.native_can_writer,
                   tick_step_ns=args.tick_step_ns, stimulation=args.enable_stimulation) as host:
        requests = realtime_requests(host) if args.realtime else ((line, None) for line in sys.stdin)
        for line, now in requests:
            try:
                request = json.loads(line)
                result = {"result": host.call(request["command"], request, now=now)}
            except (KeyError, TypeError, ValueError, OSError, RuntimeError) as error:
                result = {"error": str(error)}
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
