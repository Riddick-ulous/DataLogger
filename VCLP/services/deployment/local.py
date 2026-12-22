"""ICD-09 local deployment state with an explicit runtime admission boundary."""
from hashlib import sha256
import json
import os

from services.deployment.manifest import DeploymentManifest


class LocalDeployment:
    """Single control owner. Runtime adapter owns prepare, activation and verify.

    After a possible partial activation, require reconciliation before another
    change. The last verified deployment remains available for readback.
    """

    def __init__(self, path, *, authorize, admit, runtime, read_generation=None, read_incarnation=None):
        self.path, self.authorize, self.admit, self.runtime = path, authorize, admit, runtime
        self.read_generation = read_generation
        self.read_incarnation = read_incarnation
        if not path.exists():
            self._save({"active": None, "previous_good": None, "target": None, "state": "IDLE"})

    def status(self):
        return json.loads(self.path.read_bytes())

    def _save(self, state):
        pending = self.path.with_suffix(".tmp")
        with pending.open("w", encoding="utf-8") as file:
            json.dump(state, file, sort_keys=True)
            file.flush()
            os.fsync(file.fileno())
        pending.replace(self.path)
        directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def validate(self, actor, raw):
        manifest = DeploymentManifest.parse(raw)
        if not self.authorize(actor, "validate", manifest.identity):
            raise PermissionError("deployment validation denied")
        return self._admitted(actor, raw, manifest).identity

    def _admitted(self, actor, raw, manifest):
        if self.admit(actor, raw) != manifest:
            raise ValueError("deployment admission changed manifest identity")
        return manifest

    def activate(self, actor, raw):
        return self._apply(actor, raw, "activate")

    def rollback(self, actor, raw):
        return self._apply(actor, raw, "rollback")

    def recover_failed_start(self, actor, raw):
        """Restore the exact last verified manifest after a confirmed start fault."""
        manifest = DeploymentManifest.parse(raw)
        digest = sha256(raw).hexdigest()
        if not self.authorize(actor, "rollback", manifest.identity):
            raise PermissionError("deployment recovery denied")
        state = self.status()
        if (state["state"] != "IN_DOUBT" or state["active"] != manifest.identity or
                state.get("active_manifest_sha256") != digest or self.read_generation is None):
            raise ValueError("recovery requires the last verified manifest")
        self._admitted(actor, raw, manifest)
        self._check_incarnation(state, "target_incarnation")
        prepared = self.runtime.prepare_failed_start_recovery(manifest)
        pending = state | {"target": manifest.identity, "target_manifest_sha256": digest,
                           "recovering": True}
        self._save(pending)
        self.runtime.recover_failed_start_at_boundary(prepared)
        return self._verify_and_commit(pending, manifest, digest)

    def reconcile(self, actor, raw):
        """Resolve an interrupted commit only with a fresh target readback."""
        manifest = DeploymentManifest.parse(raw)
        if not self.authorize(actor, "verify", manifest.identity):
            raise PermissionError("deployment verification denied")
        state = self.status()
        if (state["state"] != "IN_DOUBT" or state["target"] != manifest.identity or
                state.get("target_manifest_sha256") != sha256(raw).hexdigest()):
            raise ValueError("manifest is not the pending deployment")
        self._admitted(actor, raw, manifest)
        return self._verify_and_commit(state, manifest, sha256(raw).hexdigest())

    def recover_restarted_owner(self, actor, raw):
        """Local explicit cold recovery. The adapter must prove old owners retired."""
        manifest, digest = DeploymentManifest.parse(raw), sha256(raw).hexdigest()
        if not self.authorize(actor, "rollback", manifest.identity):
            raise PermissionError("deployment recovery denied")
        state = self.status()
        if (state["state"] not in {"COMMITTED", "IN_DOUBT"} or state["active"] != manifest.identity
                or state.get("active_manifest_sha256") != digest
                or self.read_incarnation is None or self.read_generation is None):
            raise ValueError("recovery requires the last verified manifest and owner fencing")
        incarnation = self.read_incarnation()
        retired = state.get("target_incarnation") or state.get("active_incarnation")
        if not incarnation or not retired or retired == incarnation:
            raise RuntimeError("recovery requires a new owner incarnation")
        self._admitted(actor, raw, manifest)
        if state["state"] == "COMMITTED":
            state |= {"target": manifest.identity, "target_manifest_sha256": digest,
                      "target_incarnation": retired, "state": "IN_DOUBT"}
            self._save(state)
        prepared = self.runtime.prepare_restarted_owner(manifest, state)
        pending = state | {"target": manifest.identity, "target_manifest_sha256": digest,
                           "target_incarnation": incarnation, "recovering": True}
        self._save(pending)
        self.runtime.activate_at_boundary(prepared)
        return self._verify_and_commit(pending, manifest, digest)

    def _apply(self, actor, raw, action):
        manifest = DeploymentManifest.parse(raw)
        if not self.authorize(actor, action, manifest.identity):
            raise PermissionError(f"deployment {action} denied")
        state = self.status()
        if state["state"] == "IN_DOUBT":
            raise RuntimeError("deployment requires reconciliation")
        incarnation = self._check_incarnation(state, "active_incarnation")
        digest = sha256(raw).hexdigest()
        if action == "rollback" and (manifest.identity != state["previous_good"] or
                state.get("previous_good_manifest_sha256", digest) != digest):
            raise ValueError("rollback target differs from previous-good")
        self._admitted(actor, raw, manifest)
        # Prepare may reject before any active runtime is disturbed.
        prepared = self.runtime.prepare(manifest)
        pending = state | {"target": manifest.identity, "state": "IN_DOUBT", "target_manifest_sha256": digest}
        if incarnation is not None:
            pending["target_incarnation"] = incarnation
        self._save(pending)
        self.runtime.activate_at_boundary(prepared)
        return self._verify_and_commit(pending, manifest, digest)

    def _check_incarnation(self, state, field):
        if self.read_incarnation is None:
            return None
        current = self.read_incarnation()
        expected = state.get(field)
        if expected is None and state.get(field.removesuffix("_incarnation")) is not None:
            raise RuntimeError("deployment owner incarnation unrecorded; outcome unverified")
        if not current or expected is not None and expected != current:
            raise RuntimeError("deployment owner incarnation changed; outcome unverified")
        return current

    def _verify_and_commit(self, state, manifest, digest):
        incarnation = self._check_incarnation(state, "target_incarnation")
        if not self.runtime.verify(manifest):
            raise RuntimeError("deployment activation verification failed")
        committed = {"active": manifest.identity, "previous_good": state["active"],
                     "target": None, "state": "COMMITTED",
                     "active_manifest_sha256": digest}
        if incarnation is not None:
            committed["active_incarnation"] = incarnation
        if state.get("recovering"):
            committed["previous_good"] = state["previous_good"]
            if "previous_good_manifest_sha256" in state:
                committed["previous_good_manifest_sha256"] = state["previous_good_manifest_sha256"]
        elif "active_manifest_sha256" in state:
            committed["previous_good_manifest_sha256"] = state["active_manifest_sha256"]
        if self.read_generation is not None:
            generation = self.read_generation()
            if type(generation) is not int or generation <= state.get("active_generation", 0):
                raise RuntimeError("deployment generation readback failed")
            committed["active_generation"] = generation
        self._save(committed)
        return manifest.identity
