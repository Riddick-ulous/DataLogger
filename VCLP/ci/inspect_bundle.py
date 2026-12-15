"""Read-only inspection of a prepared/pulled digest-named ICD-09 bundle."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engineering.common.deployment_review import read_manifest


def inspect(path, *, require_catalog=False):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('manifest is not a regular local file')
    raw, manifest = read_manifest(path)
    required = set(manifest.references())
    if require_catalog:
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
    return {'schema_version': 1, 'inspection_status': 'INCOMPLETE' if incomplete else 'REFERENCES_VERIFIED',
            'admission': 'NOT_EVALUATED', 'activation': 'NOT_RUN',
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
    args = parser.parse_args()
    try:
        result = inspect(args.manifest, require_catalog=args.require_catalog)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({'inspection_status': 'INVALID_MANIFEST', 'error': str(exc), 'admission': 'NOT_EVALUATED'}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result['inspection_status'] == 'REFERENCES_VERIFIED' else 1


if __name__ == '__main__':
    raise SystemExit(main())
