"""Content-addressed package and initial prelinked Reference Vehicle deployment."""
from hashlib import sha256
import json
from uuid import uuid5

from core.diagnostics.profiles import logging_plan
from engineering.common.native_deployment import EngineeringDeployment
from projects.reference_vehicle.compile_profile import NS, resource_contract
from services.deployment.manifest import DeploymentManifest


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


class ReferencePackage:
    def __init__(self, build, design, *, record_period_ns=None):
        self.blobs = {}
        self.tasks = tuple(app['task'] for app in design['apps'])
        self.resource_profile, demand = resource_contract(design)
        firmware = self.add((build / 'vclp_reference_vehicle').read_bytes())
        self.firmware = firmware[7:]
        self.catalog = self.add((build / 'reference.catalog.json').read_bytes())
        dataset = self.add((build / 'reference.dataset.json').read_bytes())
        self.dataset = dataset[7:]
        resources = self.add(canonical(demand))
        outputs = [app['outputs'][0] for app in design['apps']]
        logging = self.add(canonical({'catalog': self.catalog, **logging_plan(outputs),
                                      'user_period_ns': record_period_ns,
                                      'raw_scope': 'initial-fault-window-and-first-10-ms-per-second'
                                      if record_period_ns else 'all-admitted-frames'}))
        groups = {}
        for node, target in ((1, 'RT_A'), (2, 'RT_B')):
            apps = [self.add(canonical({'firmware': firmware, 'catalog': self.catalog, 'application': app}))
                    for app in design['apps'] if app['node'] == node]
            groups[target] = {'firmware': firmware, 'apps': apps}
        definition = {
            'project_id': str(uuid5(NS, 'reference-project')), 'variant_id': str(uuid5(NS, 'host-sil')),
            'catalog_hash': self.catalog, 'hardware_profile': 'reference-host-prelinked',
            'components': groups, 'dataset': dataset, 'logging': logging, 'resources': resources,
            'abi': {'major': 1, 'minor': 2},
        }
        identity = sha256(canonical(definition)).hexdigest()
        self.raw = canonical(dict(definition, deployment_id=f'sha256:{identity}'))
        self.manifest = DeploymentManifest.parse(self.raw)

    def add(self, data):
        digest = sha256(data).hexdigest()
        self.blobs[digest] = data
        return f'sha256:{digest}'

    def service(self, root, native, principal, authorize):
        root.mkdir(exist_ok=True)
        profile = {
            'manifest_digests': [sha256(self.raw).hexdigest()],
            'components': {digest: len(data) for digest, data in self.blobs.items()},
            'resource_profile': self.resource_profile, 'hardware': self.manifest.hardware,
            'catalog': self.manifest.catalog, 'abi': self.manifest.abi,
        }
        return EngineeringDeployment(root, profile, native, principal, authorize,
                                     runtime=InitialReferenceDeployment(native, self),
                                     extra_references=(self.manifest.catalog,))

    def stage(self, service):
        for digest, status in service.transfer_status(self.raw).items():
            data = self.blobs[digest]
            for offset in range(status['received'], len(data), 64*1024):
                service.upload(self.raw, digest, offset, data[offset:offset + 64*1024])


class InitialReferenceDeployment:
    """Derive commitment from native lifecycle readback at the initial boundary."""
    def __init__(self, native, package):
        self.native, self.package = native, package
        self.verified_generation = None

    def check_candidate(self, manifest):
        if manifest != self.package.manifest:
            raise ValueError('Bundle does not match the admitted four prelinked applications')

    def prepare(self, manifest):
        self.check_candidate(manifest)
        if self.native.request('deploy-prepare 0') != 'prepared':
            raise ValueError('Reference application generation is already running')
        return manifest.identity

    def activate_at_boundary(self, candidate):
        if candidate != self.package.manifest.identity:
            raise ValueError('Unknown prelinked reference deployment')
        self.native.expect('deploy-activate', 'activated')

    def verify(self, manifest):
        self.check_candidate(manifest)
        generation, tasks = self.native.deployment_status()
        if (generation != 1 or tasks != self.package.tasks or self.native.revision() != self.package.dataset
                or self.native.executable_digest() != self.package.firmware):
            return False
        self.verified_generation = generation
        return True
