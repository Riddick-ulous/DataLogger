"""Validation for the ICD-09 deployment manifest's local host subset."""
from dataclasses import dataclass
import json
import re
from uuid import UUID


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
        raise ValueError("a canonical SHA-256 reference is required")
    return value[7:]


def _uuid(value):
    if not isinstance(value, str):
        raise ValueError("manifest identity must be a UUID string")
    identity = UUID(value)
    if not identity.int:
        raise ValueError("manifest identity must be nonzero")
    return identity


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"duplicate manifest key: {key}")
        result[key] = value
    return result


@dataclass(frozen=True)
class DeploymentManifest:
    identity: str
    project: UUID
    variant: UUID
    catalog: str
    hardware: str
    abi: tuple
    components: tuple
    dataset: str
    logging: str
    resources: str

    @classmethod
    def parse(cls, raw):
        if not isinstance(raw, bytes) or len(raw) > 1024 * 1024:
            raise ValueError("manifest is outside the host parser bound")
        data = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(data, dict) or set(data) != {
            "deployment_id", "project_id", "variant_id", "catalog_hash", "hardware_profile",
            "components", "dataset", "logging", "resources", "abi"
        }:
            raise ValueError("invalid deployment manifest fields")
        abi = data["abi"]
        if not isinstance(abi, dict) or set(abi) != {"major", "minor"} or any(
                type(value) is not int or not 0 <= value <= 65535 for value in abi.values()):
            raise ValueError("invalid deployment ABI")
        hardware = data["hardware_profile"]
        if not isinstance(hardware, str) or not hardware:
            raise ValueError("deployment hardware profile is required")
        components = data["components"]
        if not isinstance(components, dict) or not components:
            raise ValueError("deployment requires at least one component group")
        groups = []
        for target, group in sorted(components.items()):
            binary = {"RT_A": "firmware", "RT_B": "firmware", "Linux": "image"}.get(target)
            if binary is None or not isinstance(group, dict) or set(group) != {binary, "apps"}:
                raise ValueError("unsupported deployment component group")
            if not isinstance(group["apps"], list):
                raise ValueError("application component list required")
            apps = tuple(_digest(app) for app in group["apps"])
            if len(set(apps)) != len(apps):
                raise ValueError("duplicate application component")
            groups.append((target, _digest(group[binary]), apps))
        return cls(_digest(data["deployment_id"]), _uuid(data["project_id"]),
                   _uuid(data["variant_id"]), _digest(data["catalog_hash"]), hardware,
                   (abi["major"], abi["minor"]), tuple(groups), _digest(data["dataset"]),
                   _digest(data["logging"]), _digest(data["resources"]))

    def references(self):
        yield from (self.dataset, self.logging, self.resources)
        for _, binary, apps in self.components:
            yield binary
            yield from apps


def compatibility_issues(manifest, *, hardware, catalog, abi):
    """Necessary host compatibility checks; not authentication or admission."""
    issues = []
    if hardware != manifest.hardware:
        issues.append("HARDWARE_PROFILE_MISMATCH")
    if catalog != manifest.catalog:
        issues.append("CATALOG_MISMATCH")
    if abi[0] != manifest.abi[0]:
        issues.append("ABI_MAJOR_MISMATCH")
    if abi[1] < manifest.abi[1]:
        issues.append("ABI_MINOR_UNSUPPORTED")
    return tuple(issues)


def admit_deployment(raw, *, actor, authorize, hardware, catalog, abi,
                     staging, verify_bundle, admit_resources, extra_references=()):
    """Return a parsed manifest only after authorization and all local checks."""
    manifest = DeploymentManifest.parse(raw)
    if not authorize(actor, "validate", manifest.identity):
        raise PermissionError("deployment validation denied")
    if compatibility_issues(manifest, hardware=hardware, catalog=catalog, abi=abi):
        raise ValueError("incompatible deployment hardware, Catalog or ABI")
    # Verification hooks belong to the configured security and admission
    # providers. No implicit successful provider is available.
    if not verify_bundle(raw, manifest):
        raise PermissionError("bundle authenticity policy rejected deployment")
    paths = {reference: staging.verify_component(reference)
             for reference in dict.fromkeys((*manifest.references(), *extra_references))}
    if not admit_resources(manifest, paths):
        raise ValueError("deployment dependencies or resources not admitted")
    return manifest
