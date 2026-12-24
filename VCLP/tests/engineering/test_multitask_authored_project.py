"""One compiled native application with two admitted cyclic task contexts."""
from hashlib import sha256
import fcntl
import json
import os
from pathlib import Path
import shutil
from struct import unpack, unpack_from
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import types
from unittest import TestCase
from uuid import uuid4

from mdfreader import Mdf

from engineering.common.deployment_review import stage_bundle
from engineering.network.client import Client
from engineering.network.project_host import open_project_device
from engineering.sysadmin.project import build, create
from services.measurement.native_publications import NativePublicationReceiver
import test_local_project_device

SOURCE = r"""
#include "vclp_abi.h"
#include "project_tokens.h"
#include <string.h>

static unsigned state, fast_sequence, main_sequence;
static const vclp_api_v1_t* api;

static vclp_status_t init(vclp_ctx_t* ctx) {
    if (state) return VCLP_FAULT;
    api = vclp_get_api_v1(ctx);
    state = 100;
    return api ? VCLP_OK : VCLP_FAULT;
}
static vclp_status_t lifecycle(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_FAULT;
}
static vclp_status_t main_task(vclp_ctx_t* ctx) {
    vclp_value_t row = {0};
    double value = state, lookup;
    if (api->param_lookup(ctx, PROJECT_CURVE, .75, 0, PROJECT_LOOKUP_INSTANCE, &lookup) != VCLP_OK ||
        lookup != 2.75) return VCLP_FAULT;
    memcpy(&row.bits, &value, sizeof(value));
    row.type = 10;
    row.generation = row.quality = 1;
    row.source_ns = api->now_ns(ctx);
    row.source_seq = ++main_sequence;
    return api->publish(ctx, PROJECT_OUTPUT, &row);
}
static vclp_status_t fast_task(vclp_ctx_t* ctx) {
    vclp_value_t row = {0}, gate = {0}, input = {0};
    double gain, lookup;
    if (api->read(ctx, PROJECT_INPUT, &input) != VCLP_NOT_FOUND ||
        api->read(ctx, PROJECT_OUTPUT, &input) != VCLP_OK ||
        api->param_read(ctx, PROJECT_GAIN, &gain, sizeof(gain)) != VCLP_OK ||
        api->param_lookup(ctx, PROJECT_CURVE, .5, 0, PROJECT_LOOKUP_INSTANCE, &lookup) != VCLP_OK ||
        lookup != 2.5)
        return VCLP_FAULT;
    row.bits = ++state * (unsigned)gain;
    row.type = 5;
    row.generation = row.quality = 1;
    row.source_ns = api->now_ns(ctx);
    row.source_seq = ++fast_sequence;
    if (api->publish(ctx, PROJECT_FAST, &row) != VCLP_OK) return VCLP_FAULT;
    if (api->publish(ctx, PROJECT_COPY, &row) != VCLP_OK) return VCLP_FAULT;
#ifdef PROJECT_EVENT
    if (api->publish(ctx, PROJECT_EVENT, &row) != VCLP_OK) return VCLP_FAULT;
#endif
#ifdef PROJECT_PERIODIC
    if (api->publish(ctx, PROJECT_PERIODIC, &row) != VCLP_OK) return VCLP_FAULT;
#endif
#ifdef PROJECT_GATE
    gate.bits = fast_sequence % 3u == 0;
    gate.type = 11;
    gate.generation = 1;
    /* Exercise an authoritative but stale Boolean source. Conditional rows
       must remain distinguishable from ordinary false conditions. */
    gate.quality = fast_sequence % 2u == 0 ? 2 : 1;
    gate.source_ns = row.source_ns;
    gate.source_seq = row.source_seq;
    return api->publish(ctx, PROJECT_GATE, &gate);
#else
    (void)gate;
    return VCLP_OK;
#endif
}
static const vclp_task_entry_t tasks[] = {{9, main_task}, {32, fast_task}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 2, {12}, 2, tasks,
    init, lifecycle, lifecycle, lifecycle
};
const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &descriptor; }
"""


