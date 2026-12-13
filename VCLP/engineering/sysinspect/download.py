"""Resume historical downloads through the existing authorized Engineering client."""

from base64 import b64decode
from contextlib import suppress
from hashlib import file_digest, sha256
import json
import re

from services.session.transfer import CHUNK


def download(client, session, directory):
    query = {'name': session['name'], 'identity': session['identity']}
    active = session.get('status') == 'OPEN'
    files = client.call('session-files', **query, **({'active': True} if active else {}))
    try:
        _bind_snapshot(directory, query, files)
        _download_files(client, query, files, directory)
    except BaseException:
        if active:
            with suppress(OSError, RuntimeError, ValueError):
                client.call('session-release')
        raise
    else:
        if active:
            client.call('session-release')


def _bind_snapshot(directory, query, files):
    seen = set()
    for artifact in files:
        name, digest, size = (artifact[key] for key in ('name', 'sha256', 'size'))
        if (not re.fullmatch(r'[A-Za-z0-9_.-]+', name) or name in ('.', '..', '.vclp-snapshot')
                or not re.fullmatch(r'[a-f0-9]{64}', digest) or type(size) is not int
                or size < 0 or name in seen):
            raise ValueError('Invalid download artifact')
        seen.add(name)
    if 'manifest.json' not in seen:
        raise ValueError('Download has no verified session manifest')
    directory.mkdir(parents=True, exist_ok=True)
    if directory.is_symlink():
        raise ValueError('Unsafe local download path')
    receipt = directory / '.vclp-snapshot'
    if receipt.is_symlink():
        raise ValueError('Unsafe local snapshot receipt')
    inventory = sorted((row['name'], row['sha256'], row['size']) for row in files)
    identity = sha256(json.dumps([query, inventory], sort_keys=True).encode()).hexdigest().encode()
    if receipt.exists():
        with receipt.open('rb') as previous:
            if previous.read(65) != identity:
                raise ValueError('Session snapshot changed; download the new snapshot into a separate directory')
    else:
        expected = seen | {f'.{name}.{digest}.partial' for name, digest, _ in inventory}
        if any(path.name not in expected for path in directory.iterdir()):
            raise ValueError('Existing directory contains artifacts outside the requested snapshot')
        # Older clients did not bind a destination to its snapshot. Check
        # every complete legacy artifact before starting a new transfer.
        for name, digest, _ in inventory:
            path = directory / name
            if path.is_symlink() or path.exists() and not _matches(path, digest):
                raise ValueError(f'Existing artifact has different content: {name}')
        with receipt.open('xb') as marker:
            marker.write(identity)


def _matches(path, digest):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest() == digest


def _download_files(client, query, files, directory):
    for artifact in sorted(files, key=lambda row: row['name'] == 'manifest.json'):
        name, digest, size = (artifact[key] for key in ('name', 'sha256', 'size'))
        final = directory / name
        partial = directory / f'.{name}.{digest}.partial'
        if final.is_symlink() or partial.is_symlink():
            raise ValueError('Unsafe local download path')
        if final.exists():
            if not _matches(final, digest):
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
        if not _matches(partial, digest):
            partial.unlink()
            raise ValueError(f'Artifact checksum mismatch: {name}')
        partial.replace(final)
