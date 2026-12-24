"""MDF-001/002 capacity qualification through the local authored device."""
import asyncio
import argparse
from collections import Counter
import json
from pathlib import Path
import os
import resource
import struct
import subprocess
import traceback
from time import monotonic_ns, process_time_ns, sleep

from core.diagnostics.profiles import logging_plan
from engineering.network.project_host import open_project_device
from engineering.network.host import HostService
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
               independent_rx=True,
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


RAW_FRAME_PERIOD_NS = 4_000_000
RAW_FRAMES_PER_TICK = 4
RAW_EXPECTED_FRAMES = DURATION // RAW_FRAME_PERIOD_NS * RAW_FRAMES_PER_TICK


def raw_companion_commands():
    """The historical approved four-bus Host profile at 1,000 frames/s."""
    return tuple({
        'bus': bus, 'id': 801 if bus < 2 else 802,
        'flags': 0 if bus < 2 else 12,
        'dlc': 8 if bus < 2 else 15,
        'payload': (PAYLOAD if bus < 2 else PAYLOAD + bytes(56)).hex(),
    } for bus in range(4))


async def autonomous_acquisition(host, root, report, duration_seconds=60,
                                 include_raw_can=True, service_management=True):
    """Run normal Host management beside the native owner for 60 wall seconds."""
    manager = None
    service_task = None
    if service_management:
        manager = HostService(host, root.parent / 'engineering-service', {
            'operator': 'local-capacity-operator-credential',
            'reader': 'local-capacity-reader-credential-value',
        })
        service_task = asyncio.create_task(manager.tick())
        await asyncio.sleep(0)
    response_started_ns = monotonic_ns()
    result = host.call('record-start', {
        'path': str(root), 'backend': 'native', 'objects': report['selection'],
        'profile': 'A', 'block_count': 64, 'fifo_bytes': 65536, 'raw_can': include_raw_can,
    })
    response_finished_ns = monotonic_ns()
    if result.get('status') != 'OPEN' or host.native_recording is None or host.native_recording.status.get('status') != 'OPEN':
        if service_task is not None:
            service_task.cancel()
            await asyncio.gather(service_task, return_exceptions=True)
        raise RuntimeError(f"Native recording admission was not verified: {result!r}")
    if host.native_recording.selected_channels != report['channels']:
        if service_task is not None:
            service_task.cancel()
            await asyncio.gather(service_task, return_exceptions=True)
        raise RuntimeError('Admitted native channel count differs from the requested workload')

    owner_before = host.bank.autonomous_status()
    owner_process_before = process_sample(host.bank.process.pid)
    native_session = host.native_recording
    writer_processes = {
        'user_mdf': native_session.writer,
        'raw_can': getattr(getattr(native_session, 'can', None), 'writer', None),
        'system_core': getattr(getattr(native_session, 'core', None), 'writer', None),
    }
    writers_before = {
        name: optional_process_sample(process) for name, process in writer_processes.items()
    }
    user_start = native_session.user_capture_start_fence or {}
    raw_start = getattr(native_session, 'raw_capture_start_fence', None) or {}
    # Stage C intentionally omits the management loop, but NativeSession's
    # mandatory Core writer still needs its first periodic sample before the
    # acquisition fence. Use its existing sampler once at the admission
    # boundary; this is not reported as full System Core qualification.
    if not service_management:
        native_session.sample_core(host.bank.autonomous_counters()['owner_time_ns'])
    if not user_start.get('start_monotonic_ns') or (include_raw_can and not raw_start.get('start_monotonic_ns')):
        if service_task is not None:
            service_task.cancel()
            await asyncio.gather(service_task, return_exceptions=True)
        raise RuntimeError('Native User Capture and Raw CAN start fences were not returned')
    user_origin_ns = user_start['start_monotonic_ns']
    raw_origin_ns = raw_start.get('start_monotonic_ns', 0)
    duration_ns = duration_seconds * SECOND
    user_end_ns = user_origin_ns + duration_ns
    raw_end_ns = raw_origin_ns + duration_ns if include_raw_can else 0
    commands = raw_companion_commands() if include_raw_can else ()
    expected_ticks = duration_ns // RAW_FRAME_PERIOD_NS if include_raw_can else 0
    next_tick = 0
    attempted_frames = accepted_frames = rejected_frames = executed_ticks = missed_ticks = 0
    missed_frame_slots = 0
    maximum_tick_lateness_ns = total_tick_lateness_ns = 0
    stimulus_cpu_before = process_time_ns()
    user_fence, raw_fence = None, None if include_raw_can else {}
    owner_counts_before = host.bank.autonomous_counters()
    try:
        while user_fence is None or raw_fence is None:
            if manager is not None and manager.fault:
                raise RuntimeError(f'Host management service failed during acquisition: {manager.fault}')
            writer_processes['raw_can'] = getattr(getattr(native_session, 'can', None), 'writer', None)
            writer_processes['system_core'] = getattr(getattr(native_session, 'core', None), 'writer', None)
            for name, process in writer_processes.items():
                if writers_before[name] is None:
                    writers_before[name] = optional_process_sample(process)
            now_ns = monotonic_ns()
            if user_fence is None and now_ns >= user_end_ns:
                user_fence = native_session.fence_user_acquisition()
            if raw_fence is None and now_ns >= raw_end_ns:
                raw_fence = native_session.fence_raw_acquisition()
            if user_fence is not None and raw_fence is not None:
                break
            scheduled_ns = raw_origin_ns + next_tick * RAW_FRAME_PERIOD_NS
            if raw_fence is None and next_tick < expected_ticks and now_ns >= scheduled_ns:
                current_tick = min(expected_ticks - 1,
                                   max(next_tick, (now_ns - raw_origin_ns) // RAW_FRAME_PERIOD_NS))
                missed_ticks += current_tick - next_tick
                next_tick = current_tick
                tick_lateness_ns = max(0, now_ns - (raw_origin_ns + next_tick * RAW_FRAME_PERIOD_NS))
                maximum_tick_lateness_ns = max(maximum_tick_lateness_ns, tick_lateness_ns)
                total_tick_lateness_ns += tick_lateness_ns
                for frame in commands:
                    if monotonic_ns() >= raw_end_ns:
                        missed_frame_slots += 1
                        continue
                    attempted_frames += 1
                    try:
                        outcome = host.call('can-frame', frame, engineering=host.engineering)
                    except (ValueError, RuntimeError):
                        rejected_frames += 1
                    else:
                        if outcome.get('accepted') is True:
                            accepted_frames += 1
                        else:
                            rejected_frames += 1
                executed_ticks += 1
                next_tick += 1
                continue
            deadlines = [deadline for deadline in (user_end_ns, raw_end_ns,
                                                    scheduled_ns if next_tick < expected_ticks else raw_end_ns)
                         if deadline > now_ns]
            if deadlines:
                await asyncio.sleep(max(0, min(deadlines) - now_ns) / SECOND)
        missed_ticks += expected_ticks - next_tick
    finally:
        fence_request_ns = monotonic_ns()
        fence = native_session.fence_acquisition()
        fence_response_ns = monotonic_ns()
        if service_task is not None:
            service_task.cancel()
            await asyncio.gather(service_task, return_exceptions=True)

    owner_after = host.bank.autonomous_status()
    owner_counts_after = host.bank.autonomous_counters()
    writer_processes['raw_can'] = getattr(getattr(native_session, 'can', None), 'writer', None)
    writer_processes['system_core'] = getattr(getattr(native_session, 'core', None), 'writer', None)
    writers_after = {
        name: optional_process_sample(process) for name, process in writer_processes.items()
    }
    writer_deltas = {}
    for name in writers_before:
        start, stop = writers_before[name], writers_after[name]
        writer_deltas[name] = ({'cpu_ticks': stop['cpu_ticks'] - start['cpu_ticks'],
                                'rss_kib_max_sampled': max(start['rss_kib'], stop['rss_kib'])}
                               if start is not None and stop is not None else 'NOT_SAMPLED')
    report.update({
        'measurement_origin_monotonic_ns': user_origin_ns,
        'user_capture_start': user_start,
        'raw_can_start': raw_start,
        'user_capture_end_target_monotonic_ns': user_end_ns,
        'raw_can_end_target_monotonic_ns': raw_end_ns,
        'requested_acquisition_duration_ns': duration_ns,
        'acquisition_fence_request_monotonic_ns': fence_request_ns,
        'acquisition_fence_response_monotonic_ns': fence_response_ns,
        'acquisition_duration_to_fence_request_ns': fence_request_ns - user_origin_ns,
        'acquisition_fence_uncertainty_ns': fence_response_ns - fence_request_ns,
        'recording_admission_call_start_ns': response_started_ns,
        'recording_admission_call_complete_ns': response_finished_ns,
        'recording_admission_call_uncertainty_ns': response_finished_ns - response_started_ns,
        'native_user_capture_stop': fence.get('user_capture'),
        'native_raw_can_stop': fence.get('raw_can'),
        'scheduled_raw_ticks': expected_ticks,
        'executed_raw_ticks': executed_ticks,
        'missed_raw_ticks': missed_ticks,
        'missed_raw_frame_slots': missed_frame_slots,
        'offered_raw_frames': (expected_ticks * RAW_FRAMES_PER_TICK),
        'attempted_raw_frames': attempted_frames,
        'accepted_native_ingress_frames': accepted_frames,
        'rejected_native_ingress_frames': rejected_frames,
        'raw_tick_max_lateness_ns': maximum_tick_lateness_ns,
        'raw_tick_mean_lateness_ns': (total_tick_lateness_ns // executed_ticks if executed_ticks else None),
        'raw_bus_profile': raw_companion_commands(),
        'raw_stimulus_cpu_ns': process_time_ns() - stimulus_cpu_before,
        'management_cycles': manager.frames if manager is not None else 0,
        'management_fault': manager.fault if manager is not None else None,
        'owner_before': owner_before,
        'owner_after': owner_after,
        'owner_process_before': owner_process_before,
        'owner_process_after': process_sample(host.bank.process.pid),
        'logical_elapsed_ns': owner_after['logical_time_ns'] - owner_before['logical_time_ns'],
        'owner_missed_deadline_delta': owner_after['missed_releases'] - owner_before['missed_releases'],
        'owner_elapsed_ns': owner_after['elapsed_ns'] - owner_before['elapsed_ns'],
        'native_accepted_commits': owner_counts_after['accepted_commits'] - owner_counts_before['accepted_commits'],
        'native_accepted_values': owner_counts_after['accepted_values'] - owner_counts_before['accepted_values'],
        'owner_counters_before': owner_counts_before,
        'owner_counters_after': owner_counts_after,
        'native_dispatch_timing': native_dispatch_timing(owner_counts_before, owner_counts_after),
        'writer_process_samples_before': writers_before,
        'writer_process_samples_after': writers_after,
        'writer_process_interval_deltas': writer_deltas,
        'logical_to_monotonic_divergence_ns': owner_after['time_divergence_ns'],
        'owner_timing': {
            'executed_owner_ticks': owner_after['executed_releases'] - owner_before['executed_releases'],
            'missed_owner_deadlines': owner_after['missed_releases'] - owner_before['missed_releases'],
            'last_dispatch_lateness_ns': owner_after['last_lateness_ns'],
            'maximum_dispatch_lateness_ns': owner_after['max_lateness_ns'],
        },
        'system_cpu_ns': process_time_ns() - stimulus_cpu_before,
    })


def process_sample(pid):
    proc = Path(f'/proc/{pid}')
    fields = (proc / 'stat').read_text().rsplit(')', 1)[1].split()
    rss = next(line for line in (proc / 'status').read_text().splitlines() if line.startswith('VmRSS:'))
    return {'cpu_ticks': int(fields[11]) + int(fields[12]), 'rss_kib': int(rss.split()[1])}


def optional_process_sample(process):
    if process is None or process.poll() is not None:
        return None
    try:
        return process_sample(process.pid)
    except (OSError, ValueError, IndexError):
        return None


def host_cpu_environment():
    """Return Linux CPU quota and counters for measured interval deltas."""
    def read(path):
        try:
            return Path(path).read_text().strip()
        except OSError:
            return None

    stat = {}
    raw_stat = read('/sys/fs/cgroup/cpu.stat')
    if raw_stat:
        for line in raw_stat.splitlines():
            fields = line.split()
            if len(fields) == 2 and fields[1].isdigit():
                stat[fields[0]] = int(fields[1])
    model = next((line.split(':', 1)[1].strip() for line in
                  Path('/proc/cpuinfo').read_text().splitlines()
                  if line.startswith('model name')), None)
    return {'cpu_model': model, 'cpu_max': read('/sys/fs/cgroup/cpu.max'),
            'cpuset_cpus_effective': read('/sys/fs/cgroup/cpuset.cpus.effective'),
            'cpu_stat': stat}


def cpu_stat_delta(before, after):
    return {key: after.get(key, 0) - before.get(key, 0)
            for key in sorted(set(before) | set(after))}


def native_dispatch_timing(before, after):
    return {'enabled': after.get('timing_enabled', False),
            'dispatch_count': after.get('dispatch_timing_count', 0) -
                              before.get('dispatch_timing_count', 0),
            'dispatch_total_ns': after.get('dispatch_timing_total_ns', 0) -
                                 before.get('dispatch_timing_total_ns', 0),
            'dispatch_max_ns_lifetime': after.get('dispatch_timing_max_ns', 0),
            'application_count': after.get('application_timing_count', 0) -
                                 before.get('application_timing_count', 0),
            'application_total_ns': after.get('application_timing_total_ns', 0) -
                                    before.get('application_timing_total_ns', 0),
            'application_max_ns_lifetime': after.get('application_timing_max_ns', 0),
            'commit_count': after.get('commit_timing_count', 0) - before.get('commit_timing_count', 0),
            'commit_total_ns': after.get('commit_timing_total_ns', 0) -
                               before.get('commit_timing_total_ns', 0),
            'commit_max_ns_lifetime': after.get('commit_timing_max_ns', 0),
            'capture_count': after.get('capture_timing_count', 0) -
                             before.get('capture_timing_count', 0),
            'capture_total_ns': after.get('capture_timing_total_ns', 0) -
                                before.get('capture_timing_total_ns', 0),
            'capture_max_ns_lifetime': after.get('capture_timing_max_ns', 0)}


def verify_fifo_rows(data, channels, period_ns, counters):
    row_bytes = 60 + channels * 6
    complete = len(data) // row_bytes
    for row_index in range(complete):
        start = row_index * row_bytes
        sequence = struct.unpack_from('<I', data, start + 48)[0]
        source_ns = struct.unpack_from('<Q', data, start + 24)[0]
        capture_ns = struct.unpack_from('<Q', data, start + 8)[0]
        dispatch_ns = struct.unpack_from('<Q', data, start + 16)[0]
        commit = struct.unpack_from('<Q', data, start + 32)[0]
        release = struct.unpack_from('<Q', data, start + 40)[0]
        lost_before = struct.unpack_from('<I', data, start + 52)[0]
        if (sequence != source_ns // period_ns or not commit or not release or lost_before or
                capture_ns < dispatch_ns or capture_ns < counters['last_capture_ns'] or
                counters['last_sequence'] is not None and sequence <= counters['last_sequence']):
            raise ValueError('native FIFO row has invalid source, sequence or commit provenance')
        for channel in range(channels):
            offset = start + 60 + channel * 6
            value = struct.unpack_from('<I', data, offset)[0]
            quality = data[offset + 4]
            if value != sequence + channel or quality != 1 or data[offset + 5] != 0:
                raise ValueError(f'native FIFO value/quality mismatch at slot {channel}')
            counters['user_values'] += 1
        if counters['first_sequence'] is None:
            counters['first_sequence'] = sequence
            counters['first_source_ns'] = source_ns
        counters['last_sequence'] = sequence
        counters['last_source_ns'] = source_ns
        counters['last_capture_ns'] = capture_ns
        counters['rows'] += 1
    if complete:
        del data[:complete * row_bytes]
    return complete


async def characterize_fifo(case, root, duration_s, diagnostic_channels=None, build_profile='debug'):
    """Stream-verify real native Profile A rows without retaining MDF-sized data."""
    admitted_channels, hz = PROFILES[case]
    channels = admitted_channels if diagnostic_channels is None else diagnostic_channels
    if duration_s < 1:
        raise ValueError('FIFO characterization duration must be at least one second')
    if type(channels) is not int or not 1 <= channels <= 32768:
        raise ValueError('FIFO diagnostic channel count is outside project resource admission')
    cpu_before = host_cpu_environment()
    built = build(project(root / 'project', channels, hz), host_build_profile=build_profile)
    result = {'case': case, 'channels_requested': channels, 'producer_rate_hz': hz,
              'build_profile': build_profile, 'host_build': built['host_build'],
              'profile_scope': ('official-user-workload-shape' if channels == admitted_channels else
                                'diagnostic-only-channel-count'),
              'duration_requested_s': duration_s, 'native_writer': 'NOT_USED_FIFO_CHARACTERIZATION',
              'phase': 'startup'}
    with open_project_device(built['manifest'], root / 'cal', lambda *_: True, PAYLOAD,
                             autonomous=True) as host:
        outputs = [item for item in json.loads(host.bank.catalog.export())['objects']
                   if item['name'].startswith('Capacity.')]
        outputs.sort(key=lambda item: int(item['name'].split('.', 1)[1]))
        handles = tuple(host.bank.catalog.handle(item['object_id']) for item in outputs)
        task, bindings = host.bank.capture_task_for(handles)
        row_bytes = 60 + channels * 6
        fifo = root / 'native-capture.fifo'
        os.mkfifo(fifo, 0o600)
        reader = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        manager = HostService(host, root / 'engineering-service', {
            'operator': 'local-capacity-operator-credential',
            'reader': 'local-capacity-reader-credential-value',
        })
        service_task = asyncio.create_task(manager.tick())
        try:
            host.bank.capture_start(task, fifo, bindings, host.service.active.identity, 64)
            boundary_ns = monotonic_ns()
            status_before = host.bank.autonomous_status()
            owner_before = process_sample(host.bank.process.pid)
            end_ns = boundary_ns + duration_s * SECOND
            data = bytearray()
            counters = {'rows': 0, 'user_values': 0, 'first_sequence': None,
                        'last_sequence': None, 'first_source_ns': None, 'last_source_ns': None,
                        'last_capture_ns': 0}
            max_buffered_bytes = 0
            while monotonic_ns() < end_ns:
                try:
                    chunk = os.read(reader, 1 << 20)
                except BlockingIOError:
                    chunk = b''
                if chunk:
                    data.extend(chunk)
                max_buffered_bytes = max(max_buffered_bytes, len(data))
                verify_fifo_rows(data, channels, SECOND // hz, counters)
                if manager.fault:
                    raise RuntimeError(f'Host management service failed: {manager.fault}')
                await asyncio.sleep(.001)
            fence_request_ns = monotonic_ns()
            fence = host.bank.capture_status_details(task, stop=True)
            fence_response_ns = monotonic_ns()
            deadline = monotonic_ns() + 3_000_000_000
            while not fence['drained'] and monotonic_ns() < deadline:
                fence = host.bank.capture_status_details(task)
                try:
                    chunk = os.read(reader, 1 << 20)
                except BlockingIOError:
                    chunk = b''
                if chunk:
                    data.extend(chunk)
                verify_fifo_rows(data, channels, SECOND // hz, counters)
                if not fence['drained']:
                    await asyncio.sleep(.001)
                else:
                    break
            status_after = host.bank.autonomous_status()
            owner_after = process_sample(host.bank.process.pid)
            result.update({
                'phase': 'verified_fifo', 'row_bytes': row_bytes,
                'measurement_origin_monotonic_ns': boundary_ns,
                'fence_request_monotonic_ns': fence_request_ns,
                'fence_response_monotonic_ns': fence_response_ns,
                'actual_window_ns': fence.get('stop_monotonic_ns', fence_request_ns) - boundary_ns,
                'fence_uncertainty_ns': fence_response_ns - fence_request_ns,
                'scheduled_user_samples': channels * hz * duration_s,
                'producer_rows_verified': counters['rows'],
                'user_values_verified': counters['user_values'],
                'offered_user_samples': channels * hz * duration_s,
                'admitted_user_samples': channels * hz * duration_s,
                'transported_user_samples': counters['user_values'],
                'independently_verified_user_samples': counters['user_values'],
                'producer_release_sequence': {'first': counters['first_sequence'],
                                              'last': counters['last_sequence']},
                'source_time_ns': {'first': counters['first_source_ns'],
                                   'last': counters['last_source_ns']},
                'last_capture_ns': counters['last_capture_ns'],
                'capture_accepted_rows': fence['accepted'], 'capture_lost_rows': fence['lost'],
                'capture_pool_bytes': fence['pool_bytes'], 'capture_high_water': fence['high_water'],
                'capture_drained': fence['drained'], 'capture_failed': fence['failed'],
                'owner_release_delta': status_after['executed_releases'] - status_before['executed_releases'],
                'owner_ticks_executed': status_after['executed_releases'] - status_before['executed_releases'],
                'owner_missed_deadline_delta': status_after['missed_releases'] - status_before['missed_releases'],
                'owner_max_lateness_ns': status_after['max_lateness_ns'],
                'logical_elapsed_ns': status_after['logical_time_ns'] - status_before['logical_time_ns'],
                'logical_to_monotonic_divergence_ns': status_after['time_divergence_ns'],
                'owner_cpu_tick_delta': owner_after['cpu_ticks'] - owner_before['cpu_ticks'],
                'owner_peak_rss_kib': max(owner_before['rss_kib'], owner_after['rss_kib']),
                'management_cycles': manager.frames, 'management_fault': manager.fault,
                'buffer_high_water_bytes': max_buffered_bytes, 'trailing_partial_bytes': len(data),
                'status': ('PASS_FUNCTIONAL_CHARACTERIZATION' if fence['drained'] and not fence['failed']
                           and fence['lost'] == 0 and not data and counters['rows'] == fence['accepted']
                           else 'FAIL'),
            })
        finally:
            service_task.cancel()
            await asyncio.gather(service_task, return_exceptions=True)
            os.close(reader)
    result['capture_rate_hz'] = (result.get('producer_rows_verified', 0) * SECOND //
                                 max(1, result.get('actual_window_ns', 1)))
    cpu_after = host_cpu_environment()
    result.update(host_cpu_environment_before=cpu_before, host_cpu_environment_after=cpu_after,
                  host_cpu_stat_delta=cpu_stat_delta(cpu_before['cpu_stat'], cpu_after['cpu_stat']))
    return result


async def characterize_native_without_capture(case, root, duration_s, diagnostic_channels=None,
                                              build_profile='debug'):
    """Measure actual authored Store commits with Capture and MDF disabled."""
    admitted_channels, hz = PROFILES[case]
    channels = admitted_channels if diagnostic_channels is None else diagnostic_channels
    if duration_s < 1:
        raise ValueError('Native execution characterization must be at least one second')
    if type(channels) is not int or not 1 <= channels <= 32768:
        raise ValueError('Diagnostic channel count is outside project resource admission')
    cpu_before = host_cpu_environment()
    bundle = build(project(root / 'project', channels, hz), host_build_profile=build_profile)
    result = {'case': case, 'channels_requested': channels, 'producer_rate_hz': hz,
              'duration_requested_s': duration_s, 'stage': 'native-store-without-capture',
              'build_profile': build_profile, 'host_build': bundle['host_build'],
              'capture': 'DISABLED', 'native_mdf_writer': 'DISABLED'}
    with open_project_device(bundle['manifest'], root / 'cal', lambda *_: True, PAYLOAD,
                             autonomous=True) as host:
        before = host.bank.autonomous_counters()
        owner_before = host.bank.autonomous_status()
        process_before = process_sample(host.bank.process.pid)
        await asyncio.sleep(duration_s)
        after = host.bank.autonomous_counters()
        owner_after = host.bank.autonomous_status()
        process_after = process_sample(host.bank.process.pid)
    elapsed_ns = after['monotonic_ns'] - before['monotonic_ns']
    cpu_after = host_cpu_environment()
    commits = after['accepted_commits'] - before['accepted_commits']
    values = after['accepted_values'] - before['accepted_values']
    result.update({
        'measurement_start': before, 'measurement_stop': after,
        'acquisition_wall_ns': elapsed_ns,
        'logical_elapsed_ns': after['owner_time_ns'] - before['owner_time_ns'],
        'requested_user_samples': channels * hz * duration_s,
        'accepted_native_commits': commits, 'accepted_native_values': values,
        'actual_user_samples_per_wall_second': values * SECOND // max(1, elapsed_ns),
        'owner_executed_ticks': owner_after['executed_releases'] - owner_before['executed_releases'],
        'owner_missed_deadlines': owner_after['missed_releases'] - owner_before['missed_releases'],
        'owner_max_lateness_lifetime_ns': owner_after['max_lateness_ns'],
        'native_dispatch_timing': native_dispatch_timing(before, after),
        'owner_cpu_ticks_delta': process_after['cpu_ticks'] - process_before['cpu_ticks'],
        'owner_rss_kib_start': process_before['rss_kib'],
        'owner_rss_kib_stop': process_after['rss_kib'],
        'host_cpu_environment_before': cpu_before,
        'host_cpu_environment_after': cpu_after,
        'host_cpu_stat_delta': cpu_stat_delta(cpu_before['cpu_stat'], cpu_after['cpu_stat']),
        'status': 'PASS_NATIVE_EXECUTION_CHARACTERIZATION' if commits and values else 'FAIL',
    })
    return result


def independent_readback(path, period, catalog):
    from mdfreader import Mdf
    from core.diagnostics.events import RECORD
    from core.datasets.revision import checkpoints_from_events
    from services.mdf.native_calibration import resolve_calibration

    root = Path(path)
    session = open_session(path)
    counts, ids = Counter(), set()
    core_definitions = logging_plan(())['system_core']['periodic']
    core = {item['name'] for item in core_definitions}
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
        if 'System.Event.RecordV1' in mdf:
            counts['events'] += len(mdf.get_channel_data('System.Event.RecordV1'))
        resolve_calibration(root, entry['name'], catalog)
        counts['verified_user_segments'] += 1
        del mdf
    raw_path = root / 'raw-can.mf4'
    raw_count = 0
    if raw_path.is_file():
        # Use the pinned asammdf API for CAN-specific raw channels. mdfreader
        # remains the independent reader for the user and System Core MDFs.
        # This matches the established R05 native Raw CAN verification path.
        from asammdf import MDF
        with MDF(raw_path) as raw_mdf:
            fields = ('BusChannel', 'ID', 'IDE', 'DLC', 'DataLength', 'Dir', 'EDL', 'BRS', 'DataBytes')
            vectors = {name: raw_mdf.get('CAN_DataFrame.' + name, raw=name != 'DataLength').samples
                       for name in fields}
            vectors.update({name: raw_mdf.get(name).samples
                            for name in ('SourceNs', 'ReceiveNs', 'Sequence', 'Epoch', 'Quality', 'LostBefore')})
            lengths = {len(vector) for vector in vectors.values()}
            assert len(lengths) == 1, {name: len(vector) for name, vector in vectors.items()}
            for idx in range(next(iter(lengths), 0)):
                bus = int(vectors['BusChannel'][idx])
                identifier = int(vectors['ID'][idx])
                ide = int(vectors['IDE'][idx])
                dlc = int(vectors['DLC'][idx])
                data_length = int(vectors['DataLength'][idx])
                direction = int(vectors['Dir'][idx])
                fd = int(vectors['EDL'][idx])
                brs = int(vectors['BRS'][idx])
                stamp = int(vectors['SourceNs'][idx])
                received = int(vectors['ReceiveNs'][idx])
                assert 0 <= bus < 4 and stamp == received and direction == 0 and stamp > 0
                expected = (801, 0, 8, 8, 0, 0) if bus < 2 else (802, 0, 15, 64, 1, 1)
                assert (identifier, ide, dlc, data_length, fd, brs) == expected
                assert int(vectors['Quality'][idx]) == 1
                assert int(vectors['Epoch'][idx]) == 0
                assert int(vectors['LostBefore'][idx]) == 0
                wire = bytes(vectors['DataBytes'][idx])
                assert wire[:8] == PAYLOAD
                if fd:
                    assert wire[8:64] == bytes(56)
                raw_count += 1
    counts['raw'] = raw_count

    core_index_path = root / 'system-core-index.json'
    core_count = core_valid = core_invalid = core_nonmonotonic_timestamps = 0
    if core_index_path.is_file():
        index = json.loads(core_index_path.read_bytes())
        plan = json.loads((root / 'capture-plan.json').read_bytes())
        assert index['recording_session_id'] == plan['recording_session_id']
        seen_core = set()
        for entry in index['segments']:
            core_mdf = Mdf(str(root / entry['name']), convert_after_read=False)
            present = core.intersection(core_mdf.keys())
            assert present == core, f"System Core channel definitions missing: {sorted(core - present)}"
            segment_rows = None
            for name in core:
                values = core_mdf.get_channel_data(name)
                quality = core_mdf.get_channel_data(name + '.Quality')
                source_ns = core_mdf.get_channel_data(name + '.SourceNs')
                assert values is not None and quality is not None and source_ns is not None
                assert len(values) == len(quality) == len(source_ns)
                assert all(int(item) in (0, 1, 2, 3) for item in quality)
                if segment_rows is None:
                    segment_rows = len(values)
                assert len(values) == segment_rows
                stamps = [int(item) for item in source_ns]
                # Unsupported Core providers legitimately retain invalid
                # quality and a zero/unavailable source timestamp. Check
                # monotonicity only across valid observations from that
                # provider; counting repeated unavailable timestamps as a
                # clock defect would conflate quality with timing.
                valid_stamps = [stamp for stamp, item_quality in zip(stamps, quality, strict=True)
                                if int(item_quality) & 1]
                core_nonmonotonic_timestamps += sum(
                    right <= left for left, right in zip(valid_stamps, valid_stamps[1:]))
                core_valid += sum(bool(int(item) & 1) for item in quality)
                core_invalid += sum(not bool(int(item) & 1) for item in quality)
                seen_core.add(name)
            core_count += segment_rows or 0
            del core_mdf
        assert seen_core == core
    counts.update(core_windows=core_count, core_valid_observations=core_valid,
                  core_unavailable_or_invalid_observations=core_invalid,
                  core_nonmonotonic_timestamps=core_nonmonotonic_timestamps,
                  core_defined_channels=len(core))

    event_counts = Counter()
    checkpoint_records = []
    for artifact in ('calibration-events.mf4', 'logging-events.mf4'):
        event_path = root / artifact
        if not event_path.is_file():
            continue
        event_mdf = Mdf(str(event_path), convert_after_read=False)
        if 'System.Event.RecordV1' in event_mdf:
            events = event_mdf.get_channel_data('System.Event.RecordV1')
            event_counts[artifact] += len(events)
            for raw in events:
                record = RECORD.unpack(bytes(raw))
                if artifact == 'calibration-events.mf4':
                    checkpoint_records.append(bytes(raw))
                assert record[0] == 1
        del event_mdf
    counts['calibration_events'] = event_counts['calibration-events.mf4']
    counts['lifecycle_events'] = event_counts['logging-events.mf4']
    checkpoints = checkpoints_from_events(checkpoint_records)
    counts['verified_dataset_checkpoints'] = len(checkpoints)
    counts['mandatory_artifacts'] = {
        'raw_can': raw_path.is_file(), 'system_core_index': core_index_path.is_file(),
        'calibration_events': event_counts['calibration-events.mf4'] > 0,
        'lifecycle_events': event_counts['logging-events.mf4'] > 0,
    }
    return dict(counts, channels=len(ids), verified_segments=len(session.manifest['segments']),
                minimum_samples_per_channel=min(by_channel.values(), default=0))


def record(host, root, report, owner_profile, duration_seconds=60,
           include_raw_can=True, service_management=True):
    duration_ns = duration_seconds * SECOND
    raw_expected_frames = (duration_ns // RAW_FRAME_PERIOD_NS * RAW_FRAMES_PER_TICK
                           if owner_profile == 'autonomous' and include_raw_can else 0)
    selection = [item['object_id'] for item in json.loads(host.bank.catalog.export())['objects']
                 if item['name'].startswith('Capacity.')]
    report['admitted_rate'] = report['channels'] * report['rate_hz']
    report['admitted_channels'] = len(selection)
    report['selection'] = selection
    report['offered'] = report['channels'] * report['rate_hz'] * duration_seconds
    try:
        if owner_profile == 'autonomous':
            asyncio.run(autonomous_acquisition(host, root, report, duration_seconds,
                                               include_raw_can, service_management))
            acquisition_wall_ns = (report['native_user_capture_stop']['stop_monotonic_ns'] -
                                   report['measurement_origin_monotonic_ns'])
            owner_process_before = report.pop('owner_process_before')
            owner_process_after = process_sample(host.bank.process.pid)
        else:
            host.call('record-start', {'path': str(root), 'backend': 'native', 'objects': selection,
                                       'profile': 'A', 'block_count': 64, 'fifo_bytes': 65536,
                                       'raw_can': host.native_can_writer is not None})
            started, cpu = monotonic_ns(), process_time_ns()
            run = host.bank.run_paced(duration_ns)
            acquisition_wall_ns = monotonic_ns() - started
            report['native_run'] = run
            report['logical_elapsed_ns'] = run['releases'] * host.bank.owner_tick_ns
            report['raw_ingress'] = 0
            report['owner_process_before'] = process_sample(host.bank.process.pid)
            owner_process_before = report['owner_process_before']
            owner_process_after = process_sample(host.bank.process.pid)
            report['system_cpu_ns'] = process_time_ns() - cpu
    finally:
        report.pop('selection', None)
    report['capture_window_rows'] = 0
    report['storage_fs'] = subprocess.check_output(
        ['stat', '-f', '-c', '%T', root], text=True).strip()
    capture = host.native_recording.stats()
    report['capture_rows'] = capture['values']
    report['capture_window_rows'] = capture['values']
    report['capture_lost'] = capture['lost']
    report['capture_attempted_rows'] = capture['values'] + capture['lost']
    report['capture_attempted_user_samples'] = report['capture_attempted_rows'] * report['channels']
    report['transported'] = capture['values'] * report['channels']
    report['observations_per_acquisition_second'] = (
        report['transported'] * SECOND // max(1, acquisition_wall_ns))
    report.update(acquisition_wall_ns=acquisition_wall_ns,
                  owner_cpu_tick_delta=owner_process_after['cpu_ticks'] - owner_process_before['cpu_ticks'],
                  owner_peak_rss_kib=max(owner_process_before['rss_kib'], owner_process_after['rss_kib']),
                  native_owner_profile=owner_profile,
                  transport={'encoding': 'native-binary-capture-blocks'})
    started_drain = monotonic_ns()
    status = host.stop_recording()
    report['drain_wall_ns'] = monotonic_ns() - started_drain
    report['recording'] = {key: value for key, value in status.items() if key != 'logging'}
    report['capture_status'] = status
    report['recorded_artifact_bytes'] = sum(path.stat().st_size for path in root.rglob('*')
                                            if path.is_file() and not path.is_symlink())
    report['raw_ingress'] = report.get('accepted_native_ingress_frames', 0)
    report['raw_capture_records'] = status.get('raw_can', {}).get('records', 0)
    report['raw_capture_lost'] = status.get('raw_can', {}).get('lost', 0)
    report['raw_capture_terminal_loss'] = status.get('raw_can', {}).get('terminal_loss', 0)
    report['status'] = 'COMPLETE' if status['status'] == 'COMPLETE' and not capture['lost'] else 'FAILED'
    report['mandatory_streams'] = status.get('mandatory_streams', {
        'system_core': 'NOT_CAPTURED_BY_AUTHORED_DIRECT_PROFILE', 'raw_can': 'NOT_OFFERED'})
    if owner_profile == 'autonomous':
        report['offered_raw_frames'] = raw_expected_frames
        report['raw_timing_missed_frame_count'] = (report['missed_raw_ticks'] * RAW_FRAMES_PER_TICK +
                                                   report['missed_raw_frame_slots'])
        user_fence = report.get('native_user_capture_stop') or {}
        actual_fence_ns = user_fence.get('stop_monotonic_ns')
        actual_duration = (actual_fence_ns - report['measurement_origin_monotonic_ns']
                           if actual_fence_ns else report['acquisition_wall_ns'])
        report['native_fence_duration_ns'] = actual_duration
        report['user_data_wall_duration_pass'] = actual_duration >= duration_ns
        report['raw_can_wall_duration_pass'] = (not include_raw_can or
            report.get('native_raw_can_stop', {}).get('stop_monotonic_ns', 0) -
            report.get('raw_can_start', {}).get('start_monotonic_ns', 0) >= duration_ns)
    if capture['lost']:
        report['stop_reason'] = 'native_capture_loss'


def run(case, root, native_writer, owner_profile='paced', native_can_writer=None,
        build_profile='debug', duration_seconds=60, include_raw_can=True,
        service_management=True):
    channels, hz = PROFILES[case]
    report = dict(case=case, channels=channels, rate_hz=hz, duration_s=duration_seconds,
                  offered=channels*hz*duration_seconds,
                  admitted_channels=0, transported=0, phase='compile', owner_profile=owner_profile,
                  build_profile=build_profile,
                  raw_can_workload=('historical-four-bus-1000-fps-host' if owner_profile == 'autonomous'
                                    else 'NOT_OFFERED_BY_THIS_RUNNER'))
    cpu_before = host_cpu_environment()
    started = monotonic_ns()
    recording = root / 'recording'
    try:
        bundle = build(project(root / 'project', channels, hz), host_build_profile=build_profile)
        report['host_build'] = bundle['host_build']
        report.update(phase='startup', build_wall_ns=monotonic_ns()-started)
        with open_project_device(bundle['manifest'], root / 'cal', lambda *_: True, PAYLOAD,
                                 variable_rx=True, native_writer=native_writer,
                                 native_can_writer=native_can_writer,
                                 autonomous=owner_profile == 'autonomous') as host:
            report['phase'] = 'capture'
            record(host, recording, report, owner_profile, duration_seconds,
                   include_raw_can, service_management)
            catalog = host.bank.catalog
        report['phase'] = 'readback'
        (root / 'capture-report.json').write_text(json.dumps(report, indent=2) + '\n')
        report['verified'] = independent_readback(recording, SECOND // hz, catalog)
        cpu_after = host_cpu_environment()
        report['host_cpu_environment_before'] = cpu_before
        report['host_cpu_environment_after'] = cpu_after
        report['host_cpu_stat_delta'] = cpu_stat_delta(cpu_before['cpu_stat'], cpu_after['cpu_stat'])
        user_data_pass = (report['transported'] == report['verified']['observations'] == report['offered'] and
                          report['verified']['channels'] == channels and
                          report['verified']['minimum_samples_per_channel'] == duration_seconds * hz)
        verified = report['verified']
        mandatory_artifacts = verified['mandatory_artifacts']
        expected_raw = duration_seconds * SECOND // RAW_FRAME_PERIOD_NS * RAW_FRAMES_PER_TICK
        expected_raw = expected_raw if owner_profile == 'autonomous' and include_raw_can else 0
        raw_pass = (verified.get('raw', 0) == report.get('accepted_native_ingress_frames', 0) == expected_raw and
                    report.get('rejected_native_ingress_frames', 0) == 0 and
                    report['raw_capture_lost'] == 0 and report['raw_capture_terminal_loss'] == 0 and
                    report.get('missed_raw_ticks', 0) == 0 and report.get('missed_raw_frame_slots', 0) == 0 and
                    report.get('attempted_raw_frames', 0) == expected_raw and
                    report.get('raw_can_wall_duration_pass'))
        core_pass = (verified.get('core_windows', 0) == duration_seconds and verified.get('core_defined_channels') ==
                     len(logging_plan(())['system_core']['periodic']) and
                     verified.get('core_unavailable_or_invalid_observations') == 0 and
                     verified.get('core_nonmonotonic_timestamps') == 0)
        calibration_pass = (verified.get('verified_dataset_checkpoints', 0) >= 1 and
                            verified.get('lifecycle_events', 0) >= 2)
        required_streams_pass = (raw_pass and core_pass and calibration_pass and
                                 all(mandatory_artifacts.values()) and
                                 report['capture_status'].get('mandatory_streams', {}).get('raw_can') == 'CONNECTED')
        report['user_data_status'] = 'PASS' if user_data_pass else 'FAIL'
        report['mandatory_stream_status'] = 'PASS' if required_streams_pass else 'FAIL'
        report['status'] = 'COMPLETE' if user_data_pass and required_streams_pass and report['capture_status']['status'] == 'COMPLETE' else 'FAILED'
        if report['status'] == 'FAILED':
            report['reason'] = ('required mandatory System Core/CAL-D/Raw CAN evidence missing'
                                if user_data_pass else 'independent user-data qualification failed')
        report['component_acceptance'] = {'raw_can': 'PASS' if raw_pass else 'FAIL',
                                          'system_core': 'PASS' if core_pass else 'PARTIAL',
                                          'calibration_and_lifecycle': 'PASS' if calibration_pass else 'FAIL'}
    except ImportError as error:
        report.update(status='BLOCKED', reason=f'Pinned MDF reader unavailable: {error}')
    except (ValueError, RuntimeError, OSError, AssertionError, KeyError) as error:
        frames = traceback.extract_tb(error.__traceback__)[-4:]
        location = ' -> '.join(f'{Path(frame.filename).name}:{frame.lineno}:{frame.name}' for frame in frames)
        cause = error.__cause__ or error.__context__
        cause_location = None
        if cause is not None:
            cause_frames = traceback.extract_tb(cause.__traceback__)[-5:]
            cause_location = ' -> '.join(
                f'{Path(frame.filename).name}:{frame.lineno}:{frame.name}' for frame in cause_frames)
        report.update(status='FAILED', reason=f'{type(error).__name__} [{location}]: {error}',
                      chained_cause=(f'{type(cause).__name__} [{cause_location}]: {cause}'
                                     if cause is not None else None))
    report.update(total_wall_ns=monotonic_ns()-started,
                  runner_peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', choices=PROFILES)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--native-writer', type=Path)
    parser.add_argument('--native-can-writer', type=Path,
                        help='Pinned native Raw CAN writer required for mandatory-stream acceptance')
    parser.add_argument('--owner-profile', choices=('paced', 'autonomous'), default='paced')
    parser.add_argument('--build-profile', choices=('debug', 'release'), default='debug')
    parser.add_argument('--stage', choices=('default', 'native-mdf', 'managed', 'product'),
                        default='default', help='Autonomous native recording stage')
    parser.add_argument('--fifo-characterize', action='store_true',
                        help='Use the existing native Profile A FIFO and incremental independent row checks')
    parser.add_argument('--no-capture', action='store_true',
                        help='Measure actual accepted native Store commits with Capture disabled')
    parser.add_argument('--duration-seconds', type=int, default=DURATION // SECOND,
                        help='Real wall acquisition duration (official profiles use 60 seconds)')
    parser.add_argument('--diagnostic-channels', type=int,
                        help='Optional smaller channel count for bottleneck isolation only')
    args = parser.parse_args()
    if args.fifo_characterize and args.no_capture:
        parser.error('--fifo-characterize and --no-capture are mutually exclusive')
    if (args.fifo_characterize or args.no_capture) and args.stage != 'default':
        parser.error('FIFO/no-capture diagnostic modes cannot be combined with --stage')
    args.out.mkdir(parents=True, exist_ok=False)
    revision = subprocess.check_output(
        ['git', '-C', str(Path(__file__).resolve().parents[2]), 'rev-parse', 'HEAD'], text=True).strip()
    if args.fifo_characterize or args.no_capture:
        try:
            if args.no_capture:
                report = asyncio.run(characterize_native_without_capture(
                    args.case, args.out, args.duration_seconds, args.diagnostic_channels,
                    args.build_profile))
            else:
                report = asyncio.run(characterize_fifo(args.case, args.out, args.duration_seconds,
                                                       args.diagnostic_channels, args.build_profile))
        except (OSError, RuntimeError, ValueError, AssertionError, KeyError) as error:
            report = {'case': args.case, 'duration_requested_s': args.duration_seconds,
                      'status': 'FAIL', 'reason': str(error), 'phase': 'characterization'}
        report['tested_revision'] = revision
        report['toolchain'] = subprocess.check_output(['c++', '--version'], text=True).splitlines()[0]
        report['environment'] = {'cpu_count': os.cpu_count(),
                                 'memory_available': next((line for line in Path('/proc/meminfo').read_text().splitlines()
                                                           if line.startswith('MemAvailable:')), None),
                                 'workspace_available_bytes': os.statvfs(args.out).f_bavail *
                                 os.statvfs(args.out).f_frsize}
        (args.out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
        print(json.dumps(report, indent=2))
        return report.get('status') not in ('PASS_FUNCTIONAL_CHARACTERIZATION',
                                             'PASS_NATIVE_EXECUTION_CHARACTERIZATION')
    if args.stage in ('native-mdf', 'managed', 'product') and args.owner_profile != 'autonomous':
        parser.error('--stage requires --owner-profile autonomous')
    if args.native_writer is None:
        parser.error('--native-writer is required unless --fifo-characterize is selected')
    can_writer = args.native_can_writer.resolve(strict=True) if args.native_can_writer else None
    include_raw_can = args.stage == 'product' if args.stage != 'default' else True
    service_management = args.stage != 'native-mdf'
    report = run(args.case, args.out, args.native_writer.resolve(strict=True),
                 args.owner_profile, can_writer, args.build_profile,
                 args.duration_seconds, include_raw_can, service_management)
    report['stage'] = args.stage
    report['tested_revision'] = revision
    report['qualification_environment'] = {
        'cpu_count': os.cpu_count(),
        'writer_sha256': __import__('hashlib').sha256(args.native_writer.read_bytes()).hexdigest(),
        'raw_writer_sha256': (__import__('hashlib').sha256(can_writer.read_bytes()).hexdigest()
                              if can_writer else None),
        'available_storage_bytes': os.statvfs(args.out).f_bavail * os.statvfs(args.out).f_frsize,
    }
    print(json.dumps(report, indent=2))
    (args.out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    return report['status'] != 'COMPLETE'


if __name__ == '__main__':
    raise SystemExit(main())
