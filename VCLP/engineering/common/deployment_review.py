"""Transfer and compare prepared ICD-09 deployment bundles."""
from hashlib import file_digest, sha256
from pathlib import Path
import re
from shutil import rmtree
from tempfile import mkdtemp

from services.deployment.manifest import DeploymentManifest


def read_manifest(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    return raw, DeploymentManifest.parse(raw)


def upload_component(client, raw, digest, source, progress):
    offset, expected = progress['received'], progress['expected']
    if not 0 <= offset <= expected or source.seek(0, 2) != expected:
        raise ValueError(f'Component size or resume offset changed: {digest}')
    while offset < expected:
        source.seek(offset)
        amount = min(16 * 1024, expected - offset)
        chunk = source.read(amount)
        if len(chunk) != amount:
            raise ValueError(f'Component changed during upload: {digest}')
        received = client.call('deploy-upload', manifest=raw, digest=digest,
                               offset=offset, hex=chunk.hex())['received']
        if type(received) is not int or not offset + amount <= received <= expected:
            raise ValueError(f'Invalid device upload progress: {digest}')
        offset = received


def stage_bundle(client, manifest_path, *, declare_sizes=False):
    """Resume a digest-named bundle, then ask the device to validate it."""
    manifest_path = Path(manifest_path)
    raw, manifest = read_manifest(manifest_path)
    raw = raw.decode('utf-8')
    required = set(manifest.references())
    if declare_sizes:
        sizes = {}
        for digest in required | {manifest.catalog}:
            path = manifest_path.parent / digest
            if path.is_symlink() or not path.is_file():
                raise ValueError(f'Missing bundle component: {digest}')
            sizes[digest] = path.stat().st_size
        client.call('deploy-stage', manifest=raw, sizes=sizes)
    progress = client.call('deploy-stage', manifest=raw)
    if not required <= progress.keys() or progress.keys() - (required | {manifest.catalog}):
        raise ValueError('Device component list does not match the manifest')
    pending = {}
    for digest, state in progress.items():
        if state['received'] < state['expected']:
            path = manifest_path.parent / digest
            if path.is_symlink() or not path.is_file() or path.stat().st_size != state['expected']:
                raise ValueError(f'Missing or incomplete bundle component: {digest}')
            pending[digest] = path
    for digest, path in pending.items():
        with path.open('rb') as source:
            if file_digest(source, 'sha256').hexdigest() != digest:
                raise ValueError(f'Bundle component hash mismatch: {digest}')
            upload_component(client, raw, digest, source, progress[digest])
    validated = client.call('deploy-validate', manifest=raw)
    return {'manifest': str(manifest_path), **validated,
            'components': client.call('deploy-stage', manifest=raw)}


def checked_bundle(bundle, expected):
    raw = bundle['manifest'].encode()
    if sha256(raw).hexdigest() != bundle['sha256'] or bundle['sha256'] != expected:
        raise ValueError('Active manifest hash changed')
    return raw, DeploymentManifest.parse(raw)


def differences(local, active):
    def components(manifest):
        entries = {target: {'firmware': binary, 'apps': apps} for target, binary, apps in manifest.components}
        entries.update(catalog=manifest.catalog, dataset=manifest.dataset, logging=manifest.logging,
                       resources=manifest.resources, hardware=manifest.hardware, abi=manifest.abi,
                       project=str(manifest.project), variant=str(manifest.variant))
        return entries

    before, after = components(local), components(active)
    return {name: {'local': before.get(name), 'device': after.get(name)}
            for name in sorted(before.keys() | after.keys()) if before.get(name) != after.get(name)}


def pull_active(client, directory):
    state = client.call('deploy-status')
    generation = state.get('active_generation', 0)
    bundle = client.call('deploy-active-bundle', expected_generation=generation)
    raw, manifest = checked_bundle(bundle, state['active_manifest_sha256'])
    files = bundle['artifacts']
    if (len(files) > 1024 or not set(manifest.references()) <= files.keys()
            or files.keys() - {*manifest.references(), manifest.catalog}):
        raise ValueError('Active bundle component list does not match the manifest')
    for digest, size in files.items():
        if not re.fullmatch(r'[0-9a-f]{64}', digest) or type(size) is not int or size < 1:
            raise ValueError('Invalid active component reference')
    destination = Path(mkdtemp(prefix=f'deployment-{generation}-', dir=directory))
    try:
        for digest, size in files.items():
            checksum = sha256()
            with (destination / digest).open('xb') as stream:
                for offset in range(0, size, 24*1024):
                    data = bytes.fromhex(client.call('deploy-artifact-read', expected_generation=generation,
                                                     digest=digest, offset=offset))
                    if len(data) != min(24*1024, size - offset):
                        raise ValueError('Incomplete active component')
                    stream.write(data)
                    checksum.update(data)
            if checksum.hexdigest() != digest:
                raise ValueError('Pulled component failed verification')
        # A complete marker follows verified component writes.
        with (destination / 'manifest.json').open('xb') as output:
            output.write(raw)
    except BaseException:
        rmtree(destination)
        raise
    return {'path': str(destination), 'generation': generation, 'artifacts': len(files), 'identity': manifest.identity}
