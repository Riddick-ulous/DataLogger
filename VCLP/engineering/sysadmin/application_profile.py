"""Admission for the in-process multi-application Host scheduler profile."""
import re
from core.admission.resources import RESOURCES, evaluate
from core.config_compiler.runtime_bindings import SCALAR_CODES
from engineering.sysadmin.calibration_profile import BANK_BYTES, MAX_PARAMETERS
from engineering.sysadmin.rx_profile import MAX_RX_SIGNALS
from engineering.sysadmin.task_profile import MAX_ADDITIONAL_TASKS
from engineering.sysadmin.tx_profile import TX_BUS_BUDGET

MAX_APPLICATIONS = 4
APPLICATION_FIELDS = {'core', 'period_ns', 'execution_budget_ns', 'inputs', 'output'}
OPTIONAL_APPLICATION_FIELDS = {'output_type', 'outputs'}
MAX_EXTRA_OUTPUTS = 31
DEFAULT_LOG_CHANNELS = 16
DEFAULT_LOG_RATE = 256
MAX_LOG_RATE = 4096
MAX_LOG_CHANNELS = MAX_RX_SIGNALS + MAX_APPLICATIONS * (MAX_EXTRA_OUTPUTS + 1)


def logging_limits(declaration):
    channels = declaration.get('log_channel_limit', DEFAULT_LOG_CHANNELS)
    rate = declaration.get('log_rate_limit', DEFAULT_LOG_RATE)
    if type(channels) is not int or not 1 <= channels <= MAX_LOG_CHANNELS:
        raise ValueError('Logging channel budget outside the authored Host envelope')
    if type(rate) is not int or not 1 <= rate <= MAX_LOG_RATE:
        raise ValueError('Logging rate budget outside the authored Host envelope')
    return {'channel_limit': channels, 'rate_limit': rate}


def extra_outputs(items):
    if not isinstance(items, list) or len(items) > MAX_EXTRA_OUTPUTS:
        raise ValueError('Additional output count exceeds the authored profile')
    for item in items:
        if (not isinstance(item, dict) or set(item) != {'token', 'name', 'kind'}
                or not isinstance(item['token'], str) or not re.fullmatch(r'[A-Z][A-Z_0-9]{0,23}', item['token'])
                or not isinstance(item['name'], str) or not item['name'].strip() or len(item['name']) > 64):
            raise ValueError('Invalid authored output binding')
        output_type({'output_type': item['kind']})
    return items


def output_type(app):
    kind = app.get('output_type', 'f64')
    if not isinstance(kind, str) or kind not in SCALAR_CODES:
        raise ValueError('Authored application output requires a Catalog scalar type')
    if kind in ('f32', 'f64'):
        return {'kind': kind, 'allow_nan': False, 'allow_inf': False}
    return {'kind': kind}


def validate_applications(applications, period, core, input_names, primary_outputs=(), *, distributed=False):
    if not isinstance(applications, list) or len(applications) >= MAX_APPLICATIONS:
        raise ValueError('Host application count exceeds the admitted profile')
    # Dependency order agrees with HostScheduler ordering for coincident releases.
    producers = {name: 0 for name in input_names} | {'OUTPUT': core}
    outputs = {'App.Output', 'App.Gain', 'CAN.Input', *(
        f'CAN.Input{index}' for index in range(2, len(input_names) + 1))}
    reserved = {'GAIN', *(f'AUX_{index}' for index in range(1, MAX_APPLICATIONS))}

    def add_outputs(items, producer):
        for item in extra_outputs(items):
            if item['token'] in producers or item['token'] in reserved or item['name'] in outputs:
                raise ValueError('Duplicate or reserved authored output binding')
            outputs.add(item['name'])
            producers[item['token']] = producer

    add_outputs(list(primary_outputs), core)
    consumers = []
    for index, app in enumerate(applications, 1):
        if not isinstance(app, dict) or not APPLICATION_FIELDS <= app.keys() <= APPLICATION_FIELDS | OPTIONAL_APPLICATION_FIELDS:
            raise ValueError('Invalid authored application profile')
        output_type(app)
        app_core, interval, budget = (app[key] for key in ('core', 'period_ns', 'execution_budget_ns'))
        if (type(app_core) is not int or not 0 <= app_core < 4
                or type(interval) is not int or not period <= interval <= 1_000_000_000 or interval % period
                or type(budget) is not int or not 1 <= budget <= interval):
            raise ValueError('Application period must be an admitted multiple of the primary period')
        inputs, output = app['inputs'], app['output']
        if (not isinstance(inputs, list) or not inputs
                or any(not isinstance(key, str) for key in inputs) or len(inputs) != len(set(inputs))):
            raise ValueError('Application input or coincident-release dependency is not admitted')
        consumers.append((app_core, inputs, dict(producers)))
        if not isinstance(output, str) or not output.strip() or len(output) > 64 or output in outputs:
            raise ValueError('Application output needs a distinct Catalog name')
        outputs.add(output)
        producers[f'AUX_{index}'] = app_core
        add_outputs(app.get('outputs', []), app_core)
    for app_core, inputs, preceding in consumers:
        for key in inputs:
            if key in preceding and preceding[key] <= app_core:
                continue
            if (distributed and key not in input_names and key in producers
                    and producers[key] // 2 != app_core // 2):
                continue
            raise ValueError('Application input or coincident-release dependency is not admitted')


def source_file(root, source):
    path = (root / source).resolve()
    if not path.is_relative_to(root) or path.suffix not in {'.c', '.cpp', '.cc'}:
        raise ValueError('Choose a C or C++ source inside the project directory')
    return path


def task_profiles(core, period, budget, applications):
    return [{'id': 'App', 'core': str(core), 'period_ns': period, 'execution_budget_ns': budget},
            *({'id': f'App{index}', 'core': str(app['core']), 'period_ns': app['period_ns'],
               'execution_budget_ns': app['execution_budget_ns']}
              for index, app in enumerate(applications, 1))]


def admit_resources(resources):
    capacities = dict.fromkeys(RESOURCES, 0)
    capacities.update(can_bits_per_second=4 * TX_BUS_BUDGET, stack_bytes=4096 * (MAX_APPLICATIONS + MAX_ADDITIONAL_TASKS),
                      signal_store_bytes=(MAX_RX_SIGNALS + MAX_APPLICATIONS * (MAX_PARAMETERS + MAX_EXTRA_OUTPUTS + 1)) * 64,
                      recording_queue_bytes=8192, measurement_slots=MAX_RX_SIGNALS + MAX_APPLICATIONS * (MAX_EXTRA_OUTPUTS + 1),
                      telemetry_slots=MAX_RX_SIGNALS + MAX_APPLICATIONS * (MAX_EXTRA_OUTPUTS + 1), calibration_bank_bytes=BANK_BYTES * (MAX_APPLICATIONS + MAX_ADDITIONAL_TASKS))
    admission = evaluate({'capacity': capacities, 'mandatory_system': dict.fromkeys(RESOURCES, 0),
                          'core_budget_ppm': dict.fromkeys(map(str, range(4)), 1_000_000)}, resources)
    if not admission['admitted']:
        raise ValueError(f'Host project resource admission failed: {admission["rejections"]}')
