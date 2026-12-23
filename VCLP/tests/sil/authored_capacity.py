"""MDF-001/002 capacity qualification through the local authored device."""
import argparse
from collections import Counter
import json
from pathlib import Path
import os
import resource
import subprocess
from time import monotonic_ns, process_time_ns, sleep

from core.diagnostics.profiles import logging_plan
from engineering.network.project_host import open_project_device
from engineering.sysadmin.project import build, create
from services.session.library import open_session

SECOND = 1_000_000_000
DURATION = 60 * SECOND
PROFILES = {'MDF-001': (32_768, 1), 'MDF-002': (1_024, 2_000)}
PAYLOAD = bytes((40, 0, 0, 0, 0, 0, 0, 0))

SOURCE = r'''
#include "vclp_abi.h"
#include "project_tokens.h"

static vclp_status_t lifecycle(vclp_ctx_t* ctx) {
    return vclp_get_api_v1(ctx) ? VCLP_OK : VCLP_INVALID;
}

static vclp_status_t ordinary(vclp_ctx_t* ctx) {
    static unsigned calls;
    if (calls++) return VCLP_OK;
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    vclp_value_t row = {0};
    vclp_status_t status = api->read(ctx, PROJECT_INPUT, &row);
    if (status != VCLP_OK && status != VCLP_STALE) return status;
    row.generation = 1;
    return api->publish(ctx, PROJECT_OUTPUT, &row);
}

static vclp_status_t generate(vclp_ctx_t* ctx) {
    static const uint32_t outputs[] = {OUTPUTS};
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    const uint64_t now = api->now_ns(ctx);
    vclp_value_t row = {.source_ns = now, .source_seq = (uint32_t)(now / PERIOD),
                        .type = 5, .quality = 1, .generation = 1};
    for (size_t i = 0; i < sizeof(outputs) / sizeof(*outputs); ++i) {
        row.bits = row.source_seq + i;
        const vclp_status_t status = api->publish(ctx, outputs[i], &row);
        if (status != VCLP_OK) return status;
    }
    return VCLP_OK;
}

static const vclp_task_entry_t tasks[] = {{9, ordinary}, {33, generate}};
static const vclp_app_desc_v1_t app = {
    sizeof(vclp_app_desc_v1_t), 1, 1, {93}, 2, tasks, lifecycle, lifecycle, lifecycle, lifecycle
};
const vclp_app_desc_v1_t* vclp_get_app_v1(void) { return &app; }
'''


def project(root, channels, hz):
    root.mkdir()
    path = create(root)
    cfg = json.loads(path.read_bytes())
    cfg.update(project=f'251469e9-0880-460e-b28a-{channels:012x}',
               dbc='capacity.dbc', message='Sensor', signal='Value')
    (root / cfg['dbc']).write_text('BO_ 801 Sensor: 8 ECU\n SG_ Value : 0|8@1+ (1,0) [0|255] "" ECU\n'
                                  'BO_ 802 Wide: 64 ECU\n SG_ Value : 0|8@1+ (1,0) [0|255] "" ECU\n')
    selection = [f'CAP_{index}' for index in range(channels)]
    period = SECOND // hz
    cfg.update(period_ns=20_000_000, execution_budget_ns=100_000,
               log_channels=selection, log_channel_limit=channels, log_rate_limit=channels * hz,
               outputs=[{'token': token, 'name': f'Capacity.{index}', 'kind': 'u32'}
                        for index, token in enumerate(selection)],
               tasks=[{'id': 33, 'application': 0, 'period_ns': period, 'execution_budget_ns': period//2,
                       'inputs': [], 'outputs': selection}],
               extra_rx=[{'dbc': cfg['dbc'], 'signal': 'Value', 'message': 'Sensor' if bus == 1 else 'Wide',
                          'bus': bus, 'fd': bus >= 2} for bus in (1, 2, 3)])
    path.write_text(json.dumps(cfg))
    (root / cfg['source']).write_text(SOURCE.replace('OUTPUTS', ','.join(f'PROJECT_{token}' for token in selection))
                                     .replace('PERIOD', f'{period}ULL'))
    return path


