"""WP1.10 integer resource budgets for a declared host/deployment profile."""

from fractions import Fraction


RESOURCES = (
    'state_bytes', 'stack_bytes', 'workspace_bytes', 'signal_store_bytes', 'ipc_bytes',
    'can_bits_per_second', 'ethernet_bits_per_second', 'capture_bytes_per_second',
    'recording_bytes_per_second', 'recording_queue_bytes', 'calibration_bank_bytes',
    'calibration_scratch_bytes', 'journal_bytes', 'measurement_slots', 'telemetry_slots',
)


def _natural(value):
    return type(value) is int and 0 <= value < 2**63


def _quantities(value):
    if (not isinstance(value, dict) or set(value) != set(RESOURCES)
            or not all(_natural(n) for n in value.values())):
        raise ValueError('Resource vector must supply every named capacity as an integer')
    return value


def evaluate(profile, demand):
    """Report necessary declared-budget checks and unqualified physical timing."""
    capacities = _quantities(profile['capacity'])
    mandatory = _quantities(profile['mandatory_system'])
    requested = _quantities(demand['resources'])
    totals = {}
    rejected = []
    for key in RESOURCES:
        used = mandatory[key] + requested[key]
        totals[key] = {'capacity': capacities[key], 'mandatory': mandatory[key], 'requested': requested[key], 'used': used}
        if used > capacities[key]:
            rejected.append(f'CAPACITY_EXCEEDED:{key}')
    cores = profile['core_budget_ppm']
    if (not isinstance(cores, dict) or not cores or any(not isinstance(key, str) or not _natural(n)
                                                       or not 1 <= n <= 1_000_000 for key, n in cores.items())):
        raise ValueError('Invalid CPU budget profile')
    loads = {core: Fraction(0) for core in sorted(cores)}
    tasks = demand['tasks']
    if not isinstance(tasks, list) or len(tasks) > 1024:
        raise ValueError('Invalid task list')
    seen = set()
    for task in tasks:
        if not isinstance(task, dict) or set(task) != {'id', 'core', 'period_ns', 'execution_budget_ns'}:
            raise ValueError('Invalid task declaration')
        name, core = task['id'], task['core']
        period, budget = task['period_ns'], task['execution_budget_ns']
        if (not isinstance(name, str) or not name or name in seen or not isinstance(core, str)
                or core not in cores or not _natural(period) or period == 0 or not _natural(budget) or budget == 0):
            raise ValueError('Invalid task identity, core, period or execution budget')
        seen.add(name)
        if budget > period:
            rejected.append(f'EXECUTION_BUDGET_EXCEEDS_PERIOD:{name}')
        loads[core] += Fraction(budget * 1_000_000, period)
    cpu = {}
    for core, load in loads.items():
        ceiling = -(-load.numerator // load.denominator)
        cpu[core] = {'capacity_ppm': cores[core], 'used_ppm_ceiling': ceiling}
        if load > cores[core]:
            rejected.append(f'CPU_BUDGET_EXCEEDED:{core}')
    return {'admitted': not rejected, 'rejections': sorted(rejected), 'resources': totals, 'cores': cpu,
            'physical_timing': 'UNKNOWN', 'scope': 'DECLARED_BUDGET'}
