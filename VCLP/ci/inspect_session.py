"""Inspect exported committed recording metadata; no synthetic MDF verification."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.session.library import open_session, read_object, verified_file

DIGEST = re.compile(r'[0-9a-f]{64}')


def inspect(root, *, expected_datasets=(), catalog_path=None, read_mdf=False):
    root = Path(root)
    session = open_session(root)
    findings = []
    plans = []
    if 'plan_sha256' in session.manifest:
        plans.append((root / 'capture-plan.json', session.manifest['plan_sha256']))
    for entry in session.manifest['segments']:
        if 'plan_sha256' in entry:
            plans.append(((root / entry['name']).with_suffix('.plan.json'), entry['plan_sha256']))
    references = set(expected_datasets)
    plan_results = {}
    for path, digest in plans:
        try:
            plan = read_object(verified_file(path, digest))
            revisions = plan.get('revision_references', {})
            if not isinstance(revisions, dict):
                raise ValueError('invalid revision references')
            references.update(revisions)
            plan_results[path.name] = 'VERIFIED_BYTES'
        except (ValueError, OSError, TypeError) as error:
            plan_results[path.name] = 'INVALID'
            findings.append({'artifact': path.name, 'error': str(error)})
    available = {m[1] for path in root.iterdir() if (m := re.fullmatch(r'dataset-([0-9a-f]{64})\.json', path.name))}
    datasets = {}
    for digest in sorted(references | available):
        try:
            session.dataset(digest)
            datasets[digest] = 'VERIFIED_JSON_BYTES'
        except (ValueError, OSError, TypeError) as error:
            datasets[digest] = 'INVALID_OR_MISSING'
            findings.append({'artifact': 'dataset-' + digest + '.json', 'error': str(error)})
    for path in sorted(root.glob('deployment-*.json')):
        try:
            match = re.fullmatch(r'deployment-([0-9a-f]{64})\.json', path.name)
            if not match:
                raise ValueError('invalid deployment artifact name')
            read_object(verified_file(path, match[1]))
        except (ValueError, OSError) as error:
            findings.append({'artifact': path.name, 'error': str(error)})
    calibration = {'status': 'NOT_RUN', 'segments': {}}
    if plans:
        if catalog_path is None and isinstance(session.manifest.get('catalog_sha256'), str):
            identity = session.manifest['catalog_sha256']
            if DIGEST.fullmatch(identity):
                catalog_path = root / f'catalog-{identity}.json'
        if catalog_path is None:
            calibration['status'] = 'BLOCKED_NO_CATALOG'
        else:
            from core.catalog.catalog import Catalog
            from services.mdf.native_calibration import resolve_calibration
            catalog_path = Path(catalog_path)
            if catalog_path.is_symlink():
                raise ValueError('unsafe Catalog path')
            # Native resolver compares the canonical Catalog hash against the verified plan.
            catalog = Catalog.load(catalog_path.read_bytes(), 0)
            for name in session.scan['complete']:
                try:
                    resolve_calibration(root, name, catalog)
                    calibration['segments'][name] = 'VERIFIED_REFERENCES'
                except (ValueError, OSError, TypeError, KeyError) as error:
                    calibration['segments'][name] = 'INVALID'
                    findings.append({'artifact': name, 'error': str(error)})
            calibration['status'] = ('FAIL' if 'INVALID' in calibration['segments'].values() else
                                     'VERIFIED_REFERENCES' if calibration['segments'] else 'NOT_RUN')
    mdf = {'status': 'NOT_RUN', 'segments': {}}
    if importlib.util.find_spec('mdfreader') is None:
        mdf['status'] = 'BLOCKED_MISSING_MDFREADER'
    elif read_mdf:
        import mdfreader
        for entry in session.manifest['segments']:
            if entry['name'] not in session.scan['complete']:
                continue
            try:
                reader = mdfreader.Mdf(str(session.segment(entry)))
                mdf['segments'][entry['name']] = {'status': 'READABLE', 'channels': len(reader)}
            except Exception as error:
                mdf['segments'][entry['name']] = {'status': 'FAIL', 'error': type(error).__name__}
        mdf['status'] = ('FAIL' if any(row['status'] == 'FAIL' for row in mdf['segments'].values()) else
                         'READABLE' if mdf['segments'] else 'NOT_RUN')
    outcome = session.manifest.get('recording_outcome', {})
    if not isinstance(outcome, dict):
        raise ValueError('invalid recording outcome metadata')
    loss_spans = outcome.get('loss_spans', session.report.get('loss_spans'))
    if loss_spans is not None and not isinstance(loss_spans, dict):
        raise ValueError('invalid loss span metadata')
    if outcome.get('status') == 'INCOMPLETE':
        findings.append({'artifact': 'manifest.json', 'error': 'writer reported incomplete capture'})
    return {'schema_version': 1, 'scope': 'session_artifact_inspection', 'qualification': 'NOT_EVALUATED',
            'session_id': str(session.identity), 'session_status': session.status,
            'metadata_status': 'INCOMPLETE' if findings or loss_spans else session.status,
            'recording_status': session.report.get('status'), 'scan': session.scan,
            'explicit_loss_spans': loss_spans, 'datasets': datasets, 'plans': plan_results,
            'calibration': calibration, 'mdf_readback': mdf, 'findings': findings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session', type=Path)
    parser.add_argument('--dataset', action='append', default=[], help='explicitly expected dataset SHA-256')
    parser.add_argument('--catalog', type=Path, help='Catalog for native calibration reference resolution')
    parser.add_argument('--read-mdf', action='store_true', help='attempt real independent MDF readability, not sample verification')
    args = parser.parse_args()
    try:
        if any(not DIGEST.fullmatch(value) for value in args.dataset):
            raise ValueError('invalid expected dataset digest')
        result = inspect(args.session, expected_datasets=args.dataset, catalog_path=args.catalog, read_mdf=args.read_mdf)
    except (ValueError, OSError, TypeError, KeyError, ImportError) as error:
        print(json.dumps({'metadata_status': 'INVALID_OR_UNAVAILABLE', 'error': str(error), 'qualification': 'NOT_EVALUATED'}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    if result['metadata_status'] != 'COMPLETE' or result['mdf_readback']['status'] == 'FAIL':
        return 1
    if args.read_mdf and result['mdf_readback']['status'] != 'READABLE':
        return 2
    if result['calibration']['status'].startswith('BLOCKED'):
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
