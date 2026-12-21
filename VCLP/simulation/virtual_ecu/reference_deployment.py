"""Content-addressed package and bounded prelinked Reference Vehicle deployment."""
from copy import deepcopy
from hashlib import sha256
import json
from struct import Struct
from uuid import uuid5

from core.app_state.checkpoint import StateCheckpoint
from core.diagnostics.profiles import logging_plan
from engineering.common.native_deployment import EngineeringDeployment
from projects.reference_vehicle.compile_profile import NS, resource_contract
from services.deployment.manifest import DeploymentManifest
from services.deployment.native import NativePublication


STATE_SCHEMA = sha256(b'reference:Dynamics:release-sequence:u32le:v1').hexdigest()
# The store checks the schema separately. The payload binds the sequence state
# to generation, owner incarnation, application artifact and logical time.
STATE_REGION = Struct('<II32s32sQ')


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
        self.bundles = {}
        self.variants = {}
        self.applications = {}
        for variant in range(4):
            candidate = deepcopy(definition)
            dynamics = design['apps'][0]
            descriptor = {'firmware': firmware, 'catalog': self.catalog, 'application': dynamics,
                          'prelinked_variant': variant, 'state_schema': STATE_SCHEMA if variant != 3 else 'incompatible'}
            app = self.add(canonical(descriptor))
            self.applications[variant] = app[7:]
            candidate['components']['RT_A']['apps'][0] = app
            identity = sha256(canonical(candidate)).hexdigest()
            raw = canonical(dict(candidate, deployment_id=f'sha256:{identity}'))
            self.bundles[variant] = raw
            self.variants[DeploymentManifest.parse(raw)] = variant
        self.raw = self.bundles[0]
        self.manifest = DeploymentManifest.parse(self.raw)

    def add(self, data):
        digest = sha256(data).hexdigest()
        self.blobs[digest] = data
        return f'sha256:{digest}'

    def service(self, root, native, principal, authorize, *, runtime=None):
        root.mkdir(exist_ok=True)
        profile = {
            'manifest_digests': [sha256(raw).hexdigest() for raw in self.bundles.values()],
            'components': {digest: len(data) for digest, data in self.blobs.items()},
            'resource_profile': self.resource_profile, 'hardware': self.manifest.hardware,
            'catalog': self.manifest.catalog, 'abi': self.manifest.abi,
        }
        return EngineeringDeployment(root, profile, native, principal, authorize,
                                     runtime=runtime if runtime is not None else ReferenceDeployment(native, self, root / 'dynamics-state'),
                                     extra_references=(self.manifest.catalog,))

    def stage(self, service, variant=0):
        raw = self.bundles[variant]
        for digest, status in service.transfer_status(raw).items():
            data = self.blobs[digest]
            for offset in range(status['received'], len(data), 64*1024):
                service.upload(raw, digest, offset, data[offset:offset + 64*1024])


class ReferenceDeployment:
    """Use the existing Deployment owner for one independently replaceable slot."""
    def __init__(self, native, package, checkpoint_path):
        self.native, self.package = native, package
        self.checkpoint = StateCheckpoint(checkpoint_path, schema_digest=STATE_SCHEMA, region_bytes=STATE_REGION.size)
        self.verified_generation = None
        self.logical_time = lambda: 0
        self.calibration_busy = lambda: False
        self.last_state = None

    def incarnation(self):
        return self.native.deployment_incarnation()

    def check_candidate(self, manifest):
        variant = self.package.variants.get(manifest)
        if variant is None:
            raise ValueError('Bundle does not match the admitted four prelinked applications')
        if variant == 3:
            raise ValueError('Incompatible Dynamics state schema')
        return variant

    def prepare(self, manifest):
        return self._prepare(manifest, recovery=False)

    def prepare_failed_start_recovery(self, manifest):
        return self._prepare(manifest, recovery=True)

    def _prepare(self, manifest, *, recovery):
        variant = self.check_candidate(manifest)
        generation, apps = self.native.applications()
        if generation >= 8 or self.calibration_busy():
            raise ValueError('Reference prelink slots exhausted or calibration is prepared')
        state = 0
        revision = self.native.revision() if generation else self.package.dataset
        self.last_state = None
        if generation:
            current, active_variant, running = apps[0]
            if recovery:
                previous, state, boot, artifact, _ = STATE_REGION.unpack(self.checkpoint.restore())
                if (running or previous + 1 != current or boot.hex() != self.incarnation()
                        or artifact.hex() != self.package.applications[variant]):
                    raise ValueError('Checkpoint does not identify the last verified Dynamics application')
                self.last_state = {'source_generation': previous, 'value': state, 'restored': False}
            else:
                if not running or active_variant == variant:
                    raise ValueError('Reference application generation is already running or faulted')
                observed_generation, state, _ = self.native.dynamics_state()
                if observed_generation != current:
                    raise RuntimeError('Native state generation changed during preparation')
                payload = STATE_REGION.pack(current, state, bytes.fromhex(self.incarnation()),
                                            bytes.fromhex(self.package.applications[active_variant]), self.logical_time())
                digest = self.checkpoint.stage(payload)
                self.checkpoint.commit(digest)
                if self.checkpoint.restore() != payload:
                    raise RuntimeError('Dynamics state checkpoint verification failed')
                self.last_state = {'source_generation': current, 'value': state, 'digest': digest, 'restored': False}
        if self.native.request(f'deploy-prepare {generation} {variant} {int(recovery)} {state}') != 'prepared':
            raise ValueError('Reference candidate is not admitted for this generation or lifecycle')
        return generation + 1, state, revision

    def activate_at_boundary(self, candidate):
        generation, expected_state, expected_revision = candidate
        self.native.expect('deploy-activate', 'activated')
        if self.native.dynamics_state()[:2] != (generation, expected_state):
            raise RuntimeError('Dynamics state restore verification failed')
        if self.native.revision() != expected_revision:
            raise RuntimeError('Calibration changed across application activation')
        if self.last_state is not None:
            self.last_state.update(restored=True, target_generation=generation)

    def recover_failed_start_at_boundary(self, candidate):
        self.activate_at_boundary(candidate)

    def verify(self, manifest):
        self.verified_generation = None
        variant = self.check_candidate(manifest)
        generation, tasks = self.native.deployment_status()
        actual_generation, apps = self.native.applications()
        if (not generation or generation != actual_generation or tasks != self.package.tasks
                or apps != ((generation, variant, 1), (1, 0, 1), (1, 0, 1), (1, 0, 1))
                or (generation == 1 and self.native.revision() != self.package.dataset)
                or self.native.executable_digest() != self.package.firmware):
            return False
        self.verified_generation = generation
        return True


