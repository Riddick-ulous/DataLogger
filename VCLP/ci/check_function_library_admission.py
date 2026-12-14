#!/usr/bin/env python3
"""Exercise the existing WP1.10 admission contract with a declared HOST example.

This is not a deployment admission result. Execution and stack budgets are
explicit synthetic declarations, not derived from library host timings.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.admission.resources import RESOURCES, evaluate


def check(manifest):
    if manifest['scope'] != 'HOST_EVIDENCE_NOT_TARGET_ADMISSION':
        raise ValueError('only the host evidence manifest is supported')
    if manifest['target']['wcet_ns'] is not None or manifest['target']['physical_wcet_verified']:
        raise ValueError('unexpected physical timing claim')
    kf = manifest['host_sizes']['FL05']
    state = kf['state_bytes']['f64'] + kf['diagnostics_bytes']['f64']
    workspace = kf['scratch_bytes']
    capacity = dict.fromkeys(RESOURCES, 0)
    mandatory = dict.fromkeys(RESOURCES, 0)
    resources = dict.fromkeys(RESOURCES, 0)
    # Synthetic budget for a single host filter instance. Persistent diagnostics
    # count towards state; reusable calculation scratch counts once.
    resources.update(state_bytes=state, workspace_bytes=workspace, stack_bytes=8192)
    mandatory.update(state_bytes=256, workspace_bytes=128, stack_bytes=4096)
    for key in RESOURCES:
        capacity[key] = mandatory[key] + resources[key]
    profile = {'capacity': capacity, 'mandatory_system': mandatory, 'core_budget_ppm': {'host': 100000}}
    task = {'id': 'host-kalman-example', 'core': 'host', 'period_ns': 1000000, 'execution_budget_ns': 100000}
    result = {}
    for name, changes, task_changes, expected in (
        ('exact_fit', {}, {}, []),
        ('state_exhausted', {'state_bytes': state + 1}, {}, ['CAPACITY_EXCEEDED:state_bytes']),
        ('workspace_exhausted', {'workspace_bytes': workspace + 1}, {}, ['CAPACITY_EXCEEDED:workspace_bytes']),
        ('cpu_exhausted', {}, {'execution_budget_ns': 100001}, ['CPU_BUDGET_EXCEEDED:host']),
    ):
        demand = {'resources': {**resources, **changes}, 'tasks': [{**task, **task_changes}]}
        verdict = evaluate(profile, demand)
        if verdict['rejections'] != expected or verdict['admitted'] != (not expected) or verdict['physical_timing'] != 'UNKNOWN':
            raise RuntimeError(f'{name}: unexpected admission verdict {verdict}')
        result[name] = {'admitted': verdict['admitted'], 'rejections': verdict['rejections'], 'physical_timing': verdict['physical_timing']}
    return {'status': 'PASS', 'scope': 'synthetic host declared budget only', 'profile': profile,
            'demand': {'resources': resources, 'tasks': [task]}, 'cases': result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=ROOT / 'architecture/verification/function_library/resource-manifest.json')
    args = parser.parse_args()
    print(json.dumps(check(json.loads(args.manifest.read_text(encoding='utf-8'))), indent=2))


if __name__ == '__main__':
    main()
