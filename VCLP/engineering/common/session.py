"""In-process engineering client over admitted host services (ICD-12)."""
from hashlib import sha256
import json

from core.catalog.catalog import canonical_bytes

from core.datasets.revision import Dataset, merge
from services.calibration.patch import materialize, revision_sets


class EngineeringSession:
    """Host dispatch-owner session with an admitted principal and read policy."""

    def __init__(self, principal, *, calibration, authorize, measurement=None,
                 recording_status=None, deployment_status=None, deployment_service=None):
        self.principal = principal
        self.calibration = calibration
        self.authorize = authorize
        self.measurement = measurement
        self.recording_status = recording_status
        self.deployment_status = deployment_status
        self.deployment_service = deployment_service
        self.closed = False
        self._transactions = {}
        self._patch_requests = {}
        self._patch_intents = {}
        self.calibration_fences = {}

    def close(self):
        self.closed = True

    def _check(self, action, resource):
        if self.closed or not self.authorize(self.principal, action, resource):
            raise PermissionError("engineering session access denied")

    def status(self):
        self._check("read", "runtime")
        calibration = self.calibration
        return {"active_revision": calibration.active.identity,
                "catalog_hash": calibration.catalog.sha256,
                "calibration_fault": calibration.fault}

    def catalog(self, *, parameters_only=False):
        self._check("read", "catalog")
        catalog = json.loads(self.calibration.catalog.export())
        if parameters_only:
            catalog["objects"] = [row for row in catalog["objects"]
                                  if row["kind"] in {"parameter", "curve", "map"}]
        return catalog

    def catalog_search(self, term='', *, parameters_only=False):
        catalog = self.catalog(parameters_only=parameters_only)
        term = term.casefold()
        return [row for row in catalog['objects'] if term in row['name'].casefold()]

    def compare(self, target):
        self._check("read", "dataset")
        verified = Dataset.load(self.calibration.catalog, target.serialized, target.identity)
        return self.calibration.active.compare(verified)

    def history(self):
        self._check("read", "dataset")
        return tuple(self.calibration.history)

    def stage(self, identity, base, target, time_ns, *, request_audit=None):
        self._check_new_transaction(identity)
        tx = self.calibration.stage(identity, self.principal, base, target, time_ns, request_audit=request_audit)
        self._transactions[identity] = tx
        return identity

    def stage_cell(self, identity, base, object_id, coordinates, value, time_ns, *, operation="set"):
        self._check_new_transaction(identity)
        tx = self.calibration.stage_cell(identity, self.principal, base, object_id,
                                         coordinates, value, time_ns, operation=operation)
        self._transactions[identity] = tx
        return identity

    def stage_scalar(self, identity, base, object_id, value, time_ns):
        self._check_new_transaction(identity)
        tx = self.calibration.stage_scalar(identity, self.principal, base, object_id, value, time_ns)
        self._transactions[identity] = tx
        return identity

    def stage_rollback(self, identity, previous, time_ns):
        self._check_new_transaction(identity)
        tx = self.calibration.stage_rollback(identity, self.principal, previous, time_ns)
        self._transactions[identity] = tx
        return identity

    def stage_patch(self, identity, base, edits, now, *, expected=None):
        self._check_new_transaction(identity)
        intent = canonical_bytes([base, edits, expected])
        request = sha256(intent).hexdigest()
        if identity in self._transactions:
            if self._patch_requests.get(identity) != request:
                raise ValueError('Transaction identity already used for different intent')
            tx = self._own(identity, 'read')
            return tx.target.identity
        current = self.calibration.active
        if expected is None:
            if current.identity != base:
                raise ValueError('stale calibration base')
        else:
            self._verify_patch_revisions(base, edits, expected, current)
        target = materialize(self.calibration.catalog, current, edits,
                             lambda obj: self.authorize(self.principal, 'CELL', obj))
        self.stage(identity, current.identity, target, now, request_audit=(base, request))
        self._patch_requests[identity] = request
        if expected is not None:
            self._patch_intents[identity] = intent
        return target.identity

    def _verify_patch_revisions(self, base, edits, expected, current):
        if not isinstance(edits, list) or not 1 <= len(edits) <= 128:
            raise ValueError('Invalid calibration edits')
        objects = [edit.get('object') if isinstance(edit, dict) else None for edit in edits]
        if any(not isinstance(key, str) for key in objects):
            raise ValueError('Invalid patch write set')
        original = self.calibration.history.get(base)
        if original is None:
            raise ValueError('Unknown calibration base')
        if not all(self.authorize(self.principal, 'CELL', key) for key in objects):
            raise PermissionError('Calibration edit object is denied')
        keys = ('objects', 'dependencies')
        if not isinstance(expected, dict) or set(expected) != set(keys):
            raise ValueError('Expected object and dependency revision sets are required')
        baseline = dict(zip(keys, revision_sets(self.calibration.catalog, original, objects)))
        if expected != baseline:
            raise ValueError('Expected revisions do not match the authoritative base and dependency set')
        actual = dict(zip(keys, revision_sets(self.calibration.catalog, current, objects)))
        conflicts = sorted(key for kind in keys for key, revision in baseline[kind].items()
                           if actual[kind].get(key) != revision)
        if conflicts:
            raise ValueError('Calibration conflict: ' + ', '.join(conflicts))

    def merge_datasets(self, base, left, right):
        self._check('read', 'dataset')
        return merge(self.calibration.catalog, base, left, right)

    def _check_new_transaction(self, identity):
        self._check("stage", "calibration")
        if identity in self.calibration.transactions and identity not in self._transactions:
            raise PermissionError("transaction is outside this session")

    def _own(self, identity, action):
        self._check(action, "calibration")
        if identity not in self._transactions:
            raise PermissionError("transaction is outside this session")
        return self._transactions[identity]

    def validate(self, identity, time_ns):
        self.calibration.validate(self._own(identity, "validate"), time_ns)

    def prepare(self, identity, time_ns):
        tx = self._own(identity, "prepare")
        current = self.calibration.active
        if tx.base != current.identity and identity in self._patch_intents:
            base, edits, expected = json.loads(self._patch_intents[identity])
            self._verify_patch_revisions(base, edits, expected, current)
            target = materialize(self.calibration.catalog, current, edits,
                                 lambda obj: self.authorize(self.principal, 'CELL', obj))
            tx = self.calibration.rebase_staged(tx, target, time_ns, request_audit=(base, self._patch_requests[identity]))
            self._transactions[identity] = tx
        self.calibration.prepare(tx, time_ns)

    def activate_at_boundary(self, identity, time_ns):
        self.calibration.activate_at_boundary(self._own(identity, "activate"), time_ns)

    def reconcile(self, identity, time_ns):
        self.calibration.reconcile(self._own(identity, 'activate'), time_ns)

    def abort(self, identity, time_ns):
        self.calibration.abort(self._own(identity, "abort"), time_ns)

    def outcome(self, identity):
        self._own(identity, "read")
        return self.calibration.transactions[identity][1]

    def sample(self, accesses, generation, catalog_hash):
        self._check("read", "measurement")
        if self.measurement is None:
            raise LookupError("measurement session unavailable")
        return self.measurement.sample(accesses, generation, catalog_hash)

    def recording(self):
        self._check("read", "recording")
        if self.recording_status is None:
            raise LookupError("recording status unavailable")
        return self.recording_status()

    def deployment(self):
        self._check("read", "deployment")
        if self.deployment_service is not None:
            return self.deployment_service.status()
        if self.deployment_status is None:
            raise LookupError("deployment status unavailable")
        return self.deployment_status()


    def validate_deployment(self, manifest):
        return self._deploy("validate", manifest)

    def activate_deployment(self, manifest):
        return self._deploy("activate", manifest)

    def rollback_deployment(self, manifest):
        return self._deploy("rollback", manifest)

    def reconcile_deployment(self, manifest):
        return self._deploy("verify", manifest)

    def recover_deployment(self, manifest):
        self._check("rollback", "deployment")
        if self.deployment_service is None:
            raise LookupError("deployment service unavailable")
        return self.deployment_service.recover_failed_start(self.principal, manifest)

    def _deploy(self, action, manifest):
        self._check(action, "deployment")
        if self.deployment_service is None:
            raise LookupError("deployment service unavailable")
        operation = "reconcile" if action == "verify" else action
        return getattr(self.deployment_service, operation)(self.principal, manifest)
