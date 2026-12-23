"""Bounded decoder and nonblocking receiver for the Linux authored Host bridge.

VCPB v1 is Host-private. Blocks are exactly 2160 bytes, little-endian: a
112-byte header and up to 64 fixed 32-byte observations. See the matching
layout comment in ``services/capture/host_publication.hpp``. A commit remains
one block; the bridge does not coalesce independent native commits.
"""
from dataclasses import dataclass
import os
from pathlib import Path
import stat
import struct

from services.mdf.committed import Observation


HEADER_BYTES = 112
OBSERVATION_BYTES = 32
MAX_OBSERVATIONS = 64
MAX_SOURCE_SLOTS = 1 << 16
BLOCK_BYTES = HEADER_BYTES + OBSERVATION_BYTES * MAX_OBSERVATIONS
_HEADER = struct.Struct('<4sHHIHH16sBBHI IQQQ B3x32sII')
_OBSERVATION = struct.Struct('<HBBQQIII')


@dataclass(frozen=True)
class OwnerBinding:
    scalar_type: int
    node: int
    core: int
    task: int
    time_domain: int
    generation: int


@dataclass(frozen=True)
class DecodedCommit:
    observations: tuple[Observation, ...]
    producer_lost_before: int | None
    transport_lost_before: int


def decode_block(block, *, boot, bindings):
    """Decode and validate one complete VCPB v1 block against admitted slots."""
    if not isinstance(block, (bytes, bytearray, memoryview)) or len(block) != BLOCK_BYTES:
        raise ValueError('native publication block length is invalid')
    fields = _HEADER.unpack_from(block)
    (magic, version, header_size, block_size, count, flags, source_boot,
     node, core, domain, task, generation, release, commit, dispatch,
     revision_present, revision, producer_lost, transport_lost) = fields
    if (magic != b'VCPB' or version != 1 or header_size != HEADER_BYTES or
            block_size != BLOCK_BYTES or not 1 <= count <= MAX_OBSERVATIONS or
            flags & ~3 or revision_present not in (0, 1) or
            bool(flags & 1) != bool(revision_present) or source_boot != boot):
        raise ValueError('native publication header is invalid or stale')
    if not isinstance(boot, bytes) or len(boot) != 16:
        raise ValueError('native publication boot binding is invalid')
    digest = revision if revision_present else b''
    producer_loss = producer_lost if flags & 2 else None
    if producer_loss is None and producer_lost != 0:
        raise ValueError('unavailable native producer-loss field is nonzero')
    observations = []
    seen = set()
    offset = HEADER_BYTES
    for _ in range(count):
        slot, scalar_type, quality, bits, source_ns, source_seq, epoch, value_generation = \
            _OBSERVATION.unpack_from(block, offset)
        offset += OBSERVATION_BYTES
        binding = bindings.get(slot)
        if (binding is None or slot in seen or scalar_type != binding.scalar_type or
                (node, core, task, domain, generation) !=
                (binding.node, binding.core, binding.task, binding.time_domain, binding.generation) or
                scalar_type < 1 or scalar_type > 12 or quality >= 128 or
                value_generation != generation):
            raise ValueError('native publication observation is unadmitted or stale')
        seen.add(slot)
        observations.append(Observation(
            source_boot, node, core, task, domain, release, commit, dispatch,
            generation, producer_loss or 0, slot, bits, source_ns, source_seq,
            epoch, quality, scalar_type, digest))
    if any(block[offset:]):
        raise ValueError('native publication block padding is not zero')
    return DecodedCommit(tuple(observations), producer_loss, transport_lost)


class NativePublicationReceiver:
    """FIFO reader with fixed memory and bounded work per caller service cycle."""

    def __init__(self, path, *, boot, bindings, source_bindings=None, max_blocks_per_cycle=8):
        if (not isinstance(boot, bytes) or len(boot) != 16 or
                type(max_blocks_per_cycle) is not int or not 1 <= max_blocks_per_cycle <= 64):
            raise ValueError('invalid native publication receiver admission')
        self.path = Path(path)
        self.boot = boot
        self.bindings = dict(bindings)
        if not 1 <= len(self.bindings) <= 256:
            raise ValueError('native publication selection exceeds admitted bounds')
        self.source_bindings = dict(self.bindings if source_bindings is None else source_bindings)
        if (len(self.source_bindings) > MAX_SOURCE_SLOTS or
                not self.bindings.keys() <= self.source_bindings.keys() or
                any(self.bindings[slot] != self.source_bindings[slot] for slot in self.bindings)):
            raise ValueError('native publication selection has no authoritative source binding')
        self.max_blocks_per_cycle = max_blocks_per_cycle
        self.fd = -1
        self.pending = bytearray()
        self.transport_lost = 0
        self.malformed = 0
        self._last_transport_lost = 0

    @classmethod
    def create(cls, path, **kwargs):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        os.mkfifo(path, 0o600)
        return cls(path, **kwargs)

    def open(self):
        info = self.path.lstat()
        if not stat.S_ISFIFO(info.st_mode) or info.st_mode & 0o077:
            raise ValueError('native publication endpoint is not a private FIFO')
        self.fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
        return self

    def drain(self):
        """Read and decode at most the admitted block budget; never wait."""
        if self.fd < 0:
            raise RuntimeError('native publication receiver is closed')
        commits = []
        limit = self.max_blocks_per_cycle
        processed = 0
        while processed < limit:
            needed = BLOCK_BYTES - len(self.pending)
            try:
                chunk = os.read(self.fd, min(needed, BLOCK_BYTES * (limit - processed)))
            except BlockingIOError:
                break
            if not chunk:
                break
            self.pending.extend(chunk)
            if len(self.pending) < BLOCK_BYTES:
                continue
            block = bytes(self.pending[:BLOCK_BYTES])
            del self.pending[:BLOCK_BYTES]
            processed += 1
            try:
                decoded = decode_block(block, boot=self.boot, bindings=self.source_bindings)
            except (ValueError, struct.error):
                self.malformed += 1
                continue
            if decoded.transport_lost_before < self._last_transport_lost:
                self.malformed += 1
                continue
            self.transport_lost += decoded.transport_lost_before - self._last_transport_lost
            self._last_transport_lost = decoded.transport_lost_before
            selected = tuple(row for row in decoded.observations if row.slot in self.bindings)
            if selected:
                commits.append(DecodedCommit(selected, decoded.producer_lost_before,
                                             decoded.transport_lost_before))
        return tuple(commits)

    def replace_bindings(self, bindings):
        """Atomically change delivery selection while retaining source validation."""
        selected = dict(bindings)
        if (not 1 <= len(selected) <= 256 or
                not selected.keys() <= self.source_bindings.keys() or
                any(selected[slot] != self.source_bindings[slot] for slot in selected)):
            raise ValueError('native publication selection has no authoritative source binding')
        self.bindings = selected

    def close(self):
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1
        self.pending.clear()

    def unlink(self):
        self.close()
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
