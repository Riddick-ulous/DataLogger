"""Local control of a trusted Host build through its native dispatch process."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re
from select import select
from struct import pack
import subprocess
from uuid import uuid4

from core.catalog.catalog import Catalog, canonical_bytes, dbc_source_key
from core.config_compiler.runtime_bindings import SCALAR_CODES
from core.config_compiler.runtime_bindings import compile_task_bindings
from core.datasets.revision import Dataset
from engineering.common.deployment_review import read_manifest
from engineering.sysadmin.application_profile import (
    admit_resources, extra_outputs, logging_limits, output_type,
    task_profiles, validate_applications,
)
from engineering.sysadmin.calibration_profile import BANK_BYTES, MAX_PARAMETERS, parameter_words, structured_layouts
from engineering.sysadmin.operation_profile import validate_operation
from engineering.sysadmin.rx_profile import DEFAULT_RX_SIGNALS, route_frame, validate_rx_profile
from engineering.sysadmin.streaming_profile import streaming_profile
from engineering.sysadmin.task_profile import task_bindings, task_resources
from engineering.sysadmin.tx_profile import TX_NATIVE_DEPTH, admit_routes
from services.logging.plan import authored_queue_payload
from services.mdf.committed import Observation
from services.measurement.native_publications import OwnerBinding


class ProjectProcess:
    # Authored commits arrive on the project reply stream, without a separate selector.
    inline_publications = True

    def __init__(self, process, catalog, gain, boot, configuration, logging, period, deployment_id,
                 autonomous=False):
        self.process, self.catalog, self.gain = process, catalog, gain
        self.boot, self.configuration, self.logging, self.period = boot, configuration, logging, period
        self.deployment_id = deployment_id
        self.autonomous_mode = bool(autonomous)
        # Local native StoreReceiver admission is independent of deployment generation.
        self.publication_generation = 1
        self.logging_limits = logging_limits(configuration)
        extra_tasks = configuration.get('tasks', [])
        self.owner_tick_ns = configuration.get('owner_tick_ns', period)
        self.sample_time = 0
        self.parameter_bindings = [
            row for artifact in [configuration['bindings'],
                                 *(app['bindings'] for app in configuration.get('applications', [])),
                                 *(task['bindings'] for task in extra_tasks)]
            for row in artifact['bindings'] if row['parameter']
        ]
        self.bindings = [row for row in self.parameter_bindings if 'structured' in row]
        self.active_cell = configuration.get('active_cell', False)
        self.trace_bindings = {
            binding['token']: {9 + index}
            for index, artifact in enumerate([configuration, *configuration.get('applications', [])])
            for binding in artifact['bindings']['bindings'] if 'structured' in binding
        }
        for task in extra_tasks:
            for binding in task['bindings']['bindings']:
                if 'structured' in binding:
                    self.trace_bindings.setdefault(binding['token'], set()).add(task['id'])
        self.input_slots = {row['object_id']: row['token'] & 0xFFFF
                            for row in configuration['bindings']['bindings'] if row['readable']}
        self.record_outputs = {row['object_id']: row['token'] & 0xFFFF
                               for row in configuration['bindings']['bindings'] if row['writable']}
        primary = next(row['object_id'] for row in json.loads(catalog.export())['objects'] if row['name'] == 'App.Output')
        self.primary_slot = self.record_outputs[primary]
        self.application_slots = {
            row['token'] & 0xFFFF: (row['object_id'], 9 + index, app['core'])
            for index, app in enumerate(configuration.get('applications', []), 1)
            for row in app['bindings']['bindings'] if row['writable']
        }
        self.application_slots.update({
            row['token'] & 0xFFFF: (row['object_id'], task['id'], task['core'])
            for task in extra_tasks for row in task['bindings']['bindings'] if row['writable']
        })
        self.publication_depth = streaming_profile(configuration.get('streaming', {}))['publication_blocks']
        self.application_slots.update({
            slot: (identity, 9, int(configuration.get('primary_core', 0)))
            for identity, slot in self.record_outputs.items() if slot != self.primary_slot
        })
        self.record_outputs.update({identity: slot for slot, (identity, _, _) in self.application_slots.items()})
        self.capture_task_origins = {9, *(task for _, task, _ in self.application_slots.values())}
        # Scoped authored Host integration envelope: IDs 0–3 match the
        # existing reference runtime. This is independent of task count.
        self.capture_group_limit = 3
        if 'extra_rx' in configuration:
            self.record_outputs.update(self.input_slots)
        # One bounded line contains a release's scalar observations. The same
        # pipe also carries bounded Active Cell batches and control replies.
        tx_owners = {item['task'] for item in configuration.get('tx_routes', ())}
        self.reply_limit = max(8192, 256 * (len(self.record_outputs) + TX_NATIVE_DEPTH * len(tx_owners)) + 1)

    def reply(self, timeout=5):
        if not select([self.process.stdout], [], [], timeout)[0]:
            raise RuntimeError('Native project reply timed out')
        reply = self.process.stdout.readline(self.reply_limit)
        if not reply.endswith('\n'):
            raise RuntimeError('Native project reply incomplete')
        return reply.rstrip()

    def request(self, command, timeout=5):
        self.process.stdin.write(command + '\n')
        self.process.stdin.flush()
        return self.reply(timeout)

    def send(self, command):
        self.process.stdin.write(command + '\n')
        self.process.stdin.flush()

    def run_paced(self, duration_ns):
        """Run native scheduled releases on the owner's monotonic clock.

        The control channel receives one bounded summary after the run. Native
        commits flow directly to admitted Capture blocks during execution.
        """
        if type(duration_ns) is not int or duration_ns <= 0 or duration_ns > 600_000_000_000:
            raise ValueError('invalid native paced-run duration')
        result = self.request(f'paced-run {duration_ns}', timeout=duration_ns / 1e9 + 10).split()
        if len(result) != 5 or result[0] != 'paced':
            raise RuntimeError(f'Native paced execution rejected: {" ".join(result)}')
        releases, late, max_late_ns, elapsed_ns = map(int, result[1:])
        return {'releases': releases, 'deadline_misses': late,
                'max_lateness_ns': max_late_ns, 'elapsed_ns': elapsed_ns}

    def start_autonomous(self):
        if not self.autonomous_mode or self.request('autonomous-start') != 'autonomous 1':
            raise RuntimeError('Native autonomous owner start rejected')

    def autonomous_status(self):
        fields = self.request('owner-status').split()
        if len(fields) != 14 or fields[0] != 'owner':
            raise RuntimeError('Native autonomous owner status unavailable')
        (running, faulted, logical, elapsed, executed, missed, last_late, max_late,
         deadline, task, status, dropped, logical_origin) = map(int, fields[1:])
        logical_elapsed = max(0, logical - logical_origin)
        return {'running': bool(running), 'faulted': bool(faulted), 'logical_time_ns': logical,
                'logical_origin_ns': logical_origin, 'logical_elapsed_ns': logical_elapsed,
                'time_divergence_ns': logical_elapsed - elapsed,
                'elapsed_ns': elapsed, 'executed_releases': executed, 'missed_releases': missed,
                'last_lateness_ns': last_late, 'max_lateness_ns': max_late,
                'next_deadline_monotonic_ns': deadline, 'failed_task': task,
                'failed_status': status, 'dropped_control_replies': dropped}

    def autonomous_ingress_time(self):
        if not self.autonomous_mode:
            raise RuntimeError('Native owner time is available only in autonomous mode')
        fields = self.request('owner-ingress-time').split()
        if len(fields) != 2 or fields[0] != 'owner-ingress' or not fields[1].isdecimal():
            raise RuntimeError('Native owner ingress time unavailable')
        return int(fields[1])

    def autonomous_counters(self):
        if not self.autonomous_mode:
            raise RuntimeError('Native publication counters require autonomous mode')
        fields = self.request('owner-counters').split()
        if (len(fields) != 18 or fields[0] != 'owner-counters'
                or any(not item.isdecimal() for item in fields[1:])):
            raise RuntimeError('Native accepted publication counters unavailable')
        return {'accepted_commits': int(fields[1]), 'accepted_values': int(fields[2]),
                'owner_time_ns': int(fields[3]), 'monotonic_ns': int(fields[4]),
                'timing_enabled': bool(int(fields[5])),
                'dispatch_timing_count': int(fields[6]),
                'dispatch_timing_total_ns': int(fields[7]),
                'dispatch_timing_max_ns': int(fields[8]),
                'application_timing_count': int(fields[9]),
                'application_timing_total_ns': int(fields[10]),
                'application_timing_max_ns': int(fields[11]),
                'commit_timing_count': int(fields[12]),
                'commit_timing_total_ns': int(fields[13]),
                'commit_timing_max_ns': int(fields[14]),
                'capture_timing_count': int(fields[15]),
                'capture_timing_total_ns': int(fields[16]),
                'capture_timing_max_ns': int(fields[17])}

    def autonomous_output_valid(self):
        return self.request('owner-output') == 'owner-output 1'

    def core_counters(self):
        """Read counters from the native owner and fence them to this boot."""
        fields = self.request('core-counters').split()
        if len(fields) != 7 or fields[0] != 'core':
            raise RuntimeError('native System Core counters unavailable')
        boot, generation, *counts = fields[1:]
        if boot != self.boot or any(not item.isdecimal() for item in (generation, *counts)):
            raise RuntimeError('native System Core owner identity mismatch')
        expected = self.configuration.get('deployment_generation')
        if expected is not None and int(generation) != expected:
            raise RuntimeError('native System Core deployment generation mismatch')
        return {'boot': boot, 'generation': int(generation),
                'can_rx': tuple(map(int, counts))}

    def core_snapshot(self):
        """Read one bounded, versioned diagnostic snapshot on the native owner."""
        fields = self.request('core-snapshot 1').split()
        if len(fields) < 33 or fields[:2] != ['core-snapshot', '1']:
            raise RuntimeError('native System Core snapshot unavailable or unsupported')
        try:
            node, started, running, faulted = map(int, fields[2:6])
            boot = fields[6]
            generation, publication_generation, source_ns, monotonic_ns, dispatches, owner_ticks, owner_misses, failed_task, failed_status = map(
                int, fields[7:16])
            releases = tuple(map(int, fields[16:20]))
            misses = tuple(map(int, fields[20:24]))
            can_rx = tuple(map(int, fields[24:28]))
            can_rx_last_ns = tuple(map(int, fields[28:32]))
            task_count = int(fields[32])
            if not 0 <= task_count <= 12:
                raise ValueError('task identity count outside project admission')
            task_fields = fields[33:]
            if len(task_fields) != task_count * 2:
                raise ValueError('task identity count mismatch')
            tasks = tuple((int(task_fields[i]), int(task_fields[i + 1]))
                          for i in range(0, len(task_fields), 2))
        except (ValueError, IndexError) as error:
            raise RuntimeError('native System Core snapshot malformed') from error
        if (len(boot) != 32 or any(ch not in '0123456789abcdef' for ch in boot) or
                node not in (0, 1, 2) or any(value not in (0, 1) for value in (started, running, faulted)) or
                generation < 0 or publication_generation < 0 or source_ns < 0 or monotonic_ns <= 0 or
                len(releases) != 4 or len(misses) != 4 or len(can_rx) != 4 or len(can_rx_last_ns) != 4 or
                min(dispatches, owner_ticks, owner_misses, failed_task, failed_status, *releases, *misses,
                    *can_rx, *can_rx_last_ns) < 0 or
                any(not 0 <= core <= 3 or task <= 0 for task, core in tasks) or
                len({task for task, _ in tasks}) != len(tasks)):
            raise RuntimeError('native System Core snapshot failed validation')
        if boot != self.boot:
            raise RuntimeError('native System Core owner boot mismatch')
        expected = self.configuration.get('deployment_generation')
        if expected is not None and generation != expected:
            raise RuntimeError('native System Core deployment generation mismatch')
        if publication_generation != self.publication_generation:
            raise RuntimeError('native System Core publication generation mismatch')
        if any(stamp > source_ns for stamp in can_rx_last_ns):
            raise RuntimeError('native System Core counter timestamp exceeds snapshot time')
        return {'version': 1, 'node': node, 'started': bool(started), 'running': bool(running),
                'faulted': bool(faulted), 'boot': boot, 'generation': generation,
                'publication_generation': publication_generation,
                'source_time_ns': source_ns, 'monotonic_ns': monotonic_ns,
                'owner_dispatches': dispatches, 'autonomous_owner_ticks': owner_ticks,
                'owner_deadline_misses': owner_misses,
                'failed_task': failed_task, 'failed_status': failed_status,
                'core_releases': releases, 'core_misses': misses, 'can_rx': can_rx,
                'can_rx_last_ns': can_rx_last_ns, 'tasks': tasks}

    def capture_task_for(self, handles):
        selected = []
        tasks = set()
        for handle in handles:
            descriptor = self.catalog.resolve(handle)
            slot = self.record_outputs.get(descriptor['object_id'])
            if slot is None:
                raise ValueError('Native Capture selection is not an authored application output')
            if slot == self.primary_slot:
                identity, task = descriptor['object_id'], 9
            elif slot in self.application_slots:
                identity, task, _ = self.application_slots[slot]
            else:
                raise ValueError('Native Capture selection is not an authored application output')
            if identity != descriptor['object_id']:
                raise ValueError('Native Capture binding changed during admission')
            tasks.add(task)
            selected.append((slot, SCALAR_CODES[descriptor['type']['kind']]))
        if len(tasks) != 1:
            raise ValueError('Profile A Native Capture requires one actual publication origin')
        return tasks.pop(), tuple(selected)

    def capture_group_for(self, handles):
        """Resolve periodic Profile B outputs to native authored source owners."""
        selected = []
        producers = {}
        node = self.configuration.get('node', 1)
        domain = self.configuration.get('time_domain', 1)
        if type(node) is not int or not 1 <= node <= 255 or type(domain) is not int or not 1 <= domain <= 65535:
            raise ValueError('Authored recording owner identity is invalid')
        for handle in handles:
            descriptor = self.catalog.resolve(handle)
            identity = descriptor['object_id']
            slot = self.record_outputs.get(identity)
            if slot is None:
                raise ValueError('Profile B selection is not an authored application output')
            if slot == self.primary_slot:
                task, core = 9, int(self.configuration.get('primary_core', 0))
            elif slot in self.application_slots:
                owner_identity, task, core = self.application_slots[slot]
                if owner_identity != identity:
                    raise ValueError('Profile B Catalog binding changed during admission')
            else:
                raise ValueError('Profile B selection has no native task owner')
            producer = (node, core, task, domain)
            context = producers.get(producer)
            if context is None:
                context = len(producers) + 1
                producers[producer] = context
            selected.append((slot, SCALAR_CODES[descriptor['type']['kind']], task, context))

        if not selected:
            raise ValueError('Profile B selection is empty')
        owner = self.core_counters()
        contexts = [
            # ProjectRunner's StoreReceiver admits generation 1 for the
            # current ProjectRuntime. Keep the separately reported device
            # deployment generation out of this native publication fence.
            {'id': context, 'boot': self.boot, 'generation': 1,
             'deployment_generation': owner['generation'], 'node': producer[0],
             'core': producer[1], 'task': producer[2], 'domain': producer[3], 'epoch': 0}
            for producer, context in sorted(producers.items(), key=lambda item: item[1])
        ]
        return tuple(selected), tuple(contexts)

    def capture_logging_group_for(self, handles, selections):
        """Resolve recorded values and their Catalog-declared Boolean gates."""
        output_ids = [self.catalog.resolve(handle)['object_id'] for handle in handles]
        by_id = {item['object_id']: item for item in selections}
        condition_ids = tuple(dict.fromkeys(item['condition'] for item in selections
                                            if item.get('condition') is not None))
        all_ids = tuple(dict.fromkeys((*output_ids, *condition_ids)))
        selected_all, contexts = self.capture_group_for(tuple(self.catalog.handle(identity)
                                                              for identity in all_ids))
        slot_identity = {self.record_outputs[identity]: identity for identity in all_ids}
        selected_by_id = {slot_identity[slot]: (slot, scalar_type, task, context)
                          for slot, scalar_type, task, context in selected_all}
        condition_bindings = []
        condition_indexes = {}
        for identity in condition_ids:
            slot, scalar_type, task, context = selected_by_id[identity]
            if scalar_type != 11:
                raise ValueError('Native Logging condition is not Boolean')
            condition_indexes[identity] = len(condition_bindings)
            condition_bindings.append((slot, scalar_type, context))

        resolved = []
        context_by_id = {entry['id']: entry for entry in contexts}
        for identity in output_ids:
            slot, scalar_type, task, context = selected_by_id[identity]
            condition_id = by_id[identity].get('condition')
            condition_index = 0xFFFFFFFF
            if condition_id is not None:
                condition = selected_by_id[condition_id]
                if context_by_id[context] != context_by_id[condition[3]]:
                    raise ValueError('Native Logging condition must share its value producer context')
                condition_index = condition_indexes[condition_id]
            resolved.append((slot, scalar_type, task, context, condition_index))
        return tuple(resolved), contexts, tuple(condition_bindings)

    def capture_core_for(self, task):
        if task == 9:
            core = int(self.configuration.get('primary_core', 0))
        else:
            core = next(core for _, candidate, core in self.application_slots.values() if candidate == task)
        if not 0 <= core <= 3:
            raise ValueError('Native task core is outside the admitted logical-core range')
        return core

    def task_period_ns(self, task):
        if task == 9:
            return self.period
        for index, app in enumerate(self.configuration.get('applications', []), 1):
            if task == 9 + index:
                return app['period_ns']
        for declaration in self.configuration.get('tasks', []):
            if declaration['id'] == task:
                return declaration['period_ns']
        raise ValueError('Native recording producer has no admitted task period')

    def capture_start(self, task, path, selected, revision, block_count):
        if len(selected) == 0 or not 1 <= block_count <= 64:
            raise ValueError('Native Capture resource admission rejected')
        selection = ' '.join(f'{slot} {kind}' for slot, kind in selected)
        # A maximum admitted selection can contain 32,768 slots. Keep this
        # bounded control operation separate from the shorter status timeout.
        result = self.request(f'capture-start {task} {path.resolve().as_posix().encode().hex()} '
                              f'{block_count} {revision} {len(selected)} {selection}', timeout=15)
        fields = result.split()
        if fields[:2] != ['capture', '1'] or len(fields) not in (2, 4):
            raise RuntimeError(f'Native Capture start rejected: {result}')
        if len(fields) == 4:
            return {'start_owner_time_ns': int(fields[2]), 'start_monotonic_ns': int(fields[3])}
        return {}

    def capture_status(self, task, stop=False):
        result = self.capture_status_details(task, stop=stop)
        return result['accepted'], result['lost'], result['high_water'], result['pool_bytes']

    def capture_status_details(self, task, stop=False):
        fields = self.request(f'capture-{"stop" if stop else "status"} {task}').split()
        if fields[0:1] != ['capture'] or len(fields) not in (7, 9):
            raise RuntimeError('Native Capture status unavailable')
        accepted, lost, high_water, pool_bytes, drained, failed = map(int, fields[1:7])
        result = {'accepted': accepted, 'lost': lost, 'high_water': high_water,
                  'pool_bytes': pool_bytes, 'drained': bool(drained), 'failed': bool(failed)}
        if len(fields) == 9:
            result.update(stop_owner_time_ns=int(fields[7]), stop_monotonic_ns=int(fields[8]))
        return result

    def capture_group_start(self, group, path, interval, phase, fifo_bytes, block_count,
                            selected, contexts, logging_selections=None, condition_bindings=(),
                            burst_interval_ns=None, burst_duration_ns=None):
        if (type(group) is not int or not 0 <= group <= 3 or type(interval) is not int or
                interval < 0 or type(phase) is not int or
                (interval and not 0 <= phase < interval) or (not interval and phase) or
                type(block_count) is not int or not 1 <= block_count <= 64):
            raise ValueError('Native Profile B resource admission rejected')
        context_by_id = {entry['id']: entry for entry in contexts}
        if len(context_by_id) != len(contexts) or not selected:
            raise ValueError('Native Profile B source context admission rejected')
        mode_codes = {'periodic': 0, 'source_event': 1, 'change': 2, 'delta': 3}
        specs = {item['object_id']: item for item in (logging_selections or ())}
        if len(specs) != len(logging_selections or ()):
            raise ValueError('Duplicate native Logging Table binding')
        slot_objects = {slot: identity for identity, slot in self.record_outputs.items()}
        burst_profiles = {(item.get('burst_interval_ns', 0), item.get('burst_duration_ns', 0))
                          for item in (logging_selections or ())}
        if len(burst_profiles) > 1:
            raise ValueError('Native acquisition group has inconsistent burst reservation')
        burst_interval, burst_duration = next(iter(burst_profiles), (0, 0))
        if burst_interval_ns is not None or burst_duration_ns is not None:
            burst_interval = 0 if burst_interval_ns is None else burst_interval_ns
            burst_duration = 0 if burst_duration_ns is None else burst_duration_ns
        if (type(burst_interval) is not int or type(burst_duration) is not int or
                bool(burst_interval) != bool(burst_duration) or
                burst_interval and (not interval or burst_interval >= interval or
                                    burst_duration < burst_interval or burst_duration > 60_000_000_000)):
            raise ValueError('Invalid native burst reservation')
        selection = []
        for binding in selected:
            if len(binding) == 4:
                slot, scalar_type, task, context = binding
                condition_index = 0xFFFFFFFF
            elif len(binding) == 5:
                slot, scalar_type, task, context, condition_index = binding
            else:
                raise ValueError('Invalid native Profile B selected binding')
            source = context_by_id.get(context)
            if (source is None or source['task'] != task or type(slot) is not int or
                    not 0 <= slot <= 65535 or type(scalar_type) is not int or not 1 <= scalar_type <= 12):
                raise ValueError('Native Profile B binding does not match its producer context')
            identity = slot_objects.get(slot)
            spec = specs.get(identity, {'mode': 'periodic', 'interval_ns': interval,
                                        'delta': 0, 'hysteresis': 0})
            mode = mode_codes.get(spec['mode'])
            event_interval = spec['interval_ns']
            if (mode is None or type(event_interval) is not int or event_interval <= 0 or
                    mode == 0 and not interval or mode != 0 and interval or
                    mode != 3 and (spec.get('delta', 0) or spec.get('hysteresis', 0))):
                raise ValueError('Invalid native Logging Table group semantics')
            if scalar_type in (9, 10):
                delta_bits = int.from_bytes(pack('<d', float(spec.get('delta', 0))), 'little')
                hysteresis_bits = int.from_bytes(pack('<d', float(spec.get('hysteresis', 0))), 'little')
            else:
                delta_bits = spec.get('delta', 0)
                hysteresis_bits = spec.get('hysteresis', 0)
            selection.extend((str(slot), str(scalar_type), str(task), str(context), str(mode),
                              str(event_interval if mode else 0), str(delta_bits), str(hysteresis_bits),
                              str(condition_index)))
        condition_fields = []
        for slot, scalar_type, context in condition_bindings:
            if (type(slot) is not int or not 0 <= slot <= 65535 or scalar_type != 11 or
                    context not in context_by_id):
                raise ValueError('Invalid native Boolean condition binding')
            condition_fields.extend((str(slot), str(scalar_type), str(context)))
        command = (f'capture-group-start {group} {path.resolve().as_posix().encode().hex()} '
                   f'{interval} {phase} {fifo_bytes} {block_count} {len(selected)} '
                   f'{len(condition_bindings)} {burst_interval} {burst_duration} ' +
                   ' '.join((*selection, *condition_fields)))
        if self.request(command) != 'capture-group 1':
            raise RuntimeError('Native Profile B group start rejected')

    def capture_group_burst(self, group):
        if type(group) is not int or not 0 <= group <= 3:
            raise ValueError('Invalid native capture group')
        fields = self.request(f'capture-group-burst {group}').split()
        if (len(fields) != 3 or fields[:2] != ['capture-group-burst', '1'] or
                not fields[2].isdecimal()):
            raise RuntimeError('Native capture group burst rejected')
        self.last_burst_activation_monotonic_ns = int(fields[2])
        return True

    def capture_group_sample(self, group, time):
        if self.autonomous_mode:
            raise RuntimeError('Profile B sampling is owned by the autonomous native clock')
        result = self.request(f'capture-group-sample {group} {time}').split()
        if len(result) != 2 or result[0] != 'sampled':
            raise RuntimeError('Native Profile B sample status unavailable')
        return int(result[1])

    def capture_group_status(self, group, *, stop=False):
        command = 'capture-group-stop' if stop else 'capture-group-status'
        fields = self.request(f'{command} {group}').split()
        if len(fields) not in (8, 9, 10, 16, 18, 19, 20) or fields[0] != 'capture-group':
            raise RuntimeError('Native Profile B group status unavailable')
        active, failed, drained, accepted, lost, high_water, pool_bytes = map(int, fields[1:8])
        result = {'active': bool(active), 'failed': bool(failed), 'drained': bool(drained),
                'accepted': accepted, 'lost': lost,
                'high_water': high_water, 'pool_bytes': pool_bytes}
        if len(fields) in (9, 19):
            result['event_suppressed'] = int(fields[-1])
        elif len(fields) in (10, 20):
            result['event_suppressed'] = int(fields[-2])
            result['conditional_suppressed'] = int(fields[-1])
        if len(fields) == 16:
            interval, scheduled, missed, unavailable, last_capture, last_late, max_late, last_actual = map(int, fields[8:])
            result.update(interval_ns=interval, scheduled=scheduled, missed=missed,
                          unavailable=unavailable, last_capture_ns=last_capture,
                          last_lateness_ns=last_late, max_lateness_ns=max_late,
                          last_capture_monotonic_ns=last_actual)
        elif len(fields) in (18, 19, 20):
            periodic_fields = fields[8:-2] if len(fields) == 20 else (fields[8:-1] if len(fields) == 19 else fields[8:])
            interval, scheduled, missed, unavailable, last_capture, last_late, max_late, last_actual, fresh, distinct = map(int, periodic_fields)
            result.update(interval_ns=interval, scheduled=scheduled, missed=missed,
                          unavailable=unavailable, last_capture_ns=last_capture,
                          last_lateness_ns=last_late, max_lateness_ns=max_late,
                          last_capture_monotonic_ns=last_actual,
                          fresh_values=fresh, distinct_source_commits=distinct)
        return result

    def capture_group_revision(self, group, digest):
        if self.request(f'capture-group-revision {group} {digest}') != 'capture-group 1':
            raise RuntimeError('Native Profile B Dataset revision rejected')

    def publication_bindings(self, slots, *, enforce_producer_limit=True):
        """Build slot fences from admitted Catalog bindings, never deployment identity."""
        slots = set(slots)
        if not slots or (enforce_producer_limit and len(slots) > 256):
            raise ValueError('Native publication selection exceeds admitted union')
        descriptors = {row['object_id']: row for row in json.loads(self.catalog.export())['objects']}
        bindings = {}
        for object_id, slot in self.record_outputs.items():
            if slot not in slots:
                continue
            descriptor = descriptors.get(object_id)
            if descriptor is None:
                raise ValueError('Native publication binding is absent from the Catalog')
            scalar_type = SCALAR_CODES[descriptor['type']['kind']]
            if slot == self.primary_slot:
                task, core = 9, int(self.configuration.get('primary_core', 0))
            else:
                try:
                    _, task, core = self.application_slots[slot]
                except KeyError as error:
                    raise ValueError('Native publication output has no admitted task owner') from error
            bindings[slot] = OwnerBinding(scalar_type, 1, core, task, 1, 1)
        if set(bindings) != set(slots):
            raise ValueError('Native publication selection is not an authored output set')
        by_producer = {}
        for binding in bindings.values():
            producer = (binding.node, binding.core, binding.task)
            by_producer[producer] = by_producer.get(producer, 0) + 1
        if enforce_producer_limit and any(count > 64 for count in by_producer.values()):
            raise ValueError('Native publication selection exceeds the 64-output producer limit')
        return bindings

    def publication_source_bindings(self):
        """Catalog/task ownership used to validate queued blocks across selection changes."""
        return self.publication_bindings({self.primary_slot, *self.application_slots},
                                         enforce_producer_limit=False)

    def publication_start(self, receiver):
        bindings = receiver.bindings
        selection = ' '.join(f'{slot} {binding.scalar_type}' for slot, binding in sorted(bindings.items()))
        path = receiver.path.resolve().as_posix().encode().hex()
        result = self.request(f'publication-start {path} {self.publication_depth} {len(bindings)} {selection}')
        if result != 'publication 1':
            raise RuntimeError(f'Native publication transport start rejected: {result}')

    def publication_select(self, receiver):
        bindings = receiver.bindings
        selection = ' '.join(f'{slot} {binding.scalar_type}' for slot, binding in sorted(bindings.items()))
        result = self.request(f'publication-select {len(bindings)} {selection}')
        if result != 'publication 1':
            raise RuntimeError(f'Native publication selection rejected: {result}')

    def publication_status(self):
        fields = self.request('publication-status').split()
        if len(fields) != 9 or fields[0] != 'publication':
            raise RuntimeError('Native publication status unavailable')
        active, failed, accepted, lost, occupancy, depth, peak, capacity = map(int, fields[1:])
        return {'active': bool(active), 'failed': bool(failed), 'accepted': accepted, 'lost': lost,
                'occupancy': occupancy, 'depth': depth, 'high_water': peak, 'capacity_bytes': capacity}

    def publication_stop(self):
        result = self.request('publication-stop')
        if result != 'publication 1':
            raise RuntimeError('Native publication transport stop failed')

    def frame(self, payload):
        if not isinstance(payload, bytes) or len(payload) != 8:
            raise ValueError('Host project expects eight CAN payload bytes')
        result = self.request('frame ' + payload.hex())
        if not result.startswith('data '):
            raise ValueError(result)
        return Observation.from_native_line(result[5:])

    def sample(self, bus, identifier, payload, flags=0):
        wire_flags = f'{flags} ' if 'rx_profile' in self.configuration else ''
        result = self.request(f'sample {bus} {identifier} {wire_flags}{payload.hex() if payload is not None else "-"}')
        previous = self.sample_time
        kind, _, payload = result.partition(' ')
        first, *records = payload.split('|')
        if kind == 'data':
            output = Observation.from_native_line(first)
            self.sample_time = output.dispatch_ns
        elif kind == 'delta' and self.configuration.get('tasks'):
            output = None
            self.sample_time = int(first)
        else:
            raise RuntimeError('Native project sampling rejected')
        if self.configuration.get('tasks') and self.sample_time != (
                previous + self.owner_tick_ns if previous else self.period):
            raise RuntimeError('Native task release violates the admitted cadence')
        inputs = list(map(Observation.from_native_line, records))
        inputs_seen = set()
        for row in inputs:
            if (row.slot in inputs_seen or row.boot.hex() != self.boot or row.generation != 1
                    or row.dispatch_ns != self.sample_time):
                raise RuntimeError('Native observation differs from the admitted owner')
            inputs_seen.add(row.slot)
            if row.slot in self.application_slots:
                _, task, core = self.application_slots[row.slot]
                if (row.task, row.core) != (task, core):
                    raise RuntimeError('Native application output differs from admitted task')
        expected = set(self.input_slots.values()) if output else set()
        if not expected <= inputs_seen <= expected | self.application_slots.keys():
            raise RuntimeError('Native project input snapshot differs from admitted bindings')
        return output, inputs

    def tick(self, bus, identifier, payload, flags=0):
        """Release native tasks without exporting scalar rows on the control pipe."""
        if self.autonomous_mode:
            raise RuntimeError('Manual task release is unavailable for an autonomous owner')
        if (type(bus) is not int or type(identifier) is not int or type(flags) is not int or
                not 0 <= bus < 4 or not 0 <= identifier <= 0x1fffffff or flags & ~13 or
                payload is not None and (not isinstance(payload, bytes) or len(payload) > 64)):
            raise ValueError('Invalid native authored tick input')
        encoded = payload.hex() if payload is not None else '-'
        if self.request(f'tick {bus} {identifier} {flags} {encoded}') != 'tick 0':
            raise RuntimeError('Native project task release rejected')
        previous = self.sample_time
        self.sample_time = previous + (self.owner_tick_ns if previous else self.period)
        return self.sample_time

    def lookups(self, rows):
        if not self.active_cell:
            return 0, ()
        sources = {row.task: row for row in rows if row.task}
        kind, *items = self.request('lookups').split('|')
        if kind != 'lookups' or len(items) > 5 * len(sources):
            raise RuntimeError('Native project trace admission exceeded')
        drops, traces = 0, []
        for item in items:
            task, binding, *fields = item.split(',')
            row = sources.get(int(task))
            if row is None:
                raise RuntimeError('Native project trace has no current commit')
            if not fields:
                drops += int(binding)
                continue
            ordinal, image = fields
            token, payload = int(binding), bytes.fromhex(image)
            if (row.task not in self.trace_bindings.get(token, ()) or len(payload) != 96
                    or payload[:32] != row.parameter_revision):
                raise RuntimeError('Native project trace differs from its admitted binding or revision')
            traces.append((row, token, int(ordinal), payload))
        return drops, traces

    def receive(self, bus, identifier, payload, flags, stamp):
        supplied_stamp = 0 if self.autonomous_mode else stamp
        result = self.request(f'rx {bus} {identifier} {flags} {supplied_stamp} {payload.hex() or "-"}')
        fields = result.split()
        if self.autonomous_mode and len(fields) == 3 and fields[:2] == ['rx', '0'] and fields[2].isdecimal():
            return int(fields[2])
        if result == 'rx 0':
            return stamp
        raise RuntimeError('Native project RX rejected')

    def revision(self):
        result = self.request('revision')
        if re.fullmatch(r'revision [0-9a-f]{64}', result) is None:
            raise RuntimeError('Native parameter revision unavailable')
        return result[9:]

    def _calibrate(self, command):
        if self.request(command) != 'cal 0':
            raise RuntimeError('Native project rejected calibration')

    def prepare(self, base, target):
        if not self.configuration.get('parameter_bank'):
            bits = int.from_bytes(pack('<d', target.read(self.gain)), 'little')
            self._calibrate(f'prepare {base} {target.identity} {bits}')
            return
        chunks = []
        for binding in self.parameter_bindings:
            words = parameter_words(self.catalog, target, binding)
            chunks.extend((str(len(words)), *map(str, words)))
        self._calibrate(f'prepare-bank {base} {target.identity} ' + ' '.join(chunks))

    def activate(self):
        self._calibrate('activate')

    def abort(self):
        self._calibrate('abort')


def check_project_profile(manifest):
    if (manifest.hardware != 'SN01-HOST-LOCAL' or manifest.abi not in {(1, 1), (1, 2)}
            or len(manifest.components) not in (1, 2)
            or any(target not in {'RT_A', 'RT_B'} or len(apps) != 1
                   for target, _, apps in manifest.components)
            or len({(firmware, apps) for _, firmware, apps in manifest.components}) != 1):
        raise ValueError('Expected a local Host project bundle')



@dataclass(frozen=True)
class ProjectConfiguration:
    catalog: Catalog
    dataset: Dataset
    gain: str
    descriptor: dict
    logging: dict
    period: int


def inspect_project_bundle(manifest, directory):
    """Check declared metadata from hash-verified files, without executing code."""
    check_project_profile(manifest)
    _, firmware, (descriptor,) = manifest.components[0]
    targets = {target for target, _, _ in manifest.components}
    catalog = Catalog.load((directory / manifest.catalog).read_bytes(), 1)
    dataset = Dataset.load(catalog, (directory / manifest.dataset).read_bytes(), manifest.dataset)
    descriptors = {row['name']: row for row in json.loads(catalog.export())['objects']}
    configuration = json.loads((directory / descriptor).read_bytes())
    if 'placement' in configuration:
        from engineering.sysadmin.project import portable_placement

        graph = portable_placement(configuration)
        if (configuration['placement'] != graph or targets != {'RT_A', 'RT_B'}
                or {item['node'] for item in graph['participants']} != {1, 2}):
            raise ValueError('Host placement differs from admitted bindings')
    elif len(targets) != 1:
        raise ValueError('A dual-RT Host bundle requires admitted placement')
    extra = configuration.get('extra_rx', [])
    streaming_profile(configuration.get('streaming', {}))
    limits = logging_limits(configuration)
    profile = configuration.get('rx_profile')
    limit = DEFAULT_RX_SIGNALS if profile is None else validate_rx_profile(profile)['signal_limit']
    if not isinstance(extra, list) or len(extra) >= limit:
        raise ValueError('Too many Host RX routes')
    routes = [configuration['rx_route'], *extra]
    input_names = ['CAN.Input', *(f'CAN.Input{index}' for index in range(2, len(routes) + 1))]
    artifacts = configuration.get('applications', [])
    if not isinstance(artifacts, list) or any(
            not isinstance(app, dict) or 'bindings' not in app for app in artifacts):
        raise ValueError('Invalid application binding artifacts')
    applications = [{key: value for key, value in app.items() if key != 'bindings'} for app in artifacts]
    logging = json.loads((directory / manifest.logging).read_bytes())
    resources = json.loads((directory / manifest.resources).read_bytes())
    admit_resources(resources)
    required_queue = authored_queue_payload(limits['channel_limit'], limits['rate_limit'])
    if resources['resources']['recording_queue_bytes'] < required_queue:
        raise ValueError('Authored logging exceeds its declared recording queue payload reservation')
    if not resources['tasks']:
        raise ValueError('Primary application task resource declaration required')
    task = resources['tasks'][0]
    period, core, budget = task['period_ns'], int(task['core']), task['execution_budget_ns']
    tokens = ['INPUT', *(f'INPUT_{index}' for index in range(2, len(routes) + 1))]
    primary_outputs = extra_outputs(configuration.get('outputs', []))
    if configuration.get('primary_core', core) != core or primary_outputs and 'primary_core' not in configuration:
        raise ValueError('Primary application core differs from admitted tasks')
    validate_applications(applications, period, core, tokens, primary_outputs, distributed='placement' in configuration)
    app_resources = task_profiles(core, period, budget, applications)
    expected_types = {name: 'f64' for name in [*input_names, 'App.Output', 'App.Gain']} | {
        app['output']: output_type(app)['kind'] for app in applications}
    for group in [primary_outputs, *(app.get('outputs', []) for app in applications)]:
        expected_types.update({item['name']: item['kind'] for item in group})
    additional = [row for name, row in descriptors.items() if name not in expected_types]
    owners = {'App', *(f'App{index}' for index in range(1, len(applications) + 1))}
    if (any(name not in descriptors or descriptors[name]['type']['kind'] != kind
            for name, kind in expected_types.items()) or any(
            row['kind'] not in {'parameter', 'curve', 'map'} or row['owner'] not in owners or
            row['kind'] == 'parameter' and row['type']['kind'] != 'f64' for row in additional)):
        raise ValueError('Host project requires the admitted CAN inputs, outputs and parameters')
    layouts = structured_layouts(additional)
    active_cell = configuration.get('active_cell', False)
    if type(active_cell) is not bool or active_cell and not layouts:
        raise ValueError('Invalid Active Cell admission')
    if manifest.abi != ((1, 2) if layouts else (1, 1)):
        raise ValueError('Authored calibration ABI differs from the admitted profile')
    parameters = {owner: [row['object_id'] for row in additional if row['owner'] == owner] for owner in owners}
    if any(len(group) >= MAX_PARAMETERS for group in parameters.values()):
        raise ValueError('Authored parameter count exceeds the profile')
    objects = {name: row['object_id'] for name, row in descriptors.items()}
    gain = objects['App.Gain']
    bound = dict(zip(tokens, (objects[name] for name in input_names))) | {'OUTPUT': objects['App.Output']}
    bound.update({item['token']: objects[item['name']] for item in primary_outputs})
    groups = [['OUTPUT', *(item['token'] for item in primary_outputs)]]
    for index, app in enumerate(artifacts, 1):
        bound[f'AUX_{index}'] = objects[app['output']]
        bound.update({item['token']: objects[item['name']] for item in app.get('outputs', [])})
        groups.append([f'AUX_{index}', *(item['token'] for item in app.get('outputs', []))])
    parameters['App'].insert(0, gain)
    declared = configuration.get('tasks', [])
    if not isinstance(declared, list) or any(not isinstance(item, dict) for item in declared):
        raise ValueError('Invalid authored task artifacts')
    tasks, moved, tick = task_bindings(
        [{key: value for key, value in item.items() if key not in {'bindings', 'core'}} for item in declared],
        catalog=catalog, signals=bound, inputs=tokens, applications=applications, outputs=groups,
        parameters=parameters, layouts=layouts, resources=app_resources)
    if (tasks != declared or configuration.get('owner_tick_ns', period) != tick
            or resources['tasks'] != app_resources + task_resources(tasks)):
        raise ValueError('Task artifacts and admitted resources disagree')
    if tasks and (resources['resources']['stack_bytes'] < 4096 * (len(app_resources) + len(tasks))
                  or resources['resources']['calibration_bank_bytes'] < BANK_BYTES * len(tasks)):
        raise ValueError('Authored task contexts exceed declared resource reservation')
    for index, app in enumerate(artifacts, 1):
        output = objects[app['output']]
        extras = app.get('outputs', [])
        keys = parameters[f'App{index}']
        expected = compile_task_bindings(catalog, 1, index + 1, f'App{index}',
                                         inputs=[bound[key] for key in app['inputs']], outputs=[output, *(objects[item['name']] for item in extras if item['token'] not in moved)],
                                         parameters=keys, structured={key: layouts[key] for key in keys if key in layouts})
        if canonical_bytes(app['bindings']) != expected:
            raise ValueError('Application bindings differ from the admitted Catalog')
        bound[f'AUX_{index}'] = output
        bound.update({item['token']: objects[item['name']] for item in extras})
    keys = parameters['App']
    bindings = compile_task_bindings(catalog, 1, 1, 'App', inputs=[objects[name] for name in input_names],
                                     outputs=[objects['App.Output'], *(objects[item['name']] for item in primary_outputs if item['token'] not in moved)], parameters=keys,
                                     structured={key: layouts[key] for key in keys if key in layouts})
    tx_routes = configuration.get('tx_routes', [])
    tx_tasks = {index + 9: (int(item['core']), item['period_ns']) for index, item in enumerate(app_resources)}
    tx_tasks.update({item['id']: (item['core'], item['period_ns']) for item in tasks})
    if 'placement' in configuration:
        from engineering.sysadmin.project import peer_groups

        expected_groups = peer_groups(configuration['placement'], {task: interval for task, (_, interval) in tx_tasks.items()})
        # Older trusted split descriptors carried only a single co-release group.
        if (configuration.get('peer_groups', expected_groups) != expected_groups
                or 'peer_groups' not in configuration and len(expected_groups) != 1):
            raise ValueError('Split Host peer groups differ from the admitted bindings')

    if (configuration['can_tx'] is not bool(tx_routes)
            or tx_routes and 'placement' not in configuration
            or admit_routes(tx_routes, tx_tasks) != resources['resources'].get('can_bits_per_second', 0)):
        raise ValueError('Authored CAN TX differs from the admitted Host profile')
    if (configuration['schema'] != 1 or configuration['firmware'] != 'sha256:' + firmware
            or canonical_bytes(configuration['bindings']) != bindings
            or task['id'] != 'App' or ('RT_A' if int(task['core']) < 2 else 'RT_B') not in targets
            or not 1_000 <= period <= 10_000_000_000):
        raise ValueError('Host project descriptor does not match the admitted profile')
    sources = set()
    for name, route in zip(input_names, routes):
        definition = {key: value for key, value in route.items() if key not in {'status', 'draft_sha256'}}
        if (route['role'] != 'RX' or type(route['bus']) is not int or not 0 <= route['bus'] < 4
                or route['draft_sha256'] != sha256(canonical_bytes(definition)).hexdigest()):
            raise ValueError('Host project CAN route is outside its admitted profile')
        mux_role = route['field']['role']
        mux = int(mux_role[1:]) if mux_role else None
        frame = route_frame(route)
        expected_source = dbc_source_key(str(route['bus']), frame.extended, frame.identifier,
                                         route['message'], route['signal'], mux)
        if (route['source_key'] != expected_source or descriptors[name]['source_key'] != expected_source
                or expected_source in sources):
            raise ValueError('Host project CAN route differs from its Catalog source')
        sources.add(expected_source)
    exports = {item['object_id']: item['token'] & 0xFFFF
               for group in [configuration, *artifacts, *tasks] for item in group['bindings']['bindings']
               if item['writable']}
    validate_operation(configuration.get('operation', {}), catalog, exports, active_cell=active_cell)
    return ProjectConfiguration(catalog, dataset, gain, configuration, logging, period)


def verify_local_project(manifest_path):
    """Verify every referenced component of an explicitly selected local bundle."""
    manifest_path = Path(manifest_path).resolve()
    _, manifest = read_manifest(manifest_path)
    check_project_profile(manifest)
    directory = manifest_path.parent
    _, firmware, _ = manifest.components[0]
    executable = directory / 'project-host'
    components = {digest: digest for digest in (*manifest.references(), manifest.catalog)}
    components[executable.name] = firmware
    for name, digest in components.items():
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Host project component unavailable: {name}')
        with path.open('rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError(f'Host project component failed verification: {name}')
    return manifest, inspect_project_bundle(manifest, directory), executable


@contextmanager
def open_local_project(manifest_path, startup=None, *, autonomous=False, startup_rx=None):
    """Run an explicitly selected local build. Callers must trust its source."""
    manifest, project, executable = verify_local_project(manifest_path)
    directory = executable.parent
    if project.descriptor.get('can_tx'):
        raise ValueError('Native CAN TX requires explicit trusted split SIL execution')
    active = startup(manifest, project.catalog, project.dataset, project.descriptor) if startup else project.dataset
    deferred = project.descriptor.get('deferred_start') is True
    if active.identity != project.dataset.identity and not deferred:
        raise ValueError('Bundle lacks native startup calibration support')
    boot = uuid4().hex
    mode = ('--autonomous-load' if deferred else '--autonomous-stream') if autonomous else ('--load' if deferred else '--stream')
    with subprocess.Popen([executable, mode, boot], cwd=directory, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        runtime = ProjectProcess(process, project.catalog, project.gain, boot,
                                 project.descriptor, project.logging, project.period, manifest.identity,
                                 autonomous=autonomous)
        try:
            if runtime.reply() != ('loaded' if deferred else 'ready') or runtime.revision() != project.dataset.identity:
                raise RuntimeError('Native Host project startup verification failed')
            if active.identity != project.dataset.identity:
                runtime.prepare(project.dataset.identity, active)
                runtime.activate()
            if runtime.revision() != active.identity or deferred and runtime.request('begin') != 'ready':
                raise RuntimeError('Native Host project working revision verification failed')
            if startup_rx is not None:
                bus, identifier, flags, payload = startup_rx
                runtime.receive(bus, identifier, payload, flags, 0)
            if autonomous:
                runtime.start_autonomous()
            yield runtime, active
            process.stdin.write('quit\n')
            process.stdin.flush()
            if process.wait(timeout=5):
                raise RuntimeError('Native Host project shutdown failed')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
