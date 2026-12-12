"""Read-only, offset-based transfer of closed host session artifacts."""

from base64 import b64encode
from hashlib import file_digest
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


def transfer(root, command, request, snapshot):
    if command == 'session-list':
        return [{'name': path.name, 'identity': str(session.identity) if session else None,
                 'status': session.status if session else 'INCOMPLETE', 'error': error}
                for path, session, error in discover(root)]
    name = request['name']
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', name):
        raise ValueError('Invalid session name')
    if command == 'session-files':
        session = open_session(root / name)
    else:
        session = snapshot.get('session')
        if session is None or session.root.name != name:
            raise ValueError('List session artifacts before reading')
    if str(session.identity) != request['identity'] or session.report.get('status') not in ('COMPLETE', 'INCOMPLETE'):
        raise ValueError('Session changed or is still open')
    if command == 'session-files':
        manifest = []
        for path, digest in _files(session):
            verified_file(path, digest)
            manifest.append({'name': path.name, 'sha256': digest, 'size': path.stat().st_size})
        snapshot.update(session=session, files={item['name']: item['sha256'] for item in manifest})
        return manifest
    offset = request['offset']
    if type(offset) is not int or offset < 0:
        raise ValueError('Invalid resume offset')
    artifact = request['artifact']
    if (not isinstance(artifact, str) or artifact not in snapshot['files']
            or snapshot['files'][artifact] != request['sha256']):
        raise ValueError('Artifact is outside the verified session')
    path = session.root / artifact
    if path.is_symlink() or not path.is_file():
        raise ValueError('Session artifact changed')
    with path.open('rb') as stream:
        stream.seek(0, 2)
        if offset > stream.tell():
            raise ValueError('Offset exceeds artifact size')
        stream.seek(offset)
        return b64encode(stream.read(CHUNK)).decode('ascii')
