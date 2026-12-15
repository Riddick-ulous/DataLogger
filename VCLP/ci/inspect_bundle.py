"""Read-only inspection of a prepared/pulled digest-named ICD-09 bundle."""
import argparse
from hashlib import file_digest, sha256
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engineering.common.deployment_review import read_manifest
from services.deployment.manifest import compatibility_issues


def load_profile(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError('target profile exceeds input bound')
    return json.loads(raw)


def profile_checks(manifest, raw, artifacts, profile):
    """Static comparison to an explicitly supplied existing host target profile."""
    if not isinstance(profile, dict):
        raise ValueError('invalid target profile')
    hardware, catalog, abi = (profile.get(key) for key in ('hardware', 'catalog', 'abi'))
    if (not isinstance(hardware, str) or not hardware or not isinstance(catalog, str)
            or not re.fullmatch(r'[0-9a-f]{64}', catalog) or not isinstance(abi, (tuple, list))
            or len(abi) != 2 or any(type(n) is not int or not 0 <= n <= 65535 for n in abi)):
        raise ValueError('target profile requires hardware, Catalog SHA-256 and ABI pair')
    issues = [{'code': code} for code in compatibility_issues(manifest, hardware=hardware, catalog=catalog, abi=abi)]
    approved = profile.get('manifest_digests')
    if approved is not None:
        if not isinstance(approved, list) or any(not isinstance(item, str) or not re.fullmatch(r'[0-9a-f]{64}', item) for item in approved):
            raise ValueError('invalid target manifest digest list')
        if sha256(raw).hexdigest() not in approved:
            issues.append({'code': 'MANIFEST_NOT_LISTED'})
    sizes = profile.get('components')
    if sizes is not None:
        if not isinstance(sizes, dict) or any(not re.fullmatch(r'[0-9a-f]{64}', key) or type(size) is not int or size < 1 for key, size in sizes.items()):
            raise ValueError('invalid target component size declaration')
        for digest, info in artifacts.items():
            if info['required'] and digest not in sizes:
                issues.append({'code': 'REFERENCE_NOT_LISTED', 'sha256': digest})
            if digest in sizes and 'bytes' in info and sizes[digest] != info['bytes']:
                issues.append({'code': 'COMPONENT_SIZE_MISMATCH', 'sha256': digest,
                               'expected_bytes': sizes[digest], 'actual_bytes': info['bytes']})
    return {'status': 'MISMATCH' if issues else 'NO_STATIC_MISMATCH_FOUND', 'issues': issues,
            'target': {'hardware': hardware, 'catalog': catalog, 'abi': list(abi)},
            'manifest_allowlist_checked': approved is not None, 'component_sizes_checked': sizes is not None}


def inspect(path, *, require_catalog=False, profile=None):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('manifest is not a regular local file')
    raw, manifest = read_manifest(path)
    required = set(manifest.references())
    if require_catalog or (isinstance(profile, dict) and isinstance(profile.get('components'), dict)
                           and manifest.catalog in profile['components']):
        required.add(manifest.catalog)
    artifacts = {}
    for digest in sorted(required | {manifest.catalog}):
        artifact = path.parent / digest
        info = {'required': digest in required, 'status': 'MISSING'}
        if artifact.is_symlink() or (artifact.exists() and not artifact.is_file()):
            info['status'] = 'UNSAFE'
        elif artifact.is_file():
            try:
                with artifact.open('rb') as stream:
                    actual = file_digest(stream, 'sha256').hexdigest()
                    size = stream.tell()
                info.update(actual_sha256=actual, bytes=size,
                            status='VERIFIED_BYTES' if actual == digest and size > 0 else 'CORRUPT')
            except OSError as exc:
                info.update(status='UNREADABLE', reason=str(exc))
        elif digest not in required:
            info['status'] = 'REFERENCE_ONLY'
        artifacts[digest] = info
    incomplete = any(info['status'] not in ('VERIFIED_BYTES', 'REFERENCE_ONLY') for info in artifacts.values())
    compatibility = profile_checks(manifest, raw, artifacts, profile) if profile is not None else {'status': 'NOT_EVALUATED', 'issues': []}
    diagnostics = [{'code': info['status'], 'sha256': digest, 'file': digest}
                   for digest, info in artifacts.items() if info['status'] not in ('VERIFIED_BYTES', 'REFERENCE_ONLY')]
    diagnostics.extend(compatibility['issues'])
    return {'schema_version': 1, 'inspection_status': 'INCOMPLETE' if incomplete else 'REFERENCES_VERIFIED',
            'admission': 'NOT_EVALUATED', 'activation': 'NOT_RUN',
            'compatibility': compatibility, 'diagnostics': diagnostics,
            'manifest_sha256': sha256(raw).hexdigest(), 'deployment_id': manifest.identity,
            'project_id': str(manifest.project), 'variant_id': str(manifest.variant),
            'hardware_profile': manifest.hardware, 'abi': dict(zip(('major', 'minor'), manifest.abi)),
            'catalog': manifest.catalog, 'dataset': manifest.dataset, 'logging': manifest.logging,
            'resources': manifest.resources, 'resource_declaration': artifacts[manifest.resources]['status'],
            'components': {target: {'firmware' if target != 'Linux' else 'image': binary, 'apps': apps}
                           for target, binary, apps in manifest.components}, 'artifacts': artifacts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--require-catalog', action='store_true', help='require local Catalog bytes as well as a reference')
    parser.add_argument('--profile', type=Path, help='existing host target profile for static compatibility checks')
    args = parser.parse_args()
    try:
        result = inspect(args.manifest, require_catalog=args.require_catalog,
                         profile=load_profile(args.profile) if args.profile else None)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({'inspection_status': 'INVALID_MANIFEST', 'error': str(exc), 'admission': 'NOT_EVALUATED'}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result['inspection_status'] == 'REFERENCES_VERIFIED' and not result['diagnostics'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
