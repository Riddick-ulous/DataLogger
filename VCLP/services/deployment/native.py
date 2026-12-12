"""Admission bridge for a single prelinked application on the host."""

from dataclasses import dataclass


@dataclass(frozen=True)
class NativePublication:
    generation: int
    values: tuple


class PrelinkedDeployment:
    """Map verified artifact identities to already linked candidates.

    The native owner is responsible for scheduler quiescence, increasing
    generations, binding tags and bounded candidate resources.
    """

    def __init__(self, owner, *, target, fixed_components, candidates):
        self.owner = owner
        self.target = target
        self.fixed_components = fixed_components
        self.candidates = dict(candidates)
        self.verified_generation = None

    def check_candidate(self, manifest):
        if len(manifest.components) != 1:
            raise ValueError("native host adapter admits one component group")
        target, firmware, apps = manifest.components[0]
        if (target != self.target or len(apps) != 1 or
                (firmware, manifest.dataset, manifest.logging, manifest.resources) != self.fixed_components or
                apps[0] not in self.candidates):
            raise ValueError("bundle does not match the prelinked host admission")
        return self.candidates[apps[0]]

    def prepare(self, manifest):
        candidate = self.check_candidate(manifest)
        self.owner.prepare(candidate)
        return candidate

    def activate_at_boundary(self, candidate):
        self.verified_generation = None
        self.owner.activate_at_boundary(candidate)

    def prepare_failed_start_recovery(self, manifest):
        candidate = self.check_candidate(manifest)
        self.owner.prepare_failed_start_recovery(candidate)
        return candidate

    def recover_failed_start_at_boundary(self, candidate):
        self.verified_generation = None
        self.owner.recover_failed_start_at_boundary(candidate)

    def verify(self, manifest):
        self.verified_generation = None
        candidate = self.candidates[manifest.components[0][2][0]]
        identity, publication = self.owner.readback()
        if identity != candidate or publication.generation <= 0:
            return False
        self.verified_generation = publication.generation
        return True