def independent_readback(path, period):
    from mdfreader import Mdf

    session = open_session(path)
    counts, ids = Counter(), set()
    core = {item['name'] for item in logging_plan(())['system_core']['periodic']}
    by_channel = Counter()
    last_source = {}
    for entry in session.manifest['segments']:
        mdf = Mdf(str(session.segment(entry)), convert_after_read=False)
        for name in mdf.keys():
            if not name.startswith('Capacity.') or name.count('.') != 1:
                continue
            index = int(name.split('.')[1])
            ids.add(index)
            samples = mdf.get_channel_data(name)
            sources = mdf.get_channel_data(name + '.SourceNs')
            quality = mdf.get_channel_data(name + '.Quality')
            sequence = mdf.get_channel_data(name + '.SourceSeq')
            if sources is None:
                # Profile A records common source identity once for a genuinely
                # coherent publication group; only quality remains per channel.
                sources = mdf.get_channel_data('SourceNs')
                sequence = mdf.get_channel_data('SourceSeq')
            assert len(samples) == len(sources) == len(quality) == len(sequence)
            by_channel[index] += len(samples)
            counts['observations'] += len(samples)
            for value, stamp, valid, seq in zip(samples, sources, quality, sequence, strict=True):
                stamp = int(stamp)
                assert int(seq) == stamp // period and int(value) == index + int(seq)
                assert int(valid) == 1 and stamp > last_source.get(index, -1)
                last_source[index] = stamp
        if 'CAN_DataFrame.ID' in mdf:
            fields = ('BusChannel', 'ID', 'DLC', 'EDL', 'BRS', 'Dir', 'DataBytes', 'SourceNs', 'ReceiveNs')
            for bus, identifier, dlc, fd, brs, direction, payload, stamp, received in zip(
                    *(mdf.get_channel_data('CAN_DataFrame.' + name) for name in fields), strict=True):
                assert 0 <= bus < 4 and stamp == received and direction == 0
                expected = (801, 8, 0, 0) if bus < 2 else (802, 15, 1, 1)
                assert (identifier, dlc, fd, brs) == expected
                wire = bytes(payload)
                assert wire[:8] == PAYLOAD
                if fd:
                    assert wire[8:64] == bytes(56)
                counts['raw'] += 1
        if 'System.Event.RecordV1' in mdf:
            counts['events'] += len(mdf.get_channel_data('System.Event.RecordV1'))
        present = core.intersection(mdf.keys())
        if present:
            assert present == core
            counts['core_windows'] += 1
        del mdf
    for artifact in ('calibration-events.mf4', 'logging-events.mf4'):
        path = Path(path) / artifact
        if path.is_file():
            mdf = Mdf(str(path), convert_after_read=False)
            if 'System.Event.RecordV1' in mdf:
                counts['events'] += len(mdf.get_channel_data('System.Event.RecordV1'))
            del mdf
    return dict(counts, channels=len(ids), verified_segments=len(session.manifest['segments']),
                minimum_samples_per_channel=min(by_channel.values(), default=0))


