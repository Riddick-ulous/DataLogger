"""Read-only validation of WP5.02 runner reports; not a qualification decision."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import runpy
import sys


STATES = ('pass', 'fail', 'skip', 'blocked')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f'duplicate JSON key: {key}')
        result[key] = value
    return result


def load_json(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_object)


def hex_digest(value, size):
    return isinstance(value, str) and re.fullmatch(f'[0-9a-f]{{{size}}}', value) is not None


def artifact_path(root, name):
    require(isinstance(name, str) and name and '\\' not in name and ':' not in name,
            'invalid artifact path')
    path = PurePosixPath(name)
    require(not path.is_absolute() and all(p not in ('', '.', '..') for p in name.split('/')),
            f'unsafe artifact path: {name}')
    resolved = root.joinpath(*path.parts)
    require(resolved.resolve().is_relative_to(root.resolve()) and resolved.is_file(),
            f'missing or escaping artifact: {name}')
    require(not any(root.joinpath(*path.parts[:i]).is_symlink()
                    for i in range(1, len(path.parts) + 1)), f'symlink artifact: {name}')
    return resolved


def verify_artifacts(root, artifacts):
    require(isinstance(artifacts, dict), 'artifacts must be an object')
    for name, digest in artifacts.items():
        require(hex_digest(digest, 64), f'invalid SHA-256: {name}')
        with artifact_path(root, name).open('rb') as stream:
            require(hashlib.file_digest(stream, 'sha256').hexdigest() == digest,
                    f'artifact hash mismatch: {name}')


def validate(report, root, expected_commit, manifest):
    require(isinstance(report, dict) and type(report.get('schema_version')) is int
            and report['schema_version'] == 1 and type(report.get('runner_version')) is int
            and report['runner_version'] == 1, 'unsupported runner report schema')
    require(hex_digest(expected_commit, 40) and report.get('runner_commit') == expected_commit,
            'runner commit differs from expected revision')
    for key in ('python_version', 'platform', 'machine'):
        require(isinstance(report.get(key), str) and report[key].strip(), f'missing {key}')
    require(type(report.get('seed')) is int, 'invalid report seed')
    require(report.get('manifest_sha256') == hashlib.sha256(manifest.read_bytes()).hexdigest(),
            'manifest hash mismatch')
    # Use the authoritative runner manifest admission, not a second schema.
    load_cases = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tests/runner/run.py"))["load_cases"]
    cases = load_cases(load_json(manifest))
    results = report.get('results')
    require(isinstance(results, list) and len(results) == len(cases), 'result count mismatch')
    counts = dict.fromkeys(STATES, 0)
    for case, result in zip(cases, results):
        require(isinstance(result, dict), 'result must be an object')
        ident = case['id']
        for key in ('id', 'target', 'command'):
            require(result.get(key) == case[key], f'{ident}: {key} mismatch')
        require(type(result.get('seed')) is int and result['seed'] == report['seed'],
                f'{ident}: seed mismatch')
        status = result.get('status')
        require(isinstance(status, str) and status in STATES, f'{ident}: unknown status')
        counts[status] += 1
        require('exit_code' in result, f'{ident}: missing exit code')
        code = result['exit_code']
        artifacts = result.get('artifacts')
        require(isinstance(artifacts, dict), f'{ident}: missing artifacts')
        if case['target'] == 'hil':
            require(status == 'blocked', f'{ident}: current runner cannot qualify HiL')
        elif 'skip_reason' in case:
            require(status == 'skip' and result.get('reason') == case['skip_reason'],
                    f'{ident}: configured skip not preserved')
        else:
            require(status in ('pass', 'fail'), f'{ident}: unexpected nonexecution')
        if status in ('skip', 'blocked'):
            require(code is None and not artifacts and 'log' not in result
                    and isinstance(result.get('reason'), str) and result['reason'].strip(),
                    f'{ident}: invalid nonexecution evidence')
        else:
            require((type(code) is int and (code == 0) == (status == 'pass'))
                    or (status == 'fail' and code is None and isinstance(result.get('reason'), str)
                        and result['reason'].strip()), f'{ident}: status/exit mismatch')
            log = f'{ident}/output.log'
            require(result.get('log') == log and log in artifacts, f'{ident}: missing hashed log')
            require(all(name.startswith(ident + '/') for name in artifacts),
                    f'{ident}: artifact outside case directory')
            verify_artifacts(root, artifacts)
    claimed = report.get('counts')
    require(isinstance(claimed, dict) and all(type(n) is int for n in claimed.values())
            and claimed == counts, 'reported counts differ from case results')
    code = 1 if counts['fail'] else 2 if counts['blocked'] or not counts['pass'] else 0
    require(type(report.get('exit_code')) is int and report['exit_code'] == code,
            'report exit code mismatch')
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--expected-commit', required=True)
    args = parser.parse_args()
    try:
        counts = validate(load_json(args.report), args.report.parent,
                          args.expected_commit, args.manifest)
    except (ValueError, OSError) as exc:
        print(f'INVALID EVIDENCE: {exc}', file=sys.stderr)
        return 2
    print(json.dumps({'evidence_valid': True, 'reported_counts': counts,
                      'qualification_decision': 'NOT_EVALUATED'}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
