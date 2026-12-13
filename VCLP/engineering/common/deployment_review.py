"""Compare and pull a verified deployment without changing a project."""
from hashlib import sha256
from pathlib import Path
import re
from shutil import rmtree
from tempfile import mkdtemp

from services.deployment.manifest import DeploymentManifest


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