def record(host, root, report, owner_profile):
    selection = [item['object_id'] for item in json.loads(host.bank.catalog.export())['objects']
                 if item['name'].startswith('Capacity.')]
    host.call('record-start', {'path': str(root), 'backend': 'native', 'objects': selection,
                               'profile': 'A', 'block_count': 64, 'fifo_bytes': 65536,
                               'raw_can': host.native_can_writer is not None})
    report['admitted_rate'] = report['channels'] * report['rate_hz']
    report['admitted_channels'] = len(selection)
    report['capture_window_rows'] = 0
    report['storage_fs'] = subprocess.check_output(
        ['stat', '-f', '-c', '%T', root], text=True).strip()
    proc = Path(f'/proc/{host.bank.process.pid}')
    started, cpu = monotonic_ns(), process_time_ns()
    owner_before = None
    if owner_profile == 'paced':
        run = host.bank.run_paced(DURATION)
        finished = run['releases'] * host.bank.owner_tick_ns >= DURATION
    else:
        owner_before = host.bank.autonomous_status()
        target_ns = host.native_recording.start_ns + DURATION
        while True:
            run = host.bank.autonomous_status()
            if run['faulted'] or not run['running']:
                raise RuntimeError('autonomous owner stopped before the admitted capture boundary')
            if run['logical_time_ns'] >= target_ns:
                break
            sleep(0.1)
        run = {
            'releases': run['executed_releases'] - owner_before['executed_releases'],
            'deadline_misses': run['missed_releases'] - owner_before['missed_releases'],
            'max_lateness_ns': run['max_lateness_ns'],
            'elapsed_ns': run['elapsed_ns'] - owner_before['elapsed_ns'],
            'logical_elapsed_ns': run['logical_time_ns'] - host.native_recording.start_ns,
            'time_divergence_ns': run['time_divergence_ns'],
        }
        finished = run['logical_elapsed_ns'] >= DURATION
    report['native_run'] = run
    native_cpu = (int((proc / 'stat').read_text().rsplit(')', 1)[1].split()[11]) +
                  int((proc / 'stat').read_text().rsplit(')', 1)[1].split()[12])) / os.sysconf('SC_CLK_TCK')
    rss = next(line for line in (proc / 'status').read_text().splitlines() if line.startswith('VmRSS:'))
    capture = host.native_recording.stats()
    report['capture_rows'] = capture['values']
    report['capture_window_rows'] = capture['values']
    report['capture_lost'] = capture['lost']
    report['capture_attempted_rows'] = capture['values'] + capture['lost']
    report['capture_attempted_user_samples'] = report['capture_attempted_rows'] * report['channels']
    report['transported'] = capture['values'] * report['channels']
    acquisition_wall_ns = monotonic_ns() - started
    report['observations_per_acquisition_second'] = (
        report['transported'] * SECOND // max(1, acquisition_wall_ns))
    proc = Path(f'/proc/{host.bank.process.pid}')
    report.update(acquisition_wall_ns=acquisition_wall_ns,
                  logical_elapsed_ns=(run.get('logical_elapsed_ns', run['releases'] * host.bank.owner_tick_ns)),
                  raw_ingress=0, system_cpu_ns=process_time_ns() - cpu,
                  native_cpu_s=native_cpu, native_owner_profile=owner_profile,
                  native_rss_kib=int(rss.split()[1]), transport={'encoding': 'native-binary-capture-blocks'})
    if owner_before is not None:
        report['owner_timing'] = {
            'executed_owner_ticks': run['releases'],
            'missed_owner_deadlines': run['deadline_misses'],
            'maximum_dispatch_lateness_ns': run['max_lateness_ns'],
            'logical_to_monotonic_divergence_ns': run['time_divergence_ns'],
        }
    started_drain = monotonic_ns()
    status = host.stop_recording()
    report['drain_wall_ns'] = monotonic_ns() - started_drain
    report['system_cpu_through_drain_ns'] = process_time_ns() - cpu
    report['recording'] = {key: value for key, value in status.items() if key != 'logging'}
    report['capture_status'] = status
    report['status'] = 'COMPLETE' if finished and status['status'] == 'COMPLETE' and not capture['lost'] else 'FAILED'
    report['mandatory_streams'] = status.get('mandatory_streams', {
        'system_core': 'NOT_CAPTURED_BY_AUTHORED_DIRECT_PROFILE', 'raw_can': 'NOT_OFFERED'})
    if not finished or capture['lost']:
        report['stop_reason'] = 'native_capture_loss' if capture['lost'] else 'wall_deadline'


def run(case, root, native_writer, owner_profile='paced', native_can_writer=None):
    channels, hz = PROFILES[case]
    report = dict(case=case, channels=channels, rate_hz=hz, duration_s=60, offered=channels*hz*60,
                  admitted_channels=0, transported=0, phase='compile', owner_profile=owner_profile,
                  raw_can_workload='NOT_OFFERED_BY_THIS_RUNNER')
    started = monotonic_ns()
    recording = root / 'recording'
    try:
        bundle = build(project(root / 'project', channels, hz))
        report.update(phase='startup', build_wall_ns=monotonic_ns()-started)
        with open_project_device(bundle['manifest'], root / 'cal', lambda *_: True, PAYLOAD,
                                 variable_rx=True, native_writer=native_writer,
                                 native_can_writer=native_can_writer,
                                 autonomous=owner_profile == 'autonomous') as host:
            report['phase'] = 'capture'
            record(host, recording, report, owner_profile)
        report['phase'] = 'readback'
        (root / 'capture-report.json').write_text(json.dumps(report, indent=2) + '\n')
        report['verified'] = independent_readback(recording, SECOND // hz)
        user_data_pass = (report['transported'] == report['verified']['observations'] == report['offered'] and
                          report['verified']['channels'] == channels and
                          report['verified']['minimum_samples_per_channel'] == 60 * hz)
        required_streams_pass = (report['verified'].get('core_windows', 0) == 60 and
                                 report['verified'].get('raw', 0) == report['raw_ingress'] and
                                 report['raw_ingress'] > 0 and report['verified'].get('events', 0) > 0 and
                                 report['capture_status'].get('mandatory_streams', {}).get('raw_can') == 'CONNECTED')
        report['user_data_status'] = 'PASS' if user_data_pass else 'FAIL'
        report['mandatory_stream_status'] = 'PASS' if required_streams_pass else 'FAIL'
        report['status'] = 'COMPLETE' if user_data_pass and required_streams_pass and report['capture_status']['status'] == 'COMPLETE' else 'FAILED'
        if report['status'] == 'FAILED':
            report['reason'] = ('required mandatory System Core/CAL-D/Raw CAN evidence missing'
                                if user_data_pass else 'independent user-data qualification failed')
    except (ValueError, RuntimeError, OSError, AssertionError, KeyError) as error:
        report.update(status='FAILED', reason=str(error) or type(error).__name__)
    report.update(total_wall_ns=monotonic_ns()-started, owner_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', choices=PROFILES)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--native-writer', type=Path, required=True)
    parser.add_argument('--native-can-writer', type=Path,
                        help='Pinned native Raw CAN writer required for mandatory-stream acceptance')
    parser.add_argument('--owner-profile', choices=('paced', 'autonomous'), default='paced')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    can_writer = args.native_can_writer.resolve(strict=True) if args.native_can_writer else None
    report = run(args.case, args.out, args.native_writer.resolve(strict=True),
                 args.owner_profile, can_writer)
    print(json.dumps(report, indent=2))
    (args.out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    return report['status'] != 'COMPLETE'


if __name__ == '__main__':
    raise SystemExit(main())
