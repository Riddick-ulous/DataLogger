"""One local parameter bank, controlled on its owning dispatch thread."""
from dataclasses import dataclass
import json
from threading import get_ident
from typing import Callable
from uuid import UUID

from core.datasets.revision import Dataset


@dataclass(frozen=True)
class Transition:
    transaction: UUID
    actor: str
    base: str
    target: str
    time_ns: int
    phase: str
    outcome: str
    requested_base: str | None = None
    request_sha256: str | None = None


@dataclass(frozen=True)
class Transaction:
    identity: UUID
    actor: str
    base: str
    target: Dataset


class LocalCalibration:
    """Stage independently; reserve the inactive bank for one boundary apply.

    Runtime operations run on the same thread that owns native dispatch.
    A rollback is an ordinary transaction targeting a previously active dataset.
    """
    def __init__(self, catalog, active, runtime, *, authorize: Callable, journal: Callable):
        self.catalog = catalog
        self.active = Dataset.load(catalog, active.serialized, active.identity)
        self.runtime = runtime
        if runtime.revision() != self.active.identity:
            raise ValueError("runtime does not have the initial dataset")
        self.authorize = authorize
        self.journal = journal
        self.owner = get_ident()
        self.pending = None
        self.history = {self.active.identity: self.active}
        self.transactions = {}
        self.cell_requests = {}
        read_history = getattr(journal, "recovered_requests", None)
        self.recovered = read_history() if read_history else {}
        self.fault = any(item[2] == "IN_DOUBT" for item in self.recovered.values())

    def _record(self, tx, now, phase, outcome, *, request_audit=None):
        try:
            self.journal(Transition(tx.identity, tx.actor, tx.base, tx.target.identity,
                                    now, phase, outcome, *(request_audit or (None, None))))
        except Exception:
            self.fault = True
            raise

    def _check_owner(self):
        if get_ident() != self.owner:
            raise RuntimeError("local calibration requires the dispatch owner")
        if self.fault:
            raise RuntimeError("local calibration requires reconciliation")

    def _authorize(self, tx, now, phase):
        if not self.authorize(tx.actor, phase, tx.target.identity):
            self._record(tx, now, phase, "REJECTED")
            raise PermissionError("calibration authorization failed")

    def recovered_outcome(self, identity, actor):
        owner, target, status = self.recovered[identity]
        if actor != owner or not self.authorize(actor, "STATUS", target):
            raise PermissionError("calibration transaction status denied")
        return status

    def stage(self, identity, actor, base, target, now, *, request_audit=None):
        self._check_owner()
        if not isinstance(identity, UUID) or identity.int == 0:
            raise ValueError("a nonzero transaction UUID is required")
        tx = Transaction(identity, actor, base, target)
        self._authorize(tx, now, "STAGE")
        if identity in self.recovered:
            raise ValueError("transaction identity already recorded in calibration audit")
        if identity in self.transactions:
            existing, state = self.transactions[identity]
            if existing != tx or state != "STAGED":
                raise ValueError("transaction identity already used")
            return existing
        self._record(tx, now, "STAGE", "SUCCEEDED", request_audit=request_audit)
        self.transactions[identity] = (tx, "STAGED")
        return tx

    def stage_cell(self, identity, actor, base, object_id, coordinates, value, now, *, operation="set"):
        """Stage a single replacement under an exact base and object capability."""
        self._check_owner()
        if not self.authorize(actor, "CELL", object_id):
            raise PermissionError("calibration cell access denied")
        if operation not in {"set", "add"} or type(value) not in (int, float):
            raise ValueError("invalid calibration cell operation")
        existing = self.transactions.get(identity)
        revision = self.history.get(base) if existing else self.active
        if revision is None or revision.identity != base:
            raise ValueError("stale calibration base")
        descriptor = self.catalog.resolve(self.catalog.handle(object_id))
        kind = descriptor["kind"]
        dimensions = {"curve": 1, "map": 2}.get(kind)
        if dimensions is None or len(coordinates) != dimensions or any(
                type(index) is not int or index < 0 for index in coordinates):
            raise ValueError("invalid calibration cell coordinates")
        parameters = json.loads(revision.serialized)["parameters"]
        values = parameters[descriptor["object_id"]]["values"]
        try:
            row, index = (values[coordinates[0]], coordinates[1]) if dimensions == 2 else (
                values, coordinates[0])
            row[index] = value if operation == "set" else row[index] + value
        except IndexError as error:
            raise ValueError("calibration cell is out of bounds") from error
        target = Dataset.create(self.catalog, parameters)
        request = (base, object_id, tuple(coordinates), operation, value)
        if existing:
            if self.cell_requests.get(identity) != request or existing[0] != Transaction(
                    identity, actor, base, target):
                raise ValueError("transaction identity already used")
            return existing[0]
        tx = self.stage(identity, actor, base, target, now)
        self.cell_requests[identity] = request
        return tx

    def stage_scalar(self, identity, actor, base, object_id, value, now):
        """Stage a Catalog-validated scalar replacement against an exact base."""
        self._check_owner()
        if not self.authorize(actor, "CELL", object_id):
            raise PermissionError("calibration scalar access denied")
        if self.active.identity != base:
            raise ValueError("stale calibration base")
        descriptor = self.catalog.resolve(self.catalog.handle(object_id))
        if descriptor["kind"] != "parameter" or type(value) not in (int, float, bool):
            raise ValueError("scalar edit requires a numerical Catalog parameter")
        parameters = json.loads(self.active.serialized)["parameters"]
        key = descriptor["object_id"]
        if key not in parameters:
            raise ValueError("parameter is not admitted in the active dataset")
        parameters[key] = value
        return self.stage(identity, actor, base, Dataset.create(self.catalog, parameters), now)

    def stage_rollback(self, identity, actor, previous, now):
        self._check_owner()
        if previous not in self.history:
            raise ValueError("rollback target was never active")
        return self.stage(identity, actor, self.active.identity, self.history[previous], now)

    def validate(self, tx, now):
        self._check_owner()
        self._authorize(tx, now, "VALIDATE")
        if self.transactions.get(tx.identity) != (tx, "STAGED"):
            raise ValueError("transaction is not staged")
        try:
            if tx.base != self.active.identity or self.runtime.revision() != tx.base:
                raise ValueError("stale calibration base")
            Dataset.load(self.catalog, tx.target.serialized, tx.target.identity)
        except ValueError:
            self._record(tx, now, "VALIDATE", "REJECTED")
            raise
        self._record(tx, now, "VALIDATE", "SUCCEEDED")

    def rebase_staged(self, tx, target, now, *, request_audit):
        """Record a verified patch target before attempting native preparation."""
        self._check_owner()
        if self.transactions.get(tx.identity) != (tx, "STAGED"):
            raise ValueError("transaction is not staged")
        if self.pending is not None:
            raise RuntimeError("local bank already reserved")
        if self.runtime.revision() != self.active.identity:
            raise ValueError("native calibration has changed")
        updated = Transaction(tx.identity, tx.actor, self.active.identity,
                              Dataset.load(self.catalog, target.serialized, target.identity))
        self._authorize(updated, now, "PREPARE")
        self._record(updated, now, "PREPARE", "STARTED", request_audit=request_audit)
        self.transactions[tx.identity] = (updated, "STAGED")
        return updated

    def prepare(self, tx, now):
        self._check_owner()
        self._authorize(tx, now, "PREPARE")
        if self.transactions.get(tx.identity) != (tx, "STAGED"):
            raise ValueError("transaction is not staged")
        if self.pending is not None:
            self._record(tx, now, "PREPARE", "REJECTED")
            raise RuntimeError("local bank already reserved")
        self.validate(tx, now)
        try:
            self.runtime.prepare(tx.base, tx.target)
        except (ValueError, RuntimeError):
            self._record(tx, now, "PREPARE", "REJECTED")
            raise
        self.pending = tx
        self.transactions[tx.identity] = (tx, "PREPARED")
        self._record(tx, now, "PREPARE", "SUCCEEDED")

    def activate_at_boundary(self, tx, now):
        self._check_owner()
        self._authorize(tx, now, "ACTIVATE")
        if self.pending is None or self.pending != tx:
            raise ValueError("transaction is not prepared")
        self._record(tx, now, "ACTIVATE", "STARTED")
        try:
            self.runtime.activate()
            if self.runtime.revision() != tx.target.identity:
                raise RuntimeError("active bank revision verification failed")
            self._record(tx, now, "ACTIVATE", "SUCCEEDED")
            self._record(tx, now, "VERIFY", "SUCCEEDED")
            self._record(tx, now, "COMMIT", "SUCCEEDED")
        except Exception:
            self.fault = True
            self.transactions[tx.identity] = (tx, "IN_DOUBT")
            self._record(tx, now, "ACTIVATE", "IN_DOUBT")
            raise
        self.active = tx.target
        self.history[self.active.identity] = self.active
        self.transactions[tx.identity] = (tx, "APPLIED")
        self.pending = None

    def reconcile(self, tx, now):
        """Resolve only a live in-doubt transaction using native bank readback."""
        if get_ident() != self.owner or self.transactions.get(tx.identity) != (tx, 'IN_DOUBT'):
            raise ValueError('No live uncertain transaction to reconcile')
        if any(item[2] == 'IN_DOUBT' for item in self.recovered.values()):
            raise ValueError('A prior boot has unresolved calibration evidence')
        self._authorize(tx, now, 'RECONCILE')
        revision = self.runtime.revision()
        if revision == tx.target.identity:
            self._record(tx, now, 'RECONCILE', 'SUCCEEDED')
            self.active = tx.target
            self.history[revision] = tx.target
            self.transactions[tx.identity] = (tx, 'APPLIED')
        elif revision == tx.base:
            self.runtime.abort()
            self._record(tx, now, 'RECONCILE', 'FAILED')
            self.transactions[tx.identity] = (tx, 'ABORTED')
        else:
            raise ValueError('Native revision differs from both recorded candidates')
        self.pending = None
        self.fault = False

    def abort(self, tx, now):
        self._check_owner()
        self._authorize(tx, now, "ABORT")
        entry = self.transactions.get(tx.identity)
        if entry not in ((tx, "STAGED"), (tx, "PREPARED")):
            raise ValueError("transaction cannot be aborted")
        if self.pending == tx:
            self.runtime.abort()
            self.pending = None
        self.transactions[tx.identity] = (tx, "ABORTED")
        self._record(tx, now, "ABORT", "SUCCEEDED")
