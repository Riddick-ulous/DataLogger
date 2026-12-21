"""Logical node/clock/transport model; no target scheduler or wire adapter."""

from dataclasses import dataclass
import hashlib
import heapq

from core.wire.codec import Receiver
from simulation.virtual_ecu.peer_recovery import recovery_route
from simulation.transports.network import NetworkLink, NetworkProfile


@dataclass
class Node:
    node_id: int
    boot_count: int = 0
    boot_id: str = ""
    running: bool = False
    clock_offset_ns: int = 0
    clock_epoch: int = 0


class VirtualECU:
    """Three logical MPUs, four reserved user cores across the two RT MPUs."""

    NODE_COUNT = 3
    USER_CORES = {0: (), 1: (0, 1), 2: (2, 3)}

    def __init__(self, seed: int):
        if type(seed) is not int or seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        self.seed = seed
        self.now_ns = 0
        self.nodes = {index: Node(index) for index in range(self.NODE_COUNT)}
        self._events = []
        self._serial = 0
        self._links = {(a, b): True for a in self.nodes for b in self.nodes if a != b}
        self._wire_ports = {}
        self._network = {}
        self._recovery_links = {}
        self.trace = []

    def _boot_id(self, node: Node) -> str:
        source = f"{self.seed}:{node.node_id}:{node.boot_count}".encode("ascii")
        return hashlib.sha256(source).hexdigest()[:32]

    def _record(self, kind: str, **fields) -> None:
        self.trace.append({"time_ns": self.now_ns, "kind": kind, **fields})

    def _schedule(self, time_ns: int, node: int, core: int, task: int, kind: str, data) -> None:
        if time_ns < self.now_ns:
            raise ValueError("cannot schedule in the past")
        if node not in self.nodes:
            raise ValueError("unknown node")
        self._serial += 1
        heapq.heappush(self._events, (time_ns, node, core, task, self._serial, kind, data))

    def boot(self) -> None:
        for node in self.nodes.values():
            if node.running:
                raise RuntimeError("already booted")
            node.boot_count += 1
            node.clock_epoch += 1
            node.boot_id = self._boot_id(node)
            node.running = True
            node.clock_offset_ns = 0
            self._record("boot", node=node.node_id, boot_id=node.boot_id,
                         user_cores=self.USER_CORES[node.node_id])

    def schedule_task(self, time_ns: int, node: int, core: int, task: int) -> None:
        if node not in self.nodes or core not in self.USER_CORES[node] or type(task) is not int or task < 0:
            raise ValueError("invalid user core or task")
        self._schedule(time_ns, node, core, task, "task", None)

    def schedule_fault(self, time_ns: int, node: int, fault: str,
                       peer: int | None = None, offset_ns: int | None = None) -> None:
        if fault not in ("reboot", "stop", "link_down", "link_up", "clock_step"):
            raise ValueError("unknown fault")
        if fault in ("link_down", "link_up") and (peer not in self.nodes or peer == node):
            raise ValueError("invalid peer")
        if fault == "clock_step":
            if peer is not None or type(offset_ns) is not int or time_ns + offset_ns < 0:
                raise ValueError("invalid source clock offset")
        elif offset_ns is not None:
            raise ValueError("clock offset only valid for clock_step")
        self._schedule(time_ns, node, -1, -1, fault,
                       offset_ns if fault == "clock_step" else peer)

    def source_time_ns(self, node: int) -> int:
        if node not in self.nodes:
            raise ValueError("unknown node")
        return self.now_ns + self.nodes[node].clock_offset_ns

    def configure_network(self, source, destination, profile):
        key = source, destination
        if key not in self._links or key in self._network or not isinstance(profile, NetworkProfile):
            raise ValueError("Invalid or already configured virtual network link")
        self._network[key] = NetworkLink(profile)

    def send(self, source: int, destination: int, payload: bytes, delay_ns: int) -> None:
        if source not in self.nodes or destination not in self.nodes or source == destination:
            raise ValueError("invalid transport endpoints")
        if delay_ns < 0 or not isinstance(payload, bytes):
            raise ValueError("invalid transport payload or delay")
        sender = self.nodes[source]
        if not sender.running:
            raise RuntimeError("source node stopped")
        key = source, destination
        incarnation = None
        if key in self._network:
            state = self._network[key]
            profile = state.profile
            state.sequence += 1
            if state.pending == profile.depth:
                self._record("network_drop", source=source, destination=destination, reason="overflow")
                return
            lost, jitter = profile.transmission(self.seed, source, destination, state.sequence)
            if lost or not self._links[key]:
                self._record("network_drop", source=source, destination=destination,
                             reason="injected_loss" if lost else "partition")
                return
            state.pending += 1
            incarnation = state.incarnation
            delay_ns += jitter
        self._schedule(self.now_ns + delay_ns, destination, -1, 0, "packet",
                       (source, sender.boot_id, payload, incarnation))

        if incarnation is not None and profile.duplicate(self.seed, source, destination, state.sequence):
            if state.pending >= profile.depth:
                self._record("network_drop", source=source, destination=destination, reason="duplicate_overflow")
                return
            state.pending += 1
            self._schedule(self.now_ns + delay_ns, destination, -1, 0, "packet",
                           (source, sender.boot_id, payload, incarnation))

    def schedule_send(self, time_ns: int, source: int, destination: int,
                      payload: bytes, delay_ns: int) -> None:
        if destination not in self.nodes or destination == source or not isinstance(payload, bytes) or delay_ns < 0:
            raise ValueError("invalid scheduled transport")
        self._schedule(time_ns, source, -1, 1, "send", (destination, payload, delay_ns))

    def install_wire_session(self, source: int, destination: int, session,
                             snapshot_sequence: int, slot_types: dict[int, int]) -> None:
        """Install the existing ICD-04 receiver after an external HELLO/snapshot."""
        if source not in self.nodes or destination not in self.nodes or source == destination:
            raise ValueError("invalid transport endpoints")
        if session.source != source + 1 or session.destination != destination + 1:
            raise ValueError("wire session node identity mismatch")
        receiver = Receiver()
        receiver.install_snapshot(session, snapshot_sequence)
        self._wire_ports[(source, destination)] = (receiver, dict(slot_types))

    def attach_recovery_link(self, link):
        a, b = link.peer.source, link.peer.destination
        if a == b or a not in self.nodes or b not in self.nodes:
            raise ValueError("invalid recovery endpoints")
        key = a, b, link.peer.stream
        if key in self._recovery_links or len(self._recovery_links) >= 64:
            raise ValueError("recovery stream already assigned or limit reached")
        self._recovery_links[key] = link
        link.request()

    def _refresh_recovery_links(self, node_id, *, restart=False):
        for (src, dst, _), link in self._recovery_links.items():
            if node_id in (src, dst):
                link.invalidate()
                if restart:
                    link.request()

    def _invalidate_wire_ports(self, node_id: int) -> None:
        for endpoints, (_, slot_types) in tuple(self._wire_ports.items()):
            if node_id in endpoints:
                self._wire_ports[endpoints] = (None, slot_types)

    def synthetic_value(self, node: int, producer: int, event_index: int) -> int:
        if node not in self.nodes or min(producer, event_index) < 0:
            raise ValueError("invalid producer event")
        key = f"{self.seed}:{node}:{producer}:{event_index}".encode("ascii")
        return int.from_bytes(hashlib.sha256(key).digest()[:8], "little")

    def step(self) -> bool:
        if not self._events:
            return False
        time_ns, node_id, core, task, _, kind, data = heapq.heappop(self._events)
        self.now_ns = time_ns
        node = self.nodes[node_id]
        if kind == "reboot":
            self._invalidate_wire_ports(node_id)
            node.boot_count += 1
            node.clock_epoch += 1
            node.boot_id = self._boot_id(node)
            node.running = True
            node.clock_offset_ns = 0
            self._record("reboot", node=node_id, boot_id=node.boot_id)
            self._refresh_recovery_links(node_id, restart=True)
        elif kind == "clock_step":
            previous_ns = self.source_time_ns(node_id)
            node.clock_offset_ns = data
            node.clock_epoch += 1
            self._invalidate_wire_ports(node_id)
            self._refresh_recovery_links(node_id, restart=True)
            self._record("clock_step", node=node_id, previous_source_ns=previous_ns,
                         source_ns=self.source_time_ns(node_id), offset_ns=data, epoch=node.clock_epoch)
        elif kind == "stop":
            self._invalidate_wire_ports(node_id)
            node.running = False
            self._record("stop", node=node_id, boot_id=node.boot_id)
            self._refresh_recovery_links(node_id)
        elif kind in ("link_down", "link_up"):
            endpoints = node_id, data
            is_up = kind == "link_up"
            if self._links[endpoints] != is_up and (state := self._network.get(endpoints)) is not None:
                state.incarnation += 1
            self._links[endpoints] = is_up
            self._record(kind, node=node_id, peer=data)
            for (source, destination, _), recovery in self._recovery_links.items():
                if endpoints in ((source, destination), (destination, source)):
                    recovery.invalidate()
                    if kind == "link_up":
                        recovery.request()
        elif kind == "task":
            self._record("task" if node.running else "task_skipped",
                         node=node_id, core=core, task=task)
        elif kind == "send":
            destination, payload, delay_ns = data
            if node.running:
                self.send(node_id, destination, payload, delay_ns)
                self._record("send", source=node_id, destination=destination,
                             payload_hex=payload.hex(), delay_ns=delay_ns)
            else:
                self._record("send_rejected", source=node_id, destination=destination,
                             reason="source node stopped")
        else:
            source, source_boot, payload, incarnation = data
            state = self._network.get((source, node_id)) if incarnation is not None else None
            if state is not None:
                state.pending -= 1
            if not node.running or not self._links[(source, node_id)]:
                outcome = "gap"
            elif state is not None and incarnation != state.incarnation:
                outcome = "stale_link"
            elif self.nodes[source].boot_id != source_boot:
                outcome = "stale_boot"
            else:
                outcome = "delivered"
            wire_gap = None
            wire_records = None
            if outcome == "delivered" and (source, node_id) in self._wire_ports:
                receiver, slot_types = self._wire_ports[(source, node_id)]
                if receiver is None:
                    outcome = "wire_blocked"
                    self._record("wire_error", source=source, destination=node_id,
                                 reason="session invalidated by node lifecycle")
                else:
                    try:
                        _, wire_records, wire_gap = receiver.accept(payload, slot_types)
                        outcome = "wire_delivered"
                    except ValueError as error:
                        outcome = "wire_reject"
                        self._record("wire_error", source=source, destination=node_id,
                                     reason=str(error))
            recovery_pair = any((source, node_id) in ((a, b), (b, a)) for a, b, _ in self._recovery_links)
            if recovery_pair and outcome == "delivered":
                try:
                    route, routed = recovery_route(source, node_id, payload)
                    recovery = self._recovery_links.get(route)
                    if recovery is None:
                        raise ValueError("No admitted recovery stream")
                    outcome = recovery.deliver(source, routed, source_boot)
                except (ValueError, TypeError) as error:
                    outcome = "peer_rejected"
                    self._record("peer_error", source=source, destination=node_id,
                                 reason=str(error))
            self._record("packet", source=source, destination=node_id,
                         source_boot=source_boot, payload_hex=payload.hex(), outcome=outcome,
                         wire_gap=wire_gap, wire_records=wire_records)
        return True

    def run_until(self, time_ns: int) -> None:
        if time_ns < self.now_ns:
            raise ValueError("cannot reverse virtual time")
        while self._events and self._events[0][0] <= time_ns:
            self.step()
        self.now_ns = time_ns
