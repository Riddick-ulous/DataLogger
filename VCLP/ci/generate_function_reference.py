#!/usr/bin/env python3
"""Expand the frozen FL01–FL07 public declaration macros; no execution engine."""
import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    'math.h': ('FL01', 'README.md', 'test_unit.c'),
    'signal.h': ('FL01', 'README.md', 'test_unit.c'),
    'statistics.h': ('FL02', 'FL02.md', 'test_fl02.c'),
    'events.h': ('FL02', 'FL02.md', 'test_fl02.c'),
    'filters.h': ('FL03', 'FL03.md', 'test_fl03.c'),
    'control.h': ('FL04', 'FL04.md', 'test_fl04.c'),
    'estimation.h': ('FL05', 'FL05.md', 'test_fl05.c'),
    'engineering.h': ('FL06', 'FL06.md', 'test_fl06.c'),
    'conditioning.h': ('FL07', 'FL07.md', 'test_fl07.c'),
}
DECL = re.compile(r'\b((?:vclp_fn_status_t|size_t)\s+(vclp_fn_\w+)\s*\([^;{}]*\))\s*;')
MACRO = re.compile(r'^#define (\w+)\(T,\s*S\)\s+(.*)$', re.M)


def normalize(signature):
    return ' '.join(signature.split()) + ';'


def declarations(source):
    return {name: normalize(sig) for sig, name in DECL.findall(source)}


def expand(source):
    source = re.sub(r'/\*.*?\*/|//[^\n]*', '', source, flags=re.S)
    source = source.replace('\\\n', ' ')
    macros = MACRO.findall(source)
    source = MACRO.sub('', source)
    for name, body in macros:
        calls = re.compile(r'^' + name + r'\((float|double),\s*(f32|f64)\);?$', re.M)
        def substitute(match):
            value = re.sub(r'\bT\b', match[1], body)
            value = re.sub(r'\bS\b', match[2], value)
            return value.replace('##', '').strip().rstrip(';') + ';'
        source, n = calls.subn(substitute, source)
        if n != 2:
            raise ValueError(f'{name}: expected two typed declarations, got {n}')
    return source


def build(library):
    families, seen = [], set()
    for header, (increment, contract, example) in GROUPS.items():
        path = library / 'include/vclp/functions' / header
        funcs = declarations(expand(path.read_text(encoding='utf-8')))
        if not funcs or seen.intersection(funcs):
            raise ValueError(f'empty or overlapping public declarations: {header}')
        seen.update(funcs)
        families.append({'header': 'include/vclp/functions/' + header, 'increment': increment,
                         'contract': contract, 'example': 'tests/' + example,
                         'functions': [{'name': name, 'profile': 'f32' if name.endswith('_f32') else 'f64' if name.endswith('_f64') else 'shared',
                                        'signature': funcs[name]} for name in sorted(funcs)]})
    return {'schema_version': 1, 'source_revision': 'a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493',
            'library_version': '0.7.0', 'function_count': len(seen), 'families': families}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', type=Path, default=ROOT / 'sdk/functions')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--verify-cc', action='append', default=[], help='GCC/Clang executable; compare every expanded declaration with the C preprocessor')
    args = parser.parse_args()
    data = build(args.library)
    actual = {f['name']: f['signature'] for family in data['families'] for f in family['functions']}
    for cc in args.verify_cc:
        preprocessed = subprocess.check_output([cc, '-E', '-P', '-x', 'c', '-I'+str(args.library / 'include'), '-'],
                                               input='#include "vclp/functions/functions.h"\n', text=True)
        expected = declarations(preprocessed)
        if actual != expected:
            raise ValueError(f'{cc}: declaration mismatch: missing={expected.keys()-actual.keys()}, extra={actual.keys()-expected.keys()}, differing={[n for n in actual.keys() & expected.keys() if actual[n]!=expected[n]]}')
    encoded = json.dumps(data, indent=2, ensure_ascii=True) + '\n'
    if args.check:
        if args.output.read_text(encoding='utf-8') != encoded:
            raise ValueError('function reference is stale')
    else:
        args.output.write_text(encoded, encoding='utf-8')
    print(f'{data["function_count"]} public declarations; {len(data["families"])} header families; {len(args.verify_cc)} preprocessor comparisons')


if __name__ == '__main__':
    main()
