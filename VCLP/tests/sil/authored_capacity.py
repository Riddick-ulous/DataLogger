"""MDF-001/002 admission and paced capacity run through the local authored device."""
import argparse
from collections import Counter
import json
from pathlib import Path
import os
import resource
import subprocess
from time import monotonic_ns, process_time_ns, sleep, thread_time_ns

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
    return dict(counts, channels=len(ids), verified_segments=len(session.manifest['segments']),
                minimum_samples_per_channel=min(by_channel.values(), default=0))


def record(host, root, report):
    host.call('record-start', {'path': str(root)})
    report['admitted_rate'] = host.logging_capture.table.reserved_user_rate
    report['admitted_channels'] = len(host.logging_capture.table.selections)
    writer = host.writer
    writer.profile = True
    report['capture_window_rows'] = host.record_window_rows
    report['storage_fs'] = subprocess.check_output(
        ['stat', '-f', '-c', '%T', root], text=True).strip()
    report['transported'] = sum(row.task == 33 for row in host.last_samples)
    original_request = host.bank.request
    transport = Counter()

    def timed_request(command):
        started = monotonic_ns()
        response = original_request(command)
        if command.startswith('sample '):
            transport['wall_ns'] += monotonic_ns() - started
            transport['bytes'] += len(response) + 1
        return response

    host.bank.request = timed_request
    logical_start = host.tick
    tick = host.bank.owner_tick_ns
    commands = {
        bus: {'bus': bus, 'id': 801 if bus < 2 else 802, 'flags': 0 if bus < 2 else 12,
              'dlc': 8 if bus < 2 else 15, 'payload': (PAYLOAD if bus < 2 else PAYLOAD + bytes(56)).hex()}
        for bus in range(4)
    }
    until = logical_start + DURATION
    next_can = logical_start
    started, cpu, dispatch_cpu = monotonic_ns(), process_time_ns(), thread_time_ns()
    while (host.tick + tick < until and monotonic_ns() - started < DURATION
           and not writer.dropped_observations and writer.failure is None):
        delay = started + host.tick - logical_start - monotonic_ns()
        if delay > 0:
            sleep(delay / SECOND)
        while next_can < host.tick + tick:
            for command in commands.values():
                host.call('can-frame', command, now=next_can, engineering=host.engineering)
            next_can += 4_000_000
        host.call('frame', {})
        report['transported'] += sum(row.task == 33 for row in host.last_samples)
    finished = host.tick + tick >= until
    if finished:
        host.acquire(until - 1)
    proc = Path(f'/proc/{host.bank.process.pid}')
    fields = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
    rss = next(line for line in (proc / 'status').read_text().splitlines() if line.startswith('VmRSS:'))
    report.update(acquisition_wall_ns=monotonic_ns() - started, logical_elapsed_ns=host.tick - logical_start,
                  raw_ingress=host.seq, system_cpu_ns=process_time_ns() - cpu,
                  dispatch_cpu_ns=thread_time_ns() - dispatch_cpu,
                  native_cpu_s=(int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK'),
                  native_rss_kib=int(rss.split()[1]), transport=dict(transport))
    started_drain = monotonic_ns()
    status = host.stop_recording()
    report['drain_wall_ns'] = monotonic_ns() - started_drain
    report['system_cpu_through_drain_ns'] = process_time_ns() - cpu
    report['recording'] = {key: value for key, value in status.items() if key != 'logging'}
    report['writer_stage_seconds'] = dict(sum((Counter(timing) for timing in writer.timings), Counter()))
    report['status'] = 'COMPLETE' if finished and status['status'] == 'COMPLETE' else 'FAILED'
    if not finished:
        report['stop_reason'] = ('writer_failure' if writer.failure else
                                 'writer_queue_loss' if writer.dropped_observations else 'wall_deadline')


def run(case, root):
    channels, hz = PROFILES[case]
    report = dict(case=case, channels=channels, rate_hz=hz, duration_s=60, offered=channels*hz*60,
                  admitted_channels=0, transported=0, phase='compile')
    started = monotonic_ns()
    recording = root / 'recording'
    try:
        bundle = build(project(root / 'project', channels, hz))
        report.update(phase='startup', build_wall_ns=monotonic_ns()-started)
        with open_project_device(bundle['manifest'], root / 'cal', lambda *_: True, PAYLOAD,
                                 variable_rx=True) as host:
            report['phase'] = 'capture'
            record(host, recording, report)
        report['phase'] = 'readback'
        (root / 'capture-report.json').write_text(json.dumps(report, indent=2) + '\n')
        report['verified'] = independent_readback(recording, SECOND // hz)
        if report['status'] == 'COMPLETE':
            assert report['transported'] == report['verified']['observations'] == report['offered']
            assert report['verified']['channels'] == channels
            assert report['verified']['minimum_samples_per_channel'] == 60 * hz
            assert report['verified']['core_windows'] == 60
            assert report['verified']['raw'] == report['raw_ingress'] and report['verified']['events'] > 0
    except (ValueError, RuntimeError, OSError, AssertionError, KeyError) as error:
        report.update(status='FAILED', reason=str(error) or type(error).__name__)
    report.update(total_wall_ns=monotonic_ns()-started, owner_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', choices=PROFILES)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    report = run(args.case, args.out)
    print(json.dumps(report, indent=2))
    (args.out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    return report['status'] != 'COMPLETE'


if __name__ == '__main__':
    raise SystemExit(main())
