"""One compiled native application with two admitted cyclic task contexts."""
from hashlib import sha256
import fcntl
import json
import os
from pathlib import Path
from struct import unpack
from tempfile import TemporaryDirectory
from time import monotonic, sleep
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
    vclp_value_t row = {0}, input = {0};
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
    return api->publish(ctx, PROJECT_COPY, &row);
}
static const vclp_task_entry_t tasks[] = {{9, main_task}, {32, fast_task}};
static const vclp_app_desc_v1_t descriptor = {
    sizeof(vclp_app_desc_v1_t), 1, 2, {12}, 2, tasks,
    init, lifecycle, lifecycle, lifecycle
};
const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &descriptor; }
"""


class AuthoredMultiTaskTest(TestCase):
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
