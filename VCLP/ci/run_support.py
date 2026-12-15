"""Run isolated VCLP support tests with machine-readable evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
PIN = '3.12.14'
SUITES = (('evidence', 'tests/infrastructure', 'test_*evidence*.py'),
          ('support', 'tests/support', 'test_*.py'))
STATES = ('PASS', 'FAIL', 'SKIP', 'BLOCKED', 'NOT_RUN')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def source_identity(root, base):
    try:
        def git(*args):
            return subprocess.check_output(['git', *args], cwd=root, text=True,
                                           stderr=subprocess.DEVNULL).strip()
        head = git('rev-parse', 'HEAD')
        changes = git('status', '--porcelain', '--untracked-files=all', '--', '.').splitlines()
        return {'commit': head, 'working_tree_changes': changes, 'mode': 'git'}
    except (OSError, subprocess.CalledProcessError):
        return {'commit': None, 'declared_base': base, 'mode': 'materialized_files'}


def worker(directory, pattern, result_path):
    """Use unittest's actual result object, never parse its human-readable log."""
    suite = unittest.defaultTestLoader.discover(directory, pattern=pattern)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    failed = len(result.failures) + len(result.errors) + len(result.unexpectedSuccesses)
    skipped = len(result.skipped) + len(result.expectedFailures)
    # Subtest failures can exceed testsRun; don't infer passing counts from those.
    # Count distinct parent test IDs for failed/skipped subtests.
    def parent_id(test):
        return getattr(test, 'test_case', test).id()
    bad = {parent_id(t) for t, _ in result.failures + result.errors}
    bad.update(parent_id(t) for t in result.unexpectedSuccesses)
    skipped_ids = {parent_id(t) for t, _ in result.skipped + result.expectedFailures} - bad
    counts = dict.fromkeys(STATES, 0)
    counts['FAIL'] = len(bad)
    counts['SKIP'] = len(skipped_ids)
    counts['PASS'] = max(0, result.testsRun - len(bad | skipped_ids))
    status = ('FAIL' if failed or not result.testsRun else
              'SKIP' if skipped or not counts['PASS'] else 'PASS')
    result_path.write_text(json.dumps({'status': status, 'tests_run': result.testsRun,
                                       'counts': counts}, indent=2) + '\n')
    return 0 if status == 'PASS' else 1 if status == 'FAIL' else 2


def run(root, out, base=None, timeout=180):
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    identity = source_identity(root, base)
    # Hash all materialized Python and DBC sources, not just test files.
    identity['sha256'] = {p.relative_to(root).as_posix(): digest(p)
                          for p in sorted(root.rglob('*')) if p.is_file() and not p.is_symlink()
                          and p.suffix in ('.py', '.dbc')
                          and not {'build', 'out', '.venv', '__pycache__', '.git'}.intersection(p.relative_to(root).parts)
                          and not p.is_relative_to(out)}
    report = {'schema_version': 1, 'scope': 'isolated_support', 'source': identity,
              'python_version': platform.python_version(), 'platform': platform.platform(),
              'pinned_python_version': PIN,
              'full_vclp_host': 'NOT_RUN', 'physical_target': 'NOT_RUN',
              'qualification_decision': 'NOT_EVALUATED', 'steps': []}
    total = dict.fromkeys(STATES, 0)
    for name, directory, pattern in SUITES:
        command = [sys.executable, '-B', str(root / 'ci/run_support.py'), '--worker',
                   directory, pattern, str(out / (name + '.json'))]
        step = {'name': name, 'command': command, 'cwd': str(root), 'exit_code': None}
        started = time.monotonic()
        log = out / (name + '.log')
        with log.open('wb') as stream:
            try:
                rc = subprocess.run(command, cwd=root, stdout=stream, stderr=subprocess.STDOUT,
                                    timeout=timeout, env=dict(os.environ, PYTHONPATH=str(root)))
                step['exit_code'] = rc.returncode
                result = json.loads((out / (name + '.json')).read_text())
                step.update(result)
                if rc.returncode != {'PASS': 0, 'FAIL': 1, 'SKIP': 2}[result['status']]:
                    raise ValueError('worker status/exit mismatch')
            except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
                step.update(status='BLOCKED' if step['exit_code'] is None else 'FAIL',
                            counts=dict.fromkeys(STATES, 0), tests_run=None, reason=str(exc))
        step.update(duration_seconds=round(time.monotonic() - started, 6),
                    log=log.name, log_sha256=digest(log))
        for state in STATES:
            total[state] += step['counts'][state]
        report['steps'].append(step)
    statuses = {step['status'] for step in report['steps']}
    status = next((state for state in ('FAIL', 'BLOCKED', 'NOT_RUN', 'SKIP') if state in statuses), 'PASS')
    report['observed_suite_status'] = status
    if identity['mode'] != 'git' and status == 'PASS':
        status = 'BLOCKED'  # A partial tree cannot establish complete support coverage.
    report['pinned_python_regression'] = status if platform.python_version() == PIN else 'NOT_RUN'
    report.update(status=status, counts=total, exit_code=0 if status == 'PASS' else 1 if status == 'FAIL' else 2)
    (out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    return report['exit_code']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--declared-base', help='base reference of a partial materialization; not a verified checkout')
    parser.add_argument('--worker', nargs=3, metavar=('DIRECTORY', 'PATTERN', 'RESULT'))
    args = parser.parse_args()
    if args.worker:
        return worker(args.worker[0], args.worker[1], Path(args.worker[2]))
    if args.out is None:
        parser.error('--out required')
    return run(ROOT, args.out, args.declared_base)


if __name__ == '__main__':
    raise SystemExit(main())
