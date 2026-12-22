"""BUILD-011C-02: single-owner, RT-A-only RAM firmware scope of LocalDeployment.

Uses the existing manifest/admission and local journal. RAM verification must
never commit a project, set previous_good, or fabricate an ICD-09 generation.
A separate journal is mandatory until actual project activation is supported.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

from services.deployment.local import LocalDeployment
from services.deployment.manifest import DeploymentManifest


SCOPE = 'AMP_FIRMWARE_RAM_ONLY'


class RamRuntime:
    """Physical target runtime adapter; no new wire protocol or trust provider."""
    def __init__(self, link, staging, *, wait=120, runtime_wait=120):
        if link.target != 'RT-A':
            raise ValueError('BUILD-011C physical scope is RT-A only')
        if not (5 <= wait <= 600 and 5 <= runtime_wait <= 600):
            raise ValueError('Timeout outside admitted range')
        self.link, self.staging = link, staging
        self.wait, self.runtime_wait = wait, runtime_wait

    def prepare(self, manifest):
        if (len(manifest.components) != 1 or manifest.components[0][0] != 'RT_A'
                or manifest.components[0][2]):
            raise ValueError('RAM firmware only: exactly RT_A, no app groups')
        _, digest, _ = manifest.components[0]
        image = self.staging.verify_component(digest)
        artifact = self.link.validate(image, digest)
        before = self.link.describe()
        if (artifact['scope'] != SCOPE or artifact['component_sha256'] != digest
                or artifact['project_activation_available'] or before['target'] != 'RT-A'
                or not before['healthy']):
            raise ValueError('Firmware admission or target baseline failed')
        return {'target_role':'RT-A', 'cid_sha256':before['cid_sha256'],
                'component_sha256':digest, 'fit_sha256':artifact['fit_sha256'],
                'previous_boot':before['boot'], 'previous_fit_sha256':before['status']['fit_sha256']}

    def activate_at_boundary(self, prepared, receipt):
        if (self.link.target != prepared['target_role'] or
                self.link.client.target != prepared['target_role'] or
                self.link.client.cid.hex() != prepared['cid_sha256']):
            raise ValueError('Target binding changed during prepare')
        image = self.staging.verify_component(prepared['component_sha256'])
        return self.link.activate_ram(image, prepared['component_sha256'],
                                      prepared['previous_fit_sha256'],
                                      transaction=UUID(hex=prepared['transaction']), receipt=receipt,
                                      expected_boot=prepared['previous_boot'], wait=self.wait,
                                      runtime_wait=self.runtime_wait)

    @staticmethod
    def bind(prepared, receipt):
        with receipt.open('rb') as stream:
            raw = stream.read(65537)
        if len(raw) > 65536:
            raise ValueError('Transport receipt exceeds journal bound')
        data = json.loads(raw)
        expected = {'schema':1, 'scope':SCOPE, 'target':prepared['target_role']}
        for name in ('cid_sha256','component_sha256','fit_sha256','previous_boot',
                     'previous_fit_sha256','transaction'):
            expected[name] = prepared[name]
        if any(data.get(k) != v for k,v in expected.items()):
            raise ValueError('Coordinator/transport receipt binding mismatch')
        return data

    def verify(self, prepared, receipt, *, fresh):
        data = self.bind(prepared, receipt)
        if data['state'] not in {'IN_DOUBT','VERIFIED_RAM_RUNNING'}:
            # Missing/only prepared receipt is not evidence that mutation is safe to retry.
            return False
        if fresh:
            self.link.reconcile_ram(transaction=UUID(hex=prepared['transaction']),
                                    receipt=receipt, runtime_wait=self.runtime_wait)
            data = self.bind(prepared, receipt)
        if data['state'] != 'VERIFIED_RAM_RUNNING':
            return False
        boot, status = data['verified_boot'], data['verified_status']
        return (boot['transaction'] == prepared['transaction'] and boot['boot_epoch'] != 0
                and boot != prepared['previous_boot'] and status['source'] == 1
                and status['transaction'] == boot['transaction']
                and status['boot_epoch'] == boot['boot_epoch']
                and status['fit_sha256'] == prepared['fit_sha256']
                and self.link.client.healthy(status))


class PhysicalRamDeployment(LocalDeployment):
    """Explicit RAM operation, sharing LocalDeployment authorization/admission/journal.

    The enclosing service must exclusively own the trusted journal directory;
    this is not a cross-process locking or production storage implementation.
    Owner incarnation records provenance, never substitutes for RT boot identity.
    """
    def __init__(self, path, *, authorize, admit, runtime, read_incarnation):
        super().__init__(Path(path), authorize=authorize, admit=admit, runtime=runtime,
                         read_incarnation=read_incarnation)
        self._scope(self.status())

    def _save(self, state):
        if os.name != 'nt':
            return super()._save(state)  # unchanged Linux directory fsync
        # Development Windows only: same atomic replacement and file flush;
        # directory durability is not claimed. Single control owner required.
        pending = self.path.with_suffix('.tmp')
        with pending.open('w', encoding='utf-8') as stream:
            json.dump(state, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(self.path)

    @staticmethod
    def _scope(state):
        if state.get('active') is not None or state.get('previous_good') is not None:
            raise ValueError('RAM scope cannot share an active project journal')
        if state.get('state') == 'IDLE' and set(state) == {'active','previous_good','target','state'} and state['target'] is None:
            return
        if (state.get('scope') != SCOPE or state.get('state') not in {'IN_DOUBT','RAM_VERIFIED'}
                or not isinstance(state.get('ram'),dict)):
            raise ValueError('Not a physical RAM journal')

    def _owner(self):
        value = self.read_incarnation()
        if not isinstance(value,str) or not value:
            raise RuntimeError('Deployment owner incarnation unavailable')
        return value

    def _receipt(self, prepared):
        txn = UUID(hex=prepared['transaction']).hex
        name = self.path.name + '.ram-' + txn + '.json'
        if prepared['receipt'] != name:
            raise ValueError('Invalid receipt reference')
        return self.path.parent / name

    def _admission(self, actor, raw, action):
        manifest = DeploymentManifest.parse(raw)
        if not self.authorize(actor, action, manifest.identity):
            raise PermissionError('Physical RAM operation denied')
        self._admitted(actor, raw, manifest)
        return manifest

    def activate_ram(self, actor, raw, *, confirmed=False):
        if confirmed is not True:
            raise PermissionError('Explicit operator confirmation required')
        manifest = self._admission(actor, raw, 'activate')
        state = self.status()
        self._scope(state)
        if state['state'] == 'IN_DOUBT':
            raise RuntimeError('RAM deployment requires read-only reconciliation')
        owner = self._owner()
        prepared = self.runtime.prepare(manifest)
        txn = uuid4().hex
        prepared.update(transaction=txn, receipt=self.path.name+'.ram-'+txn+'.json')
        receipt = self._receipt(prepared)
        if receipt.exists() or self._owner() != owner:
            raise RuntimeError('Transaction or owner changed during prepare')
        pending = {'active':None,'previous_good':None,'target':manifest.identity,
                   'state':'IN_DOUBT','scope':SCOPE,'target_manifest_sha256':sha256(raw).hexdigest(),
                   'owner_at_activation':owner,'ram':prepared}
        # Durable coordinator record precedes any transport side effect.
        self._save(pending)
        if self._owner() != owner:
            raise RuntimeError('Deployment owner changed before activation')
        self.runtime.activate_at_boundary(prepared, receipt)
        return self._finish(pending, receipt, owner, fresh=False)

    def reconcile_ram(self, actor, raw):
        manifest = self._admission(actor, raw, 'verify')
        state = self.status()
        self._scope(state)
        if (state['state'] not in {'IN_DOUBT','RAM_VERIFIED'} or state['target'] != manifest.identity
                or state['target_manifest_sha256'] != sha256(raw).hexdigest()):
            raise ValueError('Manifest differs from recorded RAM transaction')
        owner = self._owner()
        receipt = self._receipt(state['ram'])
        # Re-open uncertainty before fresh readback; even a prior RAM success
        # is historical only. Missing receipt cannot authorize a new reboot.
        pending = {key:value for key,value in state.items()
                   if key not in {'owner_at_verification','verification_error'}} | {'state':'IN_DOUBT'}
        self._save(pending)
        return self._finish(pending, receipt, owner, fresh=True)

    def _finish(self, pending, receipt, owner, *, fresh):
        try:
            verified = self.runtime.verify(pending['ram'], receipt, fresh=fresh)
        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
            self._save(pending | {'verification_error':type(error).__name__})
            return self.status()
        if not verified or self._owner() != owner:
            self._save(pending | {'verification_error':'READBACK_OR_OWNER_UNVERIFIED'})
            return self.status()
        result = pending | {'state':'RAM_VERIFIED','owner_at_verification':owner,
                            'project_activation':False,'project_generation':None}
        self._save(result)
        return result

    def _unsupported(self, *args, **kwargs):
        raise NotImplementedError('Full project activation/rollback is not implemented')

    activate = rollback = recover_failed_start = reconcile = _unsupported