class AuthoredMultiTaskTest(TestCase):
    def test_native_logging_table_source_event_change_and_delta_mdf(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            project = create(root)
            (root / 'app.c').write_text(SOURCE)
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                          message='Intel', signal='Value', period_ns=40_000_000, active_cell=True,
                          log_channels=['OUTPUT'],
                          parameters=[{'token': 'CURVE', 'kind': 'curve',
                                       'initial': {'x': [0, 1], 'values': [2, 3]}}],
                          outputs=[{'token': 'FAST', 'name': 'App.Fast', 'kind': 'u32'},
                                   {'token': 'COPY', 'name': 'App.Copy', 'kind': 'u32'},
                                   {'token': 'EVENT', 'name': 'App.Event', 'kind': 'u32'},
                                   {'token': 'PERIODIC', 'name': 'App.Periodic', 'kind': 'u32'},
                                   {'token': 'GATE', 'name': 'App.Gate', 'kind': 'bool'}],
                          tasks=[{'id': 32, 'application': 0, 'period_ns': 15_000_000,
                                  'execution_budget_ns': 200_000, 'inputs': ['OUTPUT'],
                                  'outputs': ['FAST', 'COPY', 'EVENT', 'PERIODIC', 'GATE']}])
            project.write_text(json.dumps(config))
            bundle = build(project)
            writer = test_local_project_device.native_writer_path(
                'VCLP_NATIVE_PROFILE_B_WRITER', 'vclp-native-dp-b')
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000'), native_writer=writer,
                                     autonomous=True) as host:
                names = {row['name']: row['object_id']
                         for row in json.loads(host.bank.catalog.export())['objects']}
                table = {'schema': 1, 'generation': 23, 'selections': [
                    {'object_id': names['App.Fast'], 'mode': 'change', 'interval_ns': 20_000_000,
                     'condition': names['App.Gate']},
                    {'object_id': names['App.Event'], 'mode': 'change', 'interval_ns': 20_000_000},
                    {'object_id': names['App.Copy'], 'mode': 'delta', 'interval_ns': 60_000_000,
                     'delta': 2, 'hysteresis': 1},
                    {'object_id': names['App.Periodic'], 'mode': 'periodic', 'interval_ns': 40_000_000,
                     'condition': names['App.Gate'], 'burst_interval_ns': 20_000_000,
                     'burst_duration_ns': 40_000_000},
                    {'object_id': names['App.Gate'], 'mode': 'periodic', 'interval_ns': 40_000_000,
                     'burst_interval_ns': 20_000_000, 'burst_duration_ns': 40_000_000},
                    {'object_id': names['App.Output'], 'mode': 'source_event', 'interval_ns': 40_000_000},
                ]}
                reply = host.call('record-start', {'path': str(root / 'event-recording'),
                                                   'backend': 'native', 'segment_rows': 8,
                                                   'logging_table': table,
                                                   'trigger_rules': [{'id': 'gate_rise',
                                                                      'condition': names['App.Gate'],
                                                                      'mode': 'level', 'debounce_ns': 0,
                                                                      'holdoff_ns': 1_000_000_000}]})
                self.assertEqual(reply['status'], 'OPEN')
                self.assertEqual(len(host.record_groups), 3)
                gate_slot = host.bank.record_outputs[names['App.Gate']]
                self.assertIn(gate_slot, host.native_publication_slots)
                manual = host.call('record-trigger', {'event': 'operator_action'})
                self.assertEqual((manual['status'], manual['retention']),
                                 ('BURST_ACCEPTED', 'NOT_ADMITTED'))
                for _ in range(14):
                    sleep(0.015)
                    host.tick = host.process.autonomous_status()['logical_time_ns']
                    host.acquire(host.tick)
                trigger_status = host.call('record-status', {})['triggers']
                self.assertGreater(trigger_status['accepted_bursts'], 0, trigger_status)
                self.assertEqual(trigger_status['rejected_rules'], 0, trigger_status)
                from base64 import b64decode
                from services.session.transfer import transfer
                active_download = {}
                active_files = transfer(
                    root, 'session-files',
                    {'name': 'event-recording', 'identity': reply['session_id'], 'active': True},
                    active_download, active_writer=host.native_recording)
                active_child = next(item for item in active_files if item['name'].startswith('group-1/'))
                active_chunk = transfer(
                    root, 'session-read',
                    {'name': 'event-recording', 'identity': reply['session_id'],
                     'artifact': active_child['name'], 'sha256': active_child['sha256'], 'offset': 0},
                    active_download)
                self.assertEqual(b64decode(active_chunk),
                                 (root / 'event-recording' / active_child['name']).read_bytes())
                transfer(root, 'session-release', {}, active_download)
                stopped = host.call('record-stop', {})
                # The autonomous Linux Host may explicitly account an
                # acquisition or FIFO loss under concurrent service load.
                # The session must propagate that status instead of masking
                # it behind successful child writers.
                expected_status = ('INCOMPLETE' if any(group['status'] != 'COMPLETE'
                                                       for group in stopped['groups'].values())
                                   else 'COMPLETE')
                self.assertEqual(stopped['status'], expected_status, stopped)
                self.assertGreater(stopped['groups'][1]['event_rate_suppressed'], 0)
                self.assertGreater(stopped['groups'][2]['values'], 0)
            periodic_plan = json.loads((root / 'event-recording' / 'group-2' /
                                        'capture-plan.json').read_bytes())
            automatic = [event for event in periodic_plan['native_trigger_requests']
                         if event['rule'] == 'gate_rise']
            self.assertTrue(automatic, (periodic_plan, host.native_publication_fault,
                                        host.trigger_rejections, host.native_trigger_failures))
            self.assertEqual(automatic[0]['configuration_generation'], table['generation'])
            self.assertIsInstance(automatic[0]['activation_monotonic_ns'], int)
            self.assertEqual(automatic[0]['source']['boot'], host.boot)
            self.assertEqual(automatic[0]['source']['slot'], gate_slot)
            self.assertEqual(automatic[0]['source']['generation'], 1)
            self.assertEqual(automatic[0]['source']['quality'], 1)

            parent_manifest = json.loads((root / 'event-recording' / 'manifest.json').read_bytes())
            self.assertEqual([entry['group'] for entry in parent_manifest['child_groups']], [1, 2, 3])
            child_names = {entry['name'] for entry in parent_manifest['child_artifacts']}
            self.assertTrue(any(name.startswith('group-1/') for name in child_names), child_names)
            self.assertTrue(any(name.startswith('group-2/') for name in child_names), child_names)
            self.assertTrue(any(name.startswith('group-3/') for name in child_names), child_names)
            download = {}
            files = transfer(root, 'session-files',
                             {'name': 'event-recording', 'identity': reply['session_id']}, download)
            child_file = next(item for item in files if item['name'].startswith('group-1/'))
            chunk = transfer(root, 'session-read',
                             {'name': 'event-recording', 'identity': reply['session_id'],
                              'artifact': child_file['name'], 'sha256': child_file['sha256'],
                              'offset': 0}, download)
            self.assertEqual(b64decode(chunk),
                             (root / 'event-recording' / child_file['name']).read_bytes())

            outputs = {}
            for group_path, channel in ((root / 'event-recording', 'App.Fast'),
                                        (root / 'event-recording' / 'group-1', 'App.Copy'),
                                        (root / 'event-recording' / 'group-2', 'App.Periodic'),
                                        (root / 'event-recording' / 'group-2', 'App.Gate'),
                                        (root / 'event-recording' / 'group-3', 'App.Output')):
                manifest = json.loads((group_path / 'manifest.json').read_bytes())
                rows = []
                for entry in manifest['segments']:
                    data = Mdf(str(group_path / entry['name']), convert_after_read=False)
                    rows.extend(zip(data.get_channel_data(channel),
                                    data.get_channel_data(channel + '.Quality'),
                                    data.get_channel_data(channel + '.SourceNs'),
                                    data.get_channel_data(channel + '.Commit')))
                outputs[channel] = rows
            self.assertGreater(len(outputs['App.Fast']), 2)
            self.assertTrue(any(not (int(row[1]) & 1) and int(row[2]) > 0
                                for row in outputs['App.Fast']), outputs['App.Fast'])
            self.assertTrue(any(int(row[1]) & 1 for row in outputs['App.Fast']))
            self.assertTrue(all(int(row[1]) & 1 for row in outputs['App.Copy']))
            delta_values = [int(row[0]) for row in outputs['App.Copy']]
            self.assertTrue(all(right - left >= 2 for left, right in zip(delta_values, delta_values[1:])))
            self.assertGreater(len(outputs['App.Output']), 1)
            self.assertGreater(len(outputs['App.Periodic']), 0)
            self.assertTrue(any(int(row[1]) & 1 for row in outputs['App.Periodic']))
            self.assertTrue(any(not (int(row[1]) & 1) for row in outputs['App.Periodic']),
                            outputs['App.Periodic'])
            self.assertTrue(any(int(row[1]) == 2 for row in outputs['App.Gate']), outputs['App.Gate'])
            self.assertTrue(any(int(row[1]) == 1 for row in outputs['App.Gate']))
            for rows in outputs.values():
                self.assertTrue(all(int(row[2]) > 0 and int(row[3]) > 0 for row in rows))

    def test_failed_child_group_prevents_complete_parent_status(self):
        from engineering.cli.__main__ import HostClient

        class Session:
            def __init__(self, path, status):
                self.path = path
                self.status = status
                self.segments = types.SimpleNamespace(committed={})

            def close(self, **_):
                return dict(self.status)

        with TemporaryDirectory() as folder:
            root = Path(folder)
            primary = Session(root, {'status': 'COMPLETE', 'values': 2, 'lost': 0})
            child = Session(root / 'group-1', {'status': 'INCOMPLETE', 'values': 3, 'lost': 1})
            host = object.__new__(HostClient)
            host.native_recording = primary
            host.record_groups = {1: (child, 'child-token', ())}
            host.closed_groups = {}
            host.tick = 100
            host.recorder = 'parent-token'
            host.acquisition = types.SimpleNamespace(
                sessions={'parent-token': object(), 'child-token': object()},
                close=lambda token: host.acquisition.sessions.pop(token))
            result = host.stop_recording()
            self.assertEqual(result['status'], 'INCOMPLETE')
            self.assertEqual(result['groups'][1]['status'], 'INCOMPLETE')

    def test_profile_b_binary_layout_matches_existing_writer_for_every_scalar_type(self):
        compiler = shutil.which('g++')
        self.assertIsNotNone(compiler)
        root = Path(__file__).resolve().parents[2]
        source = root / 'tests/runtime/profile_b_vector.cpp'
        widths = (1, 1, 2, 2, 4, 4, 8, 8, 4, 8, 1, 4)
        with TemporaryDirectory() as folder:
            path = Path(folder)
            binary, fifo = path / 'vector', path / 'profile-b.fifo'
            subprocess.run([compiler, '-std=c++20', '-pthread', '-I', str(root),
                            '-I', str(root / 'contracts/abi'), '-I', str(root / 'sdk/include'),
                            str(source), '-o', str(binary)], check=True, capture_output=True,
                           text=True, timeout=60)
            os.mkfifo(fifo, 0o600)
            reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
            subprocess.run([str(binary), str(fifo)], check=True, timeout=10)
            payload = bytearray()
            while True:
                try:
                    chunk = os.read(reader, 4096)
                except BlockingIOError:
                    break
                if not chunk:
                    break
                payload.extend(chunk)
            os.close(reader)
        self.assertEqual(len(payload), 16 + sum(width + 50 for width in widths))
        self.assertAlmostEqual(unpack_from('<d', payload)[0], 1e-6)
        self.assertEqual(unpack_from('<Q', payload, 8)[0], 1000)
        offset = 16
        for index, width in enumerate(widths):
            self.assertEqual(int.from_bytes(payload[offset:offset + width], 'little'),
                             (0x8877665544332211 + index) & ((1 << (width * 8)) - 1))
            context, sequence, source_ns, dispatch_ns, commit, release, revision, lost, quality, local = \
                unpack_from('<IIQQQQIIBB', payload, offset + width)
            self.assertEqual((context, sequence, source_ns, dispatch_ns, commit, release,
                              revision, lost, quality, local),
                             (17, 0x11223344 + index, 0x0102030405060708 + index, 900,
                              0x3132333435363738, 0x2122232425262728, 1, 0, index % 2, 1))
            offset += width + 50

    def test_profile_b_event_modes_preserve_sparse_events_and_typed_delta_boundaries(self):
        compiler = shutil.which('g++')
        self.assertIsNotNone(compiler)
        root = Path(__file__).resolve().parents[2]
        source = root / 'tests/runtime/profile_b_event_vector.cpp'
        with TemporaryDirectory() as folder:
            path = Path(folder)
            binary = path / 'event-vector'
            change_fifo, delta_fifo = path / 'change.fifo', path / 'delta.fifo'
            subprocess.run([compiler, '-std=c++20', '-pthread', '-I', str(root),
                            '-I', str(root / 'contracts/abi'), '-I', str(root / 'sdk/include'),
                            str(source), '-o', str(binary)], check=True, capture_output=True,
                           text=True, timeout=60)
            os.mkfifo(change_fifo, 0o600)
            os.mkfifo(delta_fifo, 0o600)
            readers = [os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
                       for fifo in (change_fifo, delta_fifo)]
            subprocess.run([str(binary), str(change_fifo), str(delta_fifo)],
                           check=True, timeout=10)
            payloads = []
            for reader in readers:
                payload = bytearray()
                while True:
                    try:
                        chunk = os.read(reader, 4096)
                    except BlockingIOError:
                        break
                    if not chunk:
                        break
                    payload.extend(chunk)
                os.close(reader)
                payloads.append(payload)
        changes, deltas = payloads
        change_row_bytes = 16 + 2 * (4 + 50)
        delta_row_bytes = 16 + 2 * (8 + 50)
        self.assertEqual(len(changes), 3 * change_row_bytes)
        self.assertEqual(len(deltas), 3 * delta_row_bytes)
        self.assertEqual([changes[row * change_row_bytes + offset]
                          for row in range(3) for offset in (68, 122)], [1, 1, 1, 0, 0, 2])
        self.assertEqual([deltas[row * delta_row_bytes + offset]
                          for row in range(3) for offset in (72, 130)], [1, 1, 1, 0, 0, 1])
        self.assertEqual(unpack_from('<Q', deltas, 16)[0], (1 << 64) - 3)
        self.assertEqual(unpack_from('<Q', deltas, delta_row_bytes + 16)[0], 0)
        self.assertEqual(unpack_from('<q', deltas, 2 * delta_row_bytes + 16 + 8 + 50)[0],
                         -(1 << 63))

    def test_authored_periodic_schedule_does_not_backfill_delayed_cycles(self):
        from services.mdf.native_session import NativeSession

        class Bank:
            def __init__(self):
                self.times = []

            def capture_group_sample(self, group, time):
                self.times.append((group, time))
                return 1

        session = object.__new__(NativeSession)
        session.period_ns = 100
        session.next_sample_ns = 100
        session.missed_samples = 0
        session.last_schedule_ns = None
        session.last_capture_ns = None
        session.max_dispatch_late_ns = 0
        session.unavailable_samples = 0
        session.rejected_samples = 0
        session.authored_group = True
        session.authored_task = None
        session.group = 2
        session.bank = Bank()
        session.sample_periodic(100)
        session.sample_periodic(150)
        session.sample_periodic(450)
        self.assertEqual(session.bank.times, [(2, 100), (2, 450)])
        self.assertEqual(session.missed_samples, 2)
        self.assertEqual(session.last_schedule_ns, 400)
        self.assertEqual(session.last_capture_ns, 450)
        self.assertEqual(session.next_sample_ns, 500)
        self.assertEqual(session.max_dispatch_late_ns, 50)

    def test_authored_profile_b_uses_three_native_producers_and_independent_group_pools(self):
        """The native Profile B path captures actual task owners into separate FIFOs."""
        from struct import unpack_from
        from services.mdf.native.profile_b import compile_group

        source_text = SOURCE.replace(
            'static unsigned state, fast_sequence, main_sequence;',
            'static unsigned state, fast_sequence, main_sequence, slow_sequence;')
        source_text = source_text.replace(
            'static const vclp_task_entry_t tasks[] = {{9, main_task}, {32, fast_task}};\n',
            '''static vclp_status_t slow_task(vclp_ctx_t* ctx) {
    vclp_value_t row = {0};
    double value = 1000.0 + state;
    memcpy(&row.bits, &value, sizeof(value));
    row.type = 10;
    row.generation = row.quality = 1;
    row.source_ns = api->now_ns(ctx);
    row.source_seq = ++slow_sequence;
    return api->publish(ctx, PROJECT_SLOW, &row);
}
static const vclp_task_entry_t tasks[] = {
    {9, main_task}, {32, fast_task}, {33, slow_task}};
''')
        source_text = source_text.replace('sizeof(vclp_app_desc_v1_t), 1, 2, {12}, 2, tasks,',
                                          'sizeof(vclp_app_desc_v1_t), 1, 2, {12}, 3, tasks,')
        with TemporaryDirectory() as folder:
            root = Path(folder)
            project = create(root)
            (root / 'app.c').write_text(source_text)
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel', signal='Value',
                          active_cell=True,
                          parameters=[{'token': 'CURVE', 'kind': 'curve',
                                       'initial': {'x': [0, 1], 'values': [2, 3]}}],
                          outputs=[{'token': 'FAST', 'name': 'App.Fast', 'kind': 'u32'},
                                   {'token': 'COPY', 'name': 'App.Copy', 'kind': 'u32'},
                                   {'token': 'SLOW', 'name': 'App.Slow', 'kind': 'f64'}],
                          tasks=[{'id': 32, 'application': 0, 'period_ns': 15_000_000,
                                  'execution_budget_ns': 200_000, 'inputs': ['OUTPUT'],
                                  'outputs': ['FAST', 'COPY']},
                                 {'id': 33, 'application': 0, 'period_ns': 60_000_000,
                                  'execution_budget_ns': 200_000, 'inputs': ['OUTPUT'],
                                  'outputs': ['SLOW']}],
                          period_ns=40_000_000)
            project.write_text(json.dumps(config))
            bundle = build(project)

            def fifo_reader(path):
                os.mkfifo(path, 0o600)
                return os.open(path, os.O_RDONLY | os.O_NONBLOCK)

            def read_all(fd):
                data = bytearray()
                while True:
                    try:
                        payload = os.read(fd, 65536)
                    except BlockingIOError:
                        return bytes(data)
                    if not payload:
                        return bytes(data)
                    data.extend(payload)

            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000')) as host:
                objects = {row['name']: row['object_id']
                           for row in json.loads(host.bank.catalog.export())['objects']}
                handles = {name: host.bank.catalog.handle(objects[name])
                           for name in ('App.Output', 'App.Fast', 'App.Copy', 'App.Slow')}
                fifo_a, fifo_b, fifo_c, fifo_d = (root / name for name in
                    ('profile-a.fifo', 'profile-b1.fifo', 'profile-b2.fifo', 'profile-b-stall.fifo'))
                fd_a, fd_b, fd_c, fd_d = (fifo_reader(path) for path in (fifo_a, fifo_b, fifo_c, fifo_d))
                task, coherent = host.bank.capture_task_for((handles['App.Output'],))
                host.bank.capture_start(task, fifo_a, coherent, host.service.active.identity, 8)
                selected_b, contexts_b = host.bank.capture_group_for(
                    (handles['App.Output'], handles['App.Fast'], handles['App.Slow']))
                self.assertEqual({entry['task'] for entry in contexts_b}, {9, 32, 33})
                host.bank.capture_group_start(1, fifo_b, 10_000_000, 0, 4096, 8,
                                              selected_b, contexts_b)
                host.bank.capture_group_revision(1, host.service.active.identity)
                selected_c, contexts_c = host.bank.capture_group_for(
                    (handles['App.Copy'], handles['App.Slow']))
                host.bank.capture_group_start(2, fifo_c, 80_000_000, 5_000_000, 4096, 4,
                                              selected_c, contexts_c)
                host.bank.capture_group_revision(2, host.service.active.identity)
                outcomes = {1: [], 2: []}
                for _ in range(32):
                    host.call('frame', {})
                    for group in outcomes:
                        outcomes[group].append(host.bank.capture_group_sample(group, host.tick))
                    sleep(.001)
                status_b = host.bank.capture_group_status(1)
                status_c = host.bank.capture_group_status(2)
                self.assertGreater(status_b['accepted'], 0, (status_b, outcomes[1], selected_b, contexts_b))
                self.assertGreater(status_c['accepted'], 0)
                expected_last = {host.bank.record_outputs[objects[name]]: host.last_observed[
                    host.bank.record_outputs[objects[name]]]
                                 for name in ('App.Output', 'App.Fast', 'App.Slow')}
                self.assertLessEqual(status_b['high_water'], 8)
                self.assertLessEqual(status_c['high_water'], 4)
                self.assertNotEqual(status_b['pool_bytes'], status_c['pool_bytes'])
                self.assertEqual(host.bank.capture_group_status(1, stop=True)['active'], False)
                for _ in range(20):
                    host.call('frame', {})
                    outcomes[2].append(host.bank.capture_group_sample(2, host.tick))
                    sleep(.001)
                self.assertGreater(host.bank.capture_group_status(2)['accepted'], status_c['accepted'])
                selected_d, contexts_d = host.bank.capture_group_for((handles['App.Output'],))
                host.bank.capture_group_start(3, fifo_d, 1_000_000, 0, 4096, 2,
                                              selected_d, contexts_d)
                host.bank.capture_group_revision(3, host.service.active.identity)
                for _ in range(100):
                    host.call('frame', {})
                    host.bank.capture_group_sample(3, host.tick)
                    host.bank.capture_group_sample(2, host.tick)
                stalled = host.bank.capture_group_status(3)
                self.assertGreater(stalled['accepted'], 0)
                self.assertGreater(stalled['lost'], 0)
                self.assertLessEqual(stalled['high_water'], 2)
                healthy = host.bank.capture_group_status(2)
                self.assertGreater(healthy['accepted'], status_c['accepted'])
                os.close(fd_d)
                host.bank.capture_group_status(3, stop=True)
                deadline = monotonic() + 1
                while not host.bank.capture_group_status(3)['drained'] and monotonic() < deadline:
                    sleep(.001)
                failed = host.bank.capture_group_status(3)
                self.assertTrue(failed['drained'])
                self.assertTrue(failed['failed'])
                self.assertGreater(failed['lost'], 0)
                host.bank.capture_group_status(2, stop=True)
                while not host.bank.capture_group_status(2)['drained'] and monotonic() < deadline:
                    sleep(.001)
                self.assertTrue(host.bank.capture_group_status(2)['drained'])
                self.assertTrue(host.bank.capture_group_status(1)['drained'])
                capture_a = host.bank.capture_status(task, stop=True)[0]
                self.assertGreater(capture_a, 0)
                sleep(.02)
                raw_a, raw_b, raw_c = read_all(fd_a), read_all(fd_b), read_all(fd_c)
                os.close(fd_a)
                os.close(fd_b)
                os.close(fd_c)

                a_plan = compile_group(host.bank.catalog, (handles['App.Output'],), profile='A')
                b_plan = compile_group(host.bank.catalog,
                                       (handles['App.Output'], handles['App.Fast'], handles['App.Slow']))
                c_plan = compile_group(host.bank.catalog, (handles['App.Copy'], handles['App.Slow']))
                self.assertEqual(len(raw_a), capture_a * a_plan.record_bytes)
                self.assertEqual(len(raw_b), status_b['accepted'] * b_plan.record_bytes)
                self.assertEqual(len(raw_c), host.bank.capture_group_status(2)['accepted'] * c_plan.record_bytes)
                contexts = {entry['id']: entry['task'] for entry in contexts_b}
                b_rows = [raw_b[offset:offset + b_plan.record_bytes]
                          for offset in range(0, len(raw_b), b_plan.record_bytes)]
                self.assertTrue(b_rows)
                seen_tasks, held = set(), False
                for row in b_rows:
                    offset = 16
                    for handle in b_plan.handles:
                        descriptor = host.bank.catalog.resolve(handle)
                        width = 8 if descriptor['type']['kind'] == 'f64' else 4
                        context, sequence, source_ns, dispatch_ns, commit, release, revision, lost, quality, local = \
                            unpack_from('<IIQQQQIIBB', row, offset + width)
                        self.assertIn(context, contexts)
                        self.assertGreater(sequence, 0)
                        self.assertGreater(source_ns, 0)
                        self.assertGreater(dispatch_ns, 0)
                        self.assertGreater(commit, 0)
                        self.assertGreater(release, 0)
                        self.assertEqual(revision, 1)
                        self.assertEqual(lost, 0)
                        self.assertEqual(quality, 1)
                        seen_tasks.add(contexts[context])
                        held |= bool(local)
                        offset += width + 50
                self.assertEqual(seen_tasks, {9, 32, 33})
                self.assertTrue(held)
                self.assertIn(0, outcomes[1])  # unavailable until every selected producer has first published
                self.assertIn(1, outcomes[1])
                last_row, offset = b_rows[-1], 16
                for handle in b_plan.handles:
                    descriptor = host.bank.catalog.resolve(handle)
                    width = 8 if descriptor['type']['kind'] == 'f64' else 4
                    slot = host.bank.record_outputs[descriptor['object_id']]
                    expected = expected_last[slot]
                    self.assertEqual(int.from_bytes(last_row[offset:offset + width], 'little'), expected.bits)
                    context, sequence, source_ns = unpack_from('<IIQ', last_row, offset + width)
                    self.assertEqual((contexts[context], sequence, source_ns),
                                     (expected.task, expected.source_seq, expected.source_ns))
                    offset += width + 50

    def test_native_publication_admission_is_per_producer(self):
        from engineering.sysadmin.project_process import ProjectProcess

        class Catalog:
            @staticmethod
            def export():
                return json.dumps({'objects': [
                    {'object_id': f'output-{slot}', 'type': {'kind': 'u32'}}
                    for slot in range(1, 66)]})

        def process_with_owners(split):
            process = object.__new__(ProjectProcess)
            process.catalog = Catalog()
            process.primary_slot = 65535
            process.configuration = {'primary_core': 0}
            process.record_outputs = {f'output-{slot}': slot for slot in range(1, 66)}
            process.application_slots = {
                slot: (f'output-{slot}', 32 if not split or slot <= 32 else 33,
                       slot % 2 if split else 0)
                for slot in range(1, 66)}
            return process

        one = process_with_owners(False)
        self.assertEqual(len(one.publication_bindings(set(range(1, 65)))), 64)
        with self.assertRaisesRegex(ValueError, '64-output producer limit'):
            one.publication_bindings(set(range(1, 66)))
        distributed = process_with_owners(True)
        self.assertEqual(len(distributed.publication_bindings(set(range(1, 66)))), 65)

    def test_native_publication_bridge_preserves_additional_task_identity(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            project = create(root)
            (root / 'app.c').write_text(SOURCE)
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()), message='Intel', signal='Value',
                          active_cell=True,
                          parameters=[{'token': 'CURVE', 'kind': 'curve',
                                       'initial': {'x': [0, 1], 'values': [2, 3]}}],
                          outputs=[{'token': 'FAST', 'name': 'App.Fast', 'kind': 'u32'},
                                   {'token': 'COPY', 'name': 'App.Copy', 'kind': 'u32'}],
                          tasks=[{'id': 32, 'application': 0, 'period_ns': 15_000_000,
                                  'execution_budget_ns': 200_000, 'inputs': ['OUTPUT'],
                                  'outputs': ['FAST', 'COPY']}],
                          period_ns=40_000_000)
            project.write_text(json.dumps(config))
            bundle = build(project)
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000')) as host:
                object_id = next(row['object_id'] for row in json.loads(host.bank.catalog.export())['objects']
                                 if row['name'] == 'App.Fast')
                route = host.measurement_ids[object_id]
                copy_id = next(row['object_id'] for row in json.loads(host.bank.catalog.export())['objects']
                               if row['name'] == 'App.Copy')
                copy_route = host.measurement_ids[copy_id]
                token = host.acquisition.open('operator', expires_ns=10**12, now_ns=host.tick)
                telemetry_token = host.acquisition.open('operator', expires_ns=10**12, now_ns=host.tick)
                host.acquisition.subscribe(token, route, interval_ns=0, depth=8)
                from services.telemetry.profiles import Profiles
                telemetry = Profiles(host.acquisition, host.measurement_ids, max_streams=8, max_channels=16)
                telemetry.attach(telemetry_token, [copy_id], 0)
                host.sync_native_publications()
                fcntl.fcntl(host.native_publication_receiver.fd, fcntl.F_SETPIPE_SZ, 4096)
                capture_path = root / 'native-capture.fifo'
                os.mkfifo(capture_path, 0o600)
                capture_fd = os.open(capture_path, os.O_RDONLY | os.O_NONBLOCK)
                task, selection = host.bank.capture_task_for((host.bank.catalog.handle(object_id),))
                host.bank.capture_start(task, capture_path, selection, host.service.active.identity, 2)
                for _ in range(9):
                    host.call('frame', {})
                    sleep(.005)
                    host.acquire(host.tick)
                rows, drops = host.acquisition.drain(token, route, now_ns=host.tick)
                copies = telemetry.poll(telemetry_token, host.tick)['observations'][copy_id]['samples']
                status = host.process.publication_status()
                for _ in range(70):
                    host.call('frame', {})
                    sleep(.001)
                host.acquisition.close(token)
                host.acquisition.close(telemetry_token)
                detached_at = monotonic()
                host.sync_native_publications()
                self.assertLess(monotonic() - detached_at, .1)
                for _ in range(10):
                    host.call('frame', {})
                    sleep(.001)
                sleep(.01)
                failed_status = host.process.publication_status()
                capture_accepted, capture_lost, _, _ = host.bank.capture_status(task, stop=True)
                capture_bytes = bytearray()
                while True:
                    try:
                        payload = os.read(capture_fd, 4096)
                    except BlockingIOError:
                        break
                    if not payload:
                        break
                    capture_bytes.extend(payload)
                os.close(capture_fd)
                self.assertGreaterEqual(len(rows), 2)
                self.assertEqual(drops, 0)
                self.assertEqual(status['accepted'], len(rows))
                self.assertEqual(capture_lost, 0)
                self.assertTrue(failed_status['failed'])
                self.assertGreater(failed_status['lost'], 0)
                self.assertGreater(capture_accepted, status['accepted'])
                self.assertEqual(failed_status['active'], False)
                replacement = host.acquisition.open('operator', expires_ns=10**12, now_ns=host.tick)
                host.acquisition.subscribe(replacement, route, interval_ns=0, depth=8)
                host.sync_native_publications()
                host.call('frame', {})
                sleep(.005)
                host.acquire(host.tick)
                resumed, resumed_drops = host.acquisition.drain(replacement, route, now_ns=host.tick)
                self.assertGreater(len(resumed), 0)
                self.assertEqual(resumed_drops, 0)
                host.acquisition.close(replacement)
                host.sync_native_publications()
                self.assertEqual(len(capture_bytes), capture_accepted * 66)
                self.assertEqual(len(copies), len(rows))
                self.assertEqual({row.task for _, row in rows}, {32})
                self.assertEqual({row.type for _, row in rows}, {5})
                self.assertEqual([row.release for _, row in rows], sorted(row.release for _, row in rows))
                self.assertEqual([(row.commit, row.release) for row in copies],
                                 [(row.commit, row.release) for _, row in rows])

    def test_native_task_bindings_revisions_and_every_fast_publication(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            project = create(root)
            (root / 'app.c').write_text(SOURCE)
            config = json.loads(project.read_bytes())
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                          message='Intel', signal='Value', active_cell=True,
                          parameters=[{'token': 'CURVE', 'kind': 'curve',
                                       'initial': {'x': [0, 1], 'values': [2, 3]}}],
                          period_ns=40_000_000, log_interval_ns=40_000_000,
                          outputs=[{'token': 'FAST', 'name': 'App.Fast', 'kind': 'u32'},
                                   {'token': 'COPY', 'name': 'App.Copy', 'kind': 'u32'}],
                          tasks=[{'id': 32, 'application': 0, 'period_ns': 15_000_000,
                                  'execution_budget_ns': 200_000, 'inputs': ['OUTPUT'], 'outputs': ['FAST', 'COPY']}])
            project.write_text(json.dumps(config))
            bundle = build(project)
            plan = Path(build(project, plan_only=True)['plan']).parent
            descriptor = json.loads((plan / 'bindings.json').read_bytes())
            resources = json.loads((plan / 'resources.json').read_bytes())
            self.assertEqual(descriptor['tasks'][0]['id'], 32)
            self.assertEqual(descriptor['owner_tick_ns'], 5_000_000)
            self.assertEqual(resources['tasks'][1]['execution_budget_ns'], 200_000)
            self.assertEqual(sha256((plan / 'source.c').read_bytes()).digest(), sha256(SOURCE.encode()).digest())
            config['tasks'].append(config['tasks'][0] | {'id': 33})
            project.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, 'single-writer'):
                build(project, plan_only=True)
            config['tasks'].pop()
            config['tasks'][0]['execution_budget_ns'] = 15_000_000
            project.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, 'CPU_BUDGET_EXCEEDED'):
                build(project, plan_only=True)

            capture = root / 'recording'
            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000')) as host:
                initial = host.service.active.identity
                host.call('record-start', {'path': str(capture), 'record_lookups': True})
                while host.tick < 80_000_000:
                    host.call('frame', {})
                tx = str(uuid4())
                host.call('scalar', {'tx': tx, 'base': initial, 'object': host.bank.gain, 'value': 2})
                self.assertEqual(host.call('prepare', {'tx': tx}), 'PREPARED')
                self.assertEqual(host.call('activate', {'tx': tx}), 'APPLIED')
                tuned = host.service.active.identity
                while host.tick < 120_000_000:
                    host.call('frame', {})
                report = host.stop_recording()
                self.assertEqual(report['status'], 'COMPLETE', report)
            observed, primary, lookups = [], {}, set()
            for file in sorted(capture.glob('*.mf4')):
                data = Mdf(str(file), convert_after_read=False)
                if 'Calibration.Lookup.RecordV1' in data:
                    for raw in data.get_channel_data('Calibration.Lookup.RecordV1'):
                        revision, x, y, wx, wy, result, *cells = unpack('<32s5d6I', bytes(raw))
                        lookups.add((revision.hex(), x, y, wx, wy, result, tuple(cells)))
                if 'App.Fast' in data:
                    for field in ('SourceSeq', 'Commit', 'Release', 'SourceNs'):
                        self.assertEqual(list(data.get_channel_data(f'App.Fast.{field}')),
                                         list(data.get_channel_data(f'App.Copy.{field}')))
                    lanes = [data.get_channel_data(f'App.Fast.ParameterRevision{offset}')
                             for offset in range(0, 32, 8)]
                    for value, stamp, sequence, *words in zip(
                            data.get_channel_data('App.Fast'), data.get_channel_data('App.Fast.SourceNs'),
                            data.get_channel_data('App.Fast.SourceSeq'), *lanes):
                        observed.append((int(value), int(stamp), int(sequence),
                                         b''.join(int(word).to_bytes(8, 'big') for word in words).hex()))
                if 'App.Output' in data:
                    primary.update(zip(data.get_channel_data('App.Output.SourceNs'), data.get_channel_data('App.Output')))
            self.assertEqual(observed, [(value, stamp * 1_000_000, seq, revision)
                                       for seq, (value, stamp, revision) in enumerate(
                                           [(101, 40, initial), (102, 55, initial), (103, 70, initial),
                                            (208, 85, tuned), (210, 100, tuned), (212, 115, tuned)], 1)])
            self.assertEqual(primary, {40_000_000: 100, 80_000_000: 103, 120_000_000: 106})

            self.assertEqual(lookups, {
                (revision, x, 0, x, 0, result, (0, 1, 0, 0, 0, 1))
                for revision in (initial, tuned) for x, result in ((.5, 2.5), (.75, 2.75))
            })

            keys = {'operator': 'local-project-operator-key', 'reader': 'local-project-reader-test'}
            credentials = root / 'keys.json'
            credentials.write_text(json.dumps(keys))
            fixture = test_local_project_device.LocalProjectDeviceTest()
            with fixture.owner(root, credentials, bundle) as device, Client(device['endpoint']) as client:
                client.hello(device, keys['operator'])
                self.assertEqual(stage_bundle(client, bundle['manifest'], declare_sizes=True)['validation']['scope'],
                                 'HOST_METADATA_ONLY')
                catalog = {item['name']: item['object_id'] for item in client.call('catalog')}
                fast = catalog['App.Fast']
                client.call('subscribe', object_id=fast, depth=16)
                observed = []
                deadline = monotonic() + 4
                while len(observed) < 3 and monotonic() < deadline:
                    report = client.call('measure', object_id=fast)
                    self.assertEqual(report['dropped'], 0)
                    observed.extend(report['samples'])
                    sleep(.005)
                self.assertGreaterEqual(len(observed), 3)
                for previous, current in zip(observed, observed[1:]):
                    self.assertEqual(current['dispatch_ns'] - previous['dispatch_ns'], 15_000_000)
                    self.assertEqual(current['commit'] - previous['commit'], 1)
                    self.assertEqual(current['task'], 32)
                    self.assertEqual(current['parameter_revision'], initial)

                lookups = client.call('calibration-view', object=catalog['App.CURVE'])['lookups']
                self.assertEqual({(item['task'], item['x'], item['result'], item['revision'])
                                  for item in lookups}, {(9, .75, 2.75, initial), (32, .5, 2.5, initial)})

    def test_logical_500_microsecond_releases_and_coincident_publications(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            project = create(root)
            (root / 'app.c').write_text(SOURCE)
            config = json.loads(project.read_bytes())
            task = {'id': 32, 'application': 0, 'period_ns': 500_000,
                    'execution_budget_ns': 20_000, 'inputs': ['OUTPUT'], 'outputs': ['FAST', 'COPY']}
            config.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                          message='Intel', signal='Value',
                          period_ns=2_000_000, log_channels=['OUTPUT'],
                          parameters=[{'token': 'CURVE', 'kind': 'curve',
                                       'initial': {'x': [0, 1], 'values': [2, 3]}}],
                          outputs=[{'token': 'FAST', 'name': 'App.Fast', 'kind': 'u32'},
                                   {'token': 'COPY', 'name': 'App.Copy', 'kind': 'u32'}],
                          tasks=[task])
            project.write_text(json.dumps(config))
            bundle = build(project)
            task['period_ns'] = 550_000
            project.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, 'owner cadence'):
                build(project, plan_only=True)

            with open_project_device(bundle['manifest'], root / 'journal', lambda *_: True,
                                     bytes.fromhex('0204000000000000')) as host:
                groups = []
                for number, stamp in enumerate(range(2_000_000, 6_000_001, 500_000), 1):
                    if number > 1:
                        host.call('frame', {})
                    self.assertEqual(host.tick, stamp)
                    fast = [row for row in host.last_samples if row.task == 32]
                    self.assertEqual(len(fast), 2)
                    self.assertEqual(len({(row.commit, row.release, row.dispatch_ns) for row in fast}), 1)
                    self.assertEqual({row.bits for row in fast}, {100 + number})
                    self.assertEqual({row.source_ns for row in fast}, {stamp})
                    self.assertEqual({row.source_seq for row in fast}, {number})
                    if any(row.task == 9 for row in host.last_samples):
                        groups.append(stamp)
                self.assertEqual(groups, [2_000_000, 4_000_000, 6_000_000])
