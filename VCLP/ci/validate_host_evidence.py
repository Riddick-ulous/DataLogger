"""Validate ci/run_host.py report against its archived JUnit and artifacts."""
import argparse
import json
from pathlib import Path
import sys
from xml.etree.ElementTree import ParseError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ci.run_host import summarize_junit
from ci.validate_runner_evidence import artifact_path, hex_digest, load_json, require, verify_artifacts

JUNIT = 'out/host/ctest.xml'
CONFIGURES = ([], ['-DVCLP_ENABLE_FUNCTION_LIBRARY=OFF'],
              ['-DVCLP_FN_LINK_PROBES=ON', '-DVCLP_FN_REG16_NATIVE_PREFIX=ON', '-DVCLP_FN_REG16_MDF=ON'])


def validate(report, root, expected_commit):
    require(isinstance(report, dict) and report.get('target') == 'host', 'not a host report')
    require(hex_digest(expected_commit, 40) and report.get('commit') == expected_commit,
            'host commit differs from expected revision')
    for key in ('platform', 'machine'):
        require(isinstance(report.get(key), str) and report[key].strip(), f'missing {key}')
    changes = report.get('working_tree_changes')
    require(isinstance(changes, list) and all(isinstance(item, str) for item in changes),
            'missing working-tree state')
    outcome = report.get('outcome')
    require(outcome in ('pass', 'fail'), 'invalid host outcome')
    steps = report.get('steps')
    require(isinstance(steps, list) and len(steps) <= 3, 'invalid build steps')
    codes = []
    for index, step in enumerate(steps):
        require(isinstance(step, dict) and type(step.get('exit_code')) is int, 'invalid step exit')
        argv = step.get('command')
        require(isinstance(argv, list) and all(isinstance(arg, str) for arg in argv), 'invalid argv')
        if index == 0:
            require(argv[:3] == ['cmake', '--preset', 'host'] and argv[3:] in CONFIGURES,
                    'unexpected configure command')
        elif index == 1:
            require(argv == ['cmake', '--build', '--preset', 'host'], 'unexpected build command')
        else:
            require(len(argv) == 5 and argv[:4] == ['ctest', '--preset', 'host', '--output-junit']
                    and argv[4].replace('\\', '/').endswith('/' + JUNIT), 'unexpected test command')
        require(not any(codes), 'steps executed after nonzero exit')
        codes.append(step['exit_code'])
    artifacts = report.get('artifacts')
    verify_artifacts(root, artifacts)
    summary = None
    if 'ctest' in report or JUNIT in artifacts:
        require(JUNIT in artifacts and 'ctest' in report and len(steps) == 3,
                'unbound JUnit evidence')
        summary = summarize_junit(artifact_path(root, JUNIT))
        claimed = report['ctest']
        require(isinstance(claimed, dict) and isinstance(claimed.get('counts'), dict)
                and all(type(n) is int for n in claimed['counts'].values())
                and claimed == summary, 'JUnit results differ from report')
    if outcome == 'pass':
        require(codes == [0, 0, 0] and 'error' not in report and summary is not None,
                'host pass lacks completed execution')
        require(isinstance(report.get('toolchain'), dict) and report['toolchain'], 'missing toolchain')
        require(summary['counts']['pass'] > 0 and summary['counts']['fail'] == 0,
                'host pass lacks passing tests or includes failures')
    else:
        require(any(codes) or isinstance(report.get('error'), str) and report['error'].strip()
                or summary is not None and summary['counts']['fail'] > 0,
                'host failure has no recorded failure reason')
    return {'evidence_valid': True, 'reported_outcome': outcome,
            'reported_counts': summary['counts'] if summary else None,
            'working_tree_changes': changes, 'qualification_decision': 'NOT_EVALUATED'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('--artifact-root', required=True, type=Path)
    parser.add_argument('--expected-commit', required=True)
    args = parser.parse_args()
    try:
        result = validate(load_json(args.report), args.artifact_root, args.expected_commit)
    except (ValueError, OSError, KeyError, ParseError) as exc:
        print(f'INVALID EVIDENCE: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
