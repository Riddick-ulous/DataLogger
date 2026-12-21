"""Persistent startup and recording choices for admitted local projects."""

import re

from services.logging.rules import compile_rules
from services.storage.retention import RetentionProfile


def validate_operation(profile, catalog, outputs, *, active_cell=False):
    if not isinstance(profile, dict) or not profile.keys() <= {'initial_dataset', 'auto_record'}:
        raise ValueError('Invalid authored operation profile')
    if 'initial_dataset' in profile:
        name = profile['initial_dataset']
        if not isinstance(name, str) or re.fullmatch(r'[A-Za-z0-9_-]{1,48}', name) is None:
            raise ValueError('Invalid initial Dataset name')
    if 'auto_record' not in profile:
        return
    record = profile['auto_record']
    if (not isinstance(record, dict) or 'prefix' not in record or
            not record.keys() <= {'prefix', 'retention', 'trigger_rules', 'record_lookups'} or
            not isinstance(record['prefix'], str) or re.fullmatch(r'[A-Za-z0-9_-]{1,15}', record['prefix']) is None):
        raise ValueError('Invalid automatic recording profile')
    lookups = record.get('record_lookups', False)
    if type(lookups) is not bool or lookups and not active_cell:
        raise ValueError('Lookup recording requires admitted Active Cell support')
    if 'retention' in record:
        RetentionProfile.parse(record['retention'])
    if 'trigger_rules' in record:
        if 'retention' not in record:
            raise ValueError('Automatic trigger rules require retention')
        compile_rules(record['trigger_rules'], catalog, outputs)


def compile_operation(profile, catalog, tokens, *, active_cell=False):
    outputs = {identity: catalog.handle(identity).index for identity in tokens.values()}
    if isinstance(profile, dict) and isinstance(record := profile.get('auto_record'), dict):
        rules = record.get('trigger_rules')
        if isinstance(rules, list):
            converted = []
            for rule in rules:
                if isinstance(rule, dict) and isinstance(key := rule.get('condition'), str):
                    rule = rule | {'condition': tokens.get(key, key)}
                converted.append(rule)
            profile = profile | {'auto_record': record | {'trigger_rules': converted}}
    validate_operation(profile, catalog, outputs, active_cell=active_cell)
    return profile
