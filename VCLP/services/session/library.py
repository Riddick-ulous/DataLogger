"""Rebuildable access to committed MDF sessions and content-addressed artifacts."""

from dataclasses import dataclass
from hashlib import file_digest
import json
from pathlib import Path
from pathlib import PurePosixPath
import re
from uuid import NAMESPACE_URL, UUID, uuid5

from services.mdf.session_probe import scan_probe_session


_DIGEST = re.compile(r'[a-f0-9]{64}')


def verified_file(path, digest):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'Missing or unsafe artifact: {path.name}')
    with path.open('rb') as stream:
        if file_digest(stream, 'sha256').hexdigest() != digest:
            raise ValueError(f'Corrupted artifact: {path.name}')
    return path


def read_object(path):
    if path.is_symlink():
        raise ValueError(f'Unsafe metadata path: {path.name}')
    with path.open('rb') as stream:
        raw = stream.read(8 * 1024 * 1024 + 1)
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError(f'Metadata exceeds admission: {path.name}')
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f'Invalid metadata: {path.name}')
    return data


@dataclass(frozen=True)
class Session:
    root: Path
    identity: UUID
    manifest: dict
    report: dict
    scan: dict

    @property
    def status(self):
        if any(items for reason, items in self.scan.items() if reason != 'complete'):
            return 'INCOMPLETE'
        if self.report.get('status') == 'OPEN':
            return 'OPEN'
        reported_segments = self.report.get('segments', self.report.get('committed_segments'))
        if self.report.get('status') == 'COMPLETE' and reported_segments == len(self.scan['complete']):
            return 'COMPLETE'
        return 'INCOMPLETE'

    @property
    def metadata(self):
        names = ('title', 'track', 'driver', 'lap', 'context', 'catalog_sha256',
                 'deployment_generation', 'run_counter', 'retention', 'recording_outcome')
        result = {name: self.manifest[name] for name in names if name in self.manifest}
        if 'logging' in self.report:
            result['logging'] = self.report['logging']
        return result

    def segment(self, entry):
        if entry['name'] not in self.scan['complete']:
            raise ValueError('Segment was not verified in this snapshot')
        return verified_file(self.root / entry['name'], entry['sha256'])

    def dataset(self, digest):
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            raise ValueError('Invalid dataset identity')
        return read_object(verified_file(self.root / f'dataset-{digest}.json', digest))


def open_session(root):
    root = Path(root)
    if root.is_symlink():
        raise ValueError('Unsafe session directory')
    manifest = read_object(root / 'manifest.json')
    scan = scan_probe_session(root, manifest=manifest)
    for field in ('mandatory_artifacts', 'child_artifacts'):
        missing, corrupt = [], []
        for entry in manifest.get(field, ()):
            if (not isinstance(entry, dict) or entry.get('status') != 'COMPLETE' or
                    not isinstance(entry.get('name'), str) or not isinstance(entry.get('sha256'), str)):
                corrupt.append(f'invalid {field} entry')
                continue
            relative = PurePosixPath(entry['name'])
            if (relative.is_absolute() or '\\' in entry['name'] or
                    any(part in ('', '.', '..') for part in relative.parts)):
                corrupt.append(f'unsafe {field} path')
                continue
            candidate = root.joinpath(*relative.parts)
            if not candidate.resolve().is_relative_to(root.resolve()):
                corrupt.append(f'{field} escapes the session root')
                continue
            try:
                verified_file(candidate, entry['sha256'])
            except (OSError, ValueError) as error:
                (missing if not candidate.exists() else corrupt).append(f"{entry['name']}: {error}")
        if missing:
            scan[f'{field}_missing'] = missing
        if corrupt:
            scan[f'{field}_checksum_mismatch'] = corrupt
    if any(not isinstance(item, dict) or item.get('status') != 'COMPLETE'
           for item in manifest.get('child_groups', ())):
        scan['child_group_incomplete'] = ['one or more child groups are incomplete']
    entries = manifest['segments']
    ordinals = sorted(int(entry['name'][8:14]) for entry in entries)
    gaps = [(left, right) for left, right in zip(ordinals, ordinals[1:]) if right != left + 1]
    if 'retention' in manifest and ordinals:
        # Count prefix and interior holes. Verified retained files and the
        # eviction count are published together by the sole writer.
        missing = ordinals[-1] + 1 - len(ordinals)
        expected = manifest['retention'].get('evicted_segments', 0)
        if type(expected) is not int or expected != missing:
            scan['retention_sequence'] = [f'{missing} holes, {expected} evictions']
        by_name = {item['name'] for item in entries}
        for event_id, event in manifest['retention']['events'].items():
            if any(name not in by_name for name in event['segments']):
                scan.setdefault('retention_references', []).append(event_id)
        gaps = []
    scan['sequence_gaps'] = gaps
    if 'session_id' in manifest or 'recording_session_id' in manifest:
        identity = UUID(manifest['session_id'] if 'session_id' in manifest else
                        manifest['recording_session_id'])
    elif entries:
        first = min(entries, key=lambda entry: entry['name'])
        identity = uuid5(NAMESPACE_URL, f"vclp:legacy-mdf:{first['sha256']}")
    else:
        raise ValueError('No committed session identity available')
    if 'catalog_sha256' in manifest:
        digest = manifest['catalog_sha256']
        try:
            if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
                raise ValueError('Invalid Catalog reference')
            verified_file(root / f'catalog-{digest}.json', digest)
        except (ValueError, OSError) as error:
            scan['catalog_error'] = [str(error)]
    try:
        report = read_object(root / 'capture_status.json')
    except FileNotFoundError:
        try:
            report = read_object(root / 'recording-status.json')
        except FileNotFoundError:
            report = {}
    return Session(root, identity, manifest, report, scan)


def discover(root):
    """Report each direct session directory, including corrupt manifests."""
    for child in sorted(Path(root).iterdir()):
        if child.is_symlink() or not child.is_dir():
            continue
        if not ((child / 'manifest.json').exists() or (child / 'capture_status.json').exists()):
            continue
        try:
            yield child, open_session(child), None
        except (OSError, ValueError, TypeError, KeyError) as error:
            yield child, None, str(error)
