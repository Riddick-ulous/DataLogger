"""Bounded authored cyclic tasks sharing an application lifecycle."""

import json
from math import gcd

from core.config_compiler.runtime_bindings import compile_task_bindings


MAX_ADDITIONAL_TASKS = 8
MIN_OWNER_TICK_NS = 1_000_000


def task_bindings(tasks, *, catalog, signals, inputs, applications, outputs, parameters, layouts, resources):
    if not isinstance(tasks, list) or len(tasks) > MAX_ADDITIONAL_TASKS:
        raise ValueError('Additional task count exceeds admission')
    seen, moved, rows = set(), set(), []
    tick = resources[0]['period_ns']
    for task in tasks:
        if not isinstance(task, dict) or set(task) != {
                'id', 'application', 'period_ns', 'execution_budget_ns', 'inputs', 'outputs'}:
            raise ValueError('Invalid authored task declaration')
        task_id, app = task['id'], task['application']
        period, budget = task['period_ns'], task['execution_budget_ns']
        if (type(task_id) is not int or not 32 <= task_id <= 65535 or task_id in seen
                or type(app) is not int or not 0 <= app <= len(applications)
                or type(period) is not int or not MIN_OWNER_TICK_NS <= period <= 1_000_000_000
                or type(budget) is not int or not 1 <= budget <= period):
            raise ValueError('Invalid authored task identity, period or budget')
        allowed = set(inputs if app == 0 else applications[app - 1]['inputs']) | set(outputs[app])
        selected, writes = task['inputs'], task['outputs']
        if (not isinstance(selected, list) or not isinstance(writes, list) or not writes
                or any(not isinstance(key, str) for key in selected + writes)
                or not set(selected) <= allowed or not set(writes) <= set(outputs[app][1:])
                or len(set(selected)) != len(selected) or len(set(writes)) != len(writes)
                or moved.intersection(writes)):
            raise ValueError('Task inputs or single-writer output bindings are outside the owning application')
        seen.add(task_id)
        moved.update(writes)
        tick = gcd(tick, period)
        owner = resources[app]['id']
        keys = parameters[owner]
        rows.append(task | {'core': int(resources[app]['core']), 'bindings': json.loads(compile_task_bindings(
            catalog, 1, app + 1, owner, inputs=[signals[key] for key in selected],
            outputs=[signals[key] for key in writes], parameters=keys,
            structured={key: layouts[key] for key in keys if key in layouts}))})
    if tasks and tick < MIN_OWNER_TICK_NS:
        raise ValueError('Authored task periods exceed the admitted Host owner cadence')
    return rows, moved, tick


def task_resources(tasks):
    return [{'id': f'Task{item["id"]}', 'core': str(item['core']), 'period_ns': item['period_ns'],
             'execution_budget_ns': item['execution_budget_ns']} for item in tasks]
