"""Local Engineering deployment service over the prelinked host owner."""

from hashlib import sha256
import json
from secrets import token_hex

from engineering.common.session import EngineeringSession
from engineering.common.system_status import view
from services.deployment.local import LocalDeployment
from services.deployment.manifest import DeploymentManifest, admit_deployment
from services.deployment.native import NativePublication, PrelinkedDeployment
from services.deployment.staging import ComponentStaging


class NativeOwnerPipe:
    """Single management writer on an inherited, dedicated host owner pipe."""

    def __init__(self, commands, replies):
        self.commands, self.replies = commands, replies
        self.synchronized = False

    def _sync(self):
        # A previous manager might have died before consuming its reply.
        nonce = token_hex(16)
        self.commands.write(f"sync {nonce}\n")
        self.commands.flush()
        for _ in range(8):
            reply = self.replies.readline(256)
            if not reply.endswith("\n"):
                break
            if reply == f"sync {nonce}\n":
                self.synchronized = True
                return
        raise RuntimeError("native owner reconnect fence unavailable")

    def _request(self, verb, candidate="-"):
        if not isinstance(candidate, str) or not candidate.isascii() or (not candidate.isalnum() and candidate != "-"):
            raise ValueError("invalid prelinked selector")
        if not self.synchronized:
            self._sync()
        self.commands.write(f"{verb} {candidate}\n")
        self.commands.flush()
        reply = self.replies.readline(256)
        if not reply.endswith("\n"):
            raise RuntimeError("native owner reply unavailable")
        return reply.strip()

    def prepare(self, candidate):
        if self._request("prepare", candidate) != "ok":
            raise ValueError("prelinked candidate not available at this generation")

    def activate_at_boundary(self, candidate):
        if self._request("activate", candidate) != "ok":
            raise RuntimeError("native activation failed")

    def prepare_failed_start_recovery(self, candidate):
        if self._request("prepare-recovery", candidate) != "ok":
            raise RuntimeError("native recovery prepare rejected")

    def recover_failed_start_at_boundary(self, candidate):
        if self._request("recover", candidate) != "ok":
            raise RuntimeError("native recovery start failed")

    def operating_state(self):
        fields = self._request("status").split()
        if len(fields) != 2:
            raise RuntimeError("native owner state unavailable")
        return {"local": fields[0], "aggregate": fields[1]}

    def readback(self):
        fields = self._request("read").split()
        if len(fields) != 4:
            raise RuntimeError("native readback unavailable")
        candidate, generation, bits, independent = fields
        return candidate, NativePublication(int(generation), (int(bits), int(independent)))


def resource_report(profile, path):
    from core.admission.resources import evaluate

    with path.open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError('Resource artifact exceeds the host bound')
    return evaluate(profile, json.loads(raw))


class EngineeringDeployment:
    """Host composition of the existing staging, admission and deployment owners."""

    def __init__(self, root, profile, owner, principal, authorize, *, runtime=None, extra_references=()):
        self.principal, self.authorize = principal, authorize
        self.manifests = frozenset(profile["manifest_digests"])
        self.staging = ComponentStaging(root / "stage", profile["components"])
        self.owner = owner
        self.extra_references = tuple(extra_references)
        self.resource_profile = profile.get("resource_profile")
        self.runtime = runtime if runtime is not None else PrelinkedDeployment(
            owner, target=profile["target"], fixed_components=tuple(profile["fixed_components"]),
            candidates=profile["candidates"])

        def resources(manifest, components):
            self.runtime.check_candidate(manifest)
            return self.resource_profile is None or resource_report(
                self.resource_profile, components[manifest.resources])['admitted']

        def admit(actor, raw):
            return admit_deployment(
                raw, actor=actor, authorize=authorize, hardware=profile["hardware"],
                catalog=profile["catalog"], abi=tuple(profile["abi"]), staging=self.staging,
                verify_bundle=lambda data, _: sha256(data).hexdigest() in self.manifests,
                admit_resources=resources, extra_references=self.extra_references)

        self.deployment = LocalDeployment(root / "state.json", authorize=authorize, admit=admit,
                                          runtime=self.runtime, read_generation=lambda: self.runtime.verified_generation)
        self.session = EngineeringSession(principal, calibration=None, authorize=authorize,
                                          deployment_service=self.deployment)

    def describe_resources(self, raw):
        manifest = DeploymentManifest.parse(raw)
        self._check_manifest(manifest, raw, 'read')
        if self.resource_profile is None:
            return {'scope': 'UNCONFIGURED', 'physical_timing': 'UNKNOWN'}
        return resource_report(self.resource_profile, self.staging.verify_component(manifest.resources))

    def transfer_status(self, raw):
        manifest = DeploymentManifest.parse(raw)
        self._check_manifest(manifest, raw, "stage")
        return {key: self.staging.status(key) for key in self._references(manifest)}

    def upload(self, raw, digest, offset, data):
        manifest = DeploymentManifest.parse(raw)
        self._check_manifest(manifest, raw, "stage")
        if digest not in self._references(manifest):
            raise ValueError("component is outside manifest")
        return self.staging.upload_chunk(digest, offset, data)

    def _references(self, manifest):
        return dict.fromkeys((*manifest.references(), *self.extra_references))

    def _check_manifest(self, manifest, raw, action):
        if (not self.authorize(self.principal, action, manifest.identity)
                or sha256(raw).hexdigest() not in self.manifests):
            raise PermissionError("manifest is not authorized")

    def system_status(self):
        deployment = self.session.deployment()
        try:
            operating = self.owner.operating_state()
        except (OSError, RuntimeError):
            operating = None
        return view(operating=operating, deployment=deployment["state"])

    def readback(self):
        if not self.authorize(self.principal, "read", "deployment"):
            raise PermissionError("deployment readback denied")
        selector, publication = self.owner.readback()
        return {"selector": selector, "generation": publication.generation, "values": publication.values}
