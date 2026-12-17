"""Bounded ICD-09 staging for authored Host projects pending executable admission."""
from hashlib import sha256
import json

from core.catalog.catalog import canonical_bytes
from engineering.common.session import EngineeringSession
from engineering.common.system_status import view
from engineering.sysadmin.project_process import check_project_profile, inspect_project_bundle
from engineering.sysadmin.application_profile import DEFAULT_LOG_CHANNELS, log_channel_limit
from services.deployment.local import LocalDeployment
from services.deployment.manifest import DeploymentManifest
from services.deployment.staging import ComponentStaging
from services.logging.plan import LoggingTable
from services.mdf.native_segments import persist


class ProjectStaging:
    """One loopback owner. Uploaded bytes never reach the native process launcher."""

    MAX_BUNDLES = 4
    MAX_BYTES = 8 * 1024 * 1024
    MAX_METADATA = 256 * 1024
    validation_scope = "HOST_METADATA_ONLY"

    def __init__(self, root, authorize):
        self.root, self.authorize = root, authorize
        root.mkdir(mode=0o700, parents=True, exist_ok=True)

        def staging_access(actor, action, resource):
            return action in {"read", "validate"} and authorize(actor, action, resource)

        self.deployment = LocalDeployment(root / 'state.json', authorize=staging_access,
                                          admit=self._validate, runtime=None)
        self.session = EngineeringSession('operator', calibration=None, authorize=staging_access,
                                          deployment_service=self.deployment)

    def _open(self, raw, sizes=None):
        manifest = DeploymentManifest.parse(raw)
        check_project_profile(manifest)
        definition = json.loads(raw)
        del definition['deployment_id']
        if sha256(canonical_bytes(definition)).hexdigest() != manifest.identity:
            raise ValueError('Deployment identity does not match manifest')
        directory = self.root / sha256(raw).hexdigest()
        admission = directory / 'sizes.json'
        if admission.is_file():
            admitted = json.loads(admission.read_bytes())
            if sizes is not None and sizes != admitted:
                raise ValueError('Component sizes differ from the staged declaration')
        elif sizes is None:
            raise ValueError('Stage the bundle and declare component sizes first')
        else:
            references = {*manifest.references(), manifest.catalog}
            firmware = manifest.components[0][1]
            if (not isinstance(sizes, dict) or set(sizes) != references
                    or any(type(size) is not int or not 1 <= size <= (
                        self.MAX_BYTES if digest == firmware else self.MAX_METADATA)
                        for digest, size in sizes.items())
                    or sum(sizes.values()) > self.MAX_BYTES):
                raise ValueError('Component sizes exceed authored staging admission')
            if not directory.exists() and sum(path.is_dir() for path in self.root.iterdir()) >= self.MAX_BUNDLES:
                raise ValueError('Authored staging is at capacity')
            directory.mkdir(mode=0o700, exist_ok=True)
            admission.with_suffix('.tmp').unlink(missing_ok=True)
            persist(admission, canonical_bytes(sizes))
            admitted = sizes
        return manifest, ComponentStaging(directory, admitted, chunk_limit=16 * 1024)

    def transfer_status(self, raw, sizes=None):
        if not self.authorize('operator', 'stage', 'deployment'):
            raise PermissionError('Authored staging denied')
        _, staging = self._open(raw, sizes)
        return {key: staging.status(key) for key in staging.components}

    def upload(self, raw, digest, offset, data):
        if not self.authorize('operator', 'stage', 'deployment'):
            raise PermissionError('Authored upload denied')
        _, staging = self._open(raw)
        return staging.upload_chunk(digest, offset, data)

    def _validate(self, actor, raw):
        manifest, staging = self._open(raw)
        for digest in staging.components:
            status = staging.status(digest)
            if status['received'] != status['expected']:
                raise ValueError(f'Incomplete component: {digest}')
            staging.verify_component(digest)
        project = inspect_project_bundle(manifest, staging.root)
        limit = log_channel_limit(project.descriptor.get('log_channel_limit', DEFAULT_LOG_CHANNELS))
        table = LoggingTable.compile(project.logging, project.catalog, channel_limit=limit, rate_limit=256)
        if not 1_000_000 <= project.period <= 1_000_000_000 or any(
                selection.interval_ns < project.period for selection in table.selections):
            raise ValueError('Logging or release rate exceeds the authored loopback profile')
        receipt = staging.root / 'validation.json'
        evidence = canonical_bytes({
            'scope': self.validation_scope,
            'manifest_sha256': sha256(raw).hexdigest(),
            'executable_sha256': manifest.components[0][1],
            'components': staging.components,
        })
        if receipt.is_file():
            if receipt.read_bytes() != evidence:
                raise RuntimeError('Stored authored validation evidence differs')
        else:
            receipt.with_suffix('.tmp').unlink(missing_ok=True)
            persist(receipt, evidence)
        return manifest

    def validation_evidence(self, raw):
        return json.loads((self.root / sha256(raw).hexdigest() / 'validation.json').read_bytes())

    def system_status(self):
        return view(deployment="STAGING_ONLY")

