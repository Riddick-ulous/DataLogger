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
        # A rolling-retention manifest contains only the currently retained
        # files. Compare it to the retained count when available; total
        # committed sequence numbers intentionally continue across eviction.
        reported_segments = self.report.get(
            'retained_segments', self.report.get('segments', self.report.get('committed_segments')))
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
    retained_names = {item.get('name') for item in manifest.get('segments', ())
                      if isinstance(item, dict) and isinstance(item.get('name'), str)}
    retention_segments = manifest.get('retention_segments')
    if retention_segments is None and 'retention' not in manifest:
        retention_segments = ()
    elif not isinstance(retention_segments, list):
        scan['retention_index_error'] = ['retention_segments is not a list']
        retention_segments = ()
    for entry in retention_segments:
        if not isinstance(entry, dict):
            scan.setdefault('retention_index_error', []).append('invalid retention segment entry')
            continue
        name, stream_id, sequence = entry.get('name'), entry.get('stream_id'), entry.get('sequence')
        relative = PurePosixPath(name) if isinstance(name, str) else None
        if (relative is None or relative.is_absolute() or '\\' in name or
                any(part in ('', '.', '..') for part in relative.parts) or
                not isinstance(stream_id, str) or not stream_id or
                type(sequence) is not int or sequence < 0):
            scan.setdefault('retention_index_error', []).append('unsafe or incomplete retention segment identity')
            continue
        candidate = root.joinpath(*relative.parts)
        if not candidate.resolve().is_relative_to(root.resolve()) or candidate.is_symlink() or not candidate.is_file():
            scan.setdefault('retention_missing', []).append(name)
            continue
        digest = entry.get('sha256')
        if isinstance(digest, str) and _DIGEST.fullmatch(digest):
            try:
                verified_file(candidate, digest)
            except (OSError, ValueError):
                scan.setdefault('retention_checksum_mismatch', []).append(name)
                continue
        else:
            # Compatibility for earlier B3 manifests: resolve the digest from
            # the committed owner index and never trust the mutable file alone.
            owner_manifest = entry.get('stream_manifest')
            owner_relative = PurePosixPath(owner_manifest) if isinstance(owner_manifest, str) else None
            if (owner_relative is None or owner_relative.is_absolute() or '\\' in owner_manifest or
                    any(part in ('', '.', '..') for part in owner_relative.parts)):
                scan.setdefault('retention_index_error', []).append(f'{name}: missing owner manifest')
                continue
            try:
                owner = read_object(root.joinpath(*owner_relative.parts))
                matches = [item for item in owner.get('segments', ())
                           if item.get('sequence') == sequence]
                source_digest = matches[0].get('sha256') if len(matches) == 1 else None
                if not isinstance(source_digest, str):
                    raise ValueError('owner segment digest is unavailable')
                verified_file(candidate, source_digest)
            except (OSError, ValueError, IndexError) as error:
                scan.setdefault('retention_checksum_mismatch', []).append(f'{name}: {error}')
                continue
        retained_names.add(name)
    if any(not isinstance(item, dict) or item.get('status') != 'COMPLETE'
           for item in manifest.get('child_groups', ())):
        scan['child_group_incomplete'] = ['one or more child groups are incomplete']
    entries = manifest['segments']
    ordinals = sorted(int(entry['name'][8:14]) for entry in entries)
    gaps = [(left, right) for left, right in zip(ordinals, ordinals[1:]) if right != left + 1]
    if 'retention' in manifest and ordinals:
        # Root User Capture has its own sequence. The retention eviction count
        # is common across streams and must not be compared to this one stream.
        next_sequence = manifest.get('next_sequence')
        evicted = manifest.get('evicted_segments')
        if (type(next_sequence) is int and type(evicted) is int and
                next_sequence != len(entries) + evicted):
            scan['retention_sequence'] = [
                f"user stream next_sequence={next_sequence}, retained={len(entries)}, evicted={evicted}"]
        for event_id, event in manifest['retention']['events'].items():
            if any(name not in retained_names for name in event['segments']):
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
