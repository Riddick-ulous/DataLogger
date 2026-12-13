"""Resume historical downloads through the existing authorized Engineering client."""

from base64 import b64decode
from hashlib import file_digest
import re

from services.session.transfer import CHUNK


def download(client, session, directory):
    query = {'name': session['name'], 'identity': session['identity']}
    active = session.get('status') == 'OPEN'
    files = client.call('session-files', **query, **({'active': True} if active else {}))
    try:
        _download_files(client, query, files, directory)
    finally:
        if active:
            client.call('session-release')


def _download_files(client, query, files, directory):
    directory.mkdir(parents=True, exist_ok=True)
    for artifact in sorted(files, key=lambda row: row['name'] == 'manifest.json'):
        name, digest, size = (artifact[key] for key in ('name', 'sha256', 'size'))
        if (not re.fullmatch(r'[A-Za-z0-9_.-]+', name) or name in ('.', '..')
                or not re.fullmatch(r'[a-f0-9]{64}', digest) or type(size) is not int or size < 0):
            raise ValueError('Invalid download artifact')
        final = directory / name
        partial = directory / f'.{name}.{digest}.partial'
        if final.is_symlink() or partial.is_symlink():
            raise ValueError('Unsafe local download path')
        if final.exists():
            with final.open('rb') as stream:
                if file_digest(stream, 'sha256').hexdigest() != digest:
                    raise ValueError(f'Existing artifact has different content: {name}')
            continue
        with partial.open('ab') as stream:
            offset = stream.tell()
            while offset < size:
                encoded = client.call('session-read', **query, artifact=name, sha256=digest, offset=offset)
                data = b64decode(encoded, validate=True)
                if len(data) != min(CHUNK, size - offset):
                    raise ValueError('Incomplete session transfer')
                stream.write(data)
                offset += len(data)
        with partial.open('rb') as stream:
            matches = file_digest(stream, 'sha256').hexdigest() == digest
        if not matches:
            partial.unlink()
            raise ValueError(f'Artifact checksum mismatch: {name}')
        partial.replace(final)
