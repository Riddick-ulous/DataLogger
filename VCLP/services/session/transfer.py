"""Verified, offset-based transfer of closed recordings and leased active snapshots."""

from base64 import b64encode
from hashlib import file_digest, sha256
from io import BytesIO
import json
import re

from services.session.library import discover, open_session, verified_file


CHUNK = 64 * 1024


def _files(session):
    for entry in session.manifest['segments']:
        if entry['name'] in session.scan['complete']:
            yield session.root / entry['name'], entry['sha256']
            if 'plan_sha256' in entry:
                yield (session.root / entry['name']).with_suffix('.plan.json'), entry['plan_sha256']
    if isinstance(digest := session.manifest.get('catalog_sha256'), str) and re.fullmatch(r'[a-f0-9]{64}', digest):
        yield session.root / f'catalog-{digest}.json', digest
    for path in sorted(session.root.glob('dataset-*.json')):
        if match := re.fullmatch(r'dataset-([0-9a-f]{64})\.json', path.name):
            yield path, match[1]
    for name in ('manifest.json', 'capture_status.json'):
        path = session.root / name
        if not path.is_symlink() and path.is_file():
            with path.open('rb') as stream:
                yield path, file_digest(stream, 'sha256').hexdigest()


def release(snapshot):
    owner = snapshot.get('owner')
    if owner is not None:
        owner.release_reader(snapshot['token'])
    snapshot.clear()


def _active_files(writer, identity, snapshot):
    manifest, token = writer.lease_snapshot(identity)
    snapshot.update(owner=writer.retention, token=token)
    try:
        # A moving manifest and OPEN status cannot be downloaded by path.
        # Pin the same committed generation from which these bytes are derived.
        inline = {
            'manifest.json': json.dumps(manifest, sort_keys=True).encode(),
            'capture_status.json': json.dumps({'status': 'INCOMPLETE', 'active_snapshot': True,
                                               'segments': len(manifest['segments'])}).encode(),
        }
        paths = {entry['name']: entry['sha256'] for entry in manifest['segments']}
        digest = manifest.get('catalog_sha256')
        if digest:
            paths[f'catalog-{digest}.json'] = digest
        for path in writer.root.glob('dataset-*.json'):
            if match := re.fullmatch(r'dataset-([0-9a-f]{64})\.json', path.name):
                paths[path.name] = match[1]
        files = []
        for name, digest in paths.items():
            path = verified_file(writer.root / name, digest)
            files.append({'name': name, 'sha256': digest, 'size': path.stat().st_size})
        files.extend({'name': name, 'sha256': sha256(data).hexdigest(), 'size': len(data)}
                     for name, data in inline.items())
        snapshot.update(root=writer.root, identity=identity, inline=inline,
                        files={item['name']: item['sha256'] for item in files})
        return files
    except BaseException:
        release(snapshot)
        raise


def transfer(root, command, request, snapshot, *, active_writer=None):
    if command == 'session-release':
        release(snapshot)
        return {'released': True}
    if command == 'session-list':
        return [{'name': path.name, 'identity': str(session.identity) if session else None,
                 'status': session.status if session else 'INCOMPLETE', 'error': error}
                for path, session, error in discover(root)]
    name = request['name']
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', name):
        raise ValueError('Invalid session name')
    identity = request['identity']
    if command == 'session-files':
        release(snapshot)
        if request.get('active') is True:
            if active_writer is None or active_writer.root != root / name:
                raise ValueError('Requested session is no longer actively recorded')
            return _active_files(active_writer, identity, snapshot)
        session = open_session(root / name)
        if str(session.identity) != identity or session.report.get('status') not in ('COMPLETE', 'INCOMPLETE'):
            raise ValueError('Session changed or is still open')
        files = []
        for path, digest in _files(session):
            verified_file(path, digest)
            files.append({'name': path.name, 'sha256': digest, 'size': path.stat().st_size})
        snapshot.update(root=session.root, identity=identity, inline={},
                        files={item['name']: item['sha256'] for item in files})
        return files

    if command != 'session-read' or snapshot.get('root') != root / name or snapshot['identity'] != identity:
        raise ValueError('List session artifacts before reading')
    offset = request['offset']
    if type(offset) is not int or offset < 0:
        raise ValueError('Invalid resume offset')
    artifact = request['artifact']
    if (not isinstance(artifact, str) or artifact not in snapshot['files']
            or snapshot['files'][artifact] != request['sha256']):
        raise ValueError('Artifact is outside the verified session')

    def open_artifact():
        if artifact in snapshot['inline']:
            return BytesIO(snapshot['inline'][artifact])
        path = snapshot['root'] / artifact
        if path.is_symlink() or not path.is_file():
            raise ValueError('Session artifact changed')
        return path.open('rb')

    owner = snapshot.get('owner')
    if owner:
        with owner.reader_lock:
            if not owner.reader_valid(snapshot['token']):
                raise ValueError('Active snapshot lease expired')
            stream = open_artifact()
    else:
        stream = open_artifact()
    with stream:
        stream.seek(0, 2)
        if offset > stream.tell():
            raise ValueError('Offset exceeds artifact size')
        stream.seek(offset)
        return b64encode(stream.read(CHUNK)).decode('ascii')