class SplitReferenceDeployment:
    """Trusted cold deployment of the prelinked reference on a pair of RT owners."""

    def __init__(self, nodes, package):
        self.nodes = tuple(nodes)
        self.package = package
        self.verified_generation = None
        if (len(self.nodes) != 2 or len({node.process.pid for node in self.nodes}) != 2
                or any(len(node.plans) != 2 or any(plan['node'] != index for plan in node.plans)
                       for index, node in enumerate(self.nodes, 1))
                or tuple(plan['task'] for node in self.nodes for plan in node.plans) != package.tasks):
            raise ValueError('RT owners do not match the admitted application placement')

    def incarnation(self):
        # The System process can be recreated. The evidence must still come
        # from the same pair of independently booted native participants.
        return sha256(canonical([node.deployment_incarnation() for node in self.nodes])).hexdigest()

    def operating_state(self):
        actual = [node.deployment_status() for node in self.nodes]
        running = all(generation and tasks == tuple(plan['task'] for plan in node.plans)
                      for (generation, tasks), node in zip(actual, self.nodes))
        state = 'RUNNING' if running else 'DEGRADED' if any(generation for generation, _ in actual) else 'READY'
        return {'local': 'RUNNING', 'aggregate': state}

    def readback(self):
        if not self.verify(self.package.manifest):
            raise RuntimeError('Split native deployment readback is incomplete')
        applications = tuple(app for node in self.nodes for app in node.readback()[1].values)
        return 'reference-split-cold-start', NativePublication(self.verified_generation, applications)

    def check_candidate(self, manifest):
        if manifest != self.package.manifest:
            raise ValueError('Split SIL only admits the cold-start reference manifest')

    def prepare(self, manifest):
        self.check_candidate(manifest)
        if any(node.deployment_status() != (0, ()) or node.executable_digest() != self.package.firmware
               for node in self.nodes):
            raise ValueError('An admitted fresh RT owner is required for activation')
        for node in self.nodes:
            node.expect('deploy-prepare 0 0 0 0', 'prepared')
        return manifest

    def start_node(self, node):
        node.expect('deploy-activate', 'activated')
        for plan in node.plans:
            row, _ = node.step(plan['user_core'], 0)
            if (row is None or row.task != plan['task'] or row.node != plan['node'] or row.generation != 1
                    or row.parameter_revision.hex() != self.package.dataset):
                raise RuntimeError('Native startup publication did not match the admitted project')

    def activate_at_boundary(self, manifest):
        if manifest != self.package.manifest:
            raise ValueError('Unexpected split SIL deployment')
        for node in self.nodes:
            self.start_node(node)

    def verify(self, manifest):
        self.verified_generation = None
        if manifest != self.package.manifest:
            return False
        for node in self.nodes:
            tasks = tuple(plan['task'] for plan in node.plans)
            if (node.deployment_status() != (1, tasks)
                    or node.applications() != (1, ((1, 0, 1),) * len(tasks))
                    or node.revision() != self.package.dataset
                    or node.executable_digest() != self.package.firmware):
                return False
            prefix, *commits = node.request('deploy-commits').split()
            if prefix != 'commits' or len(commits) != len(tasks) or any(int(value) < 1 for value in commits):
                return False
        self.verified_generation = 1
        return True
