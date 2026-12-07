"""Logical node/clock/transport model; no target scheduler or wire adapter."""

from dataclasses import dataclass
import hashlib
import heapq


@dataclass
class Node:
    node_id: int
    boot_count: int = 0
    boot_id: str = ""
    running: bool = False


class VirtualECU:
    """Three logical MPUs, four reserved user-core identities per MPU."""

    NODE_COUNT = 3
    USER_CORES = (0, 1, 2, 3)

    def __init__(self, seed: int):
        if type(seed) is not int or seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        self.seed = seed
        self.now_ns = 0
        self.nodes = {index: Node(index) for index in range(self.NODE_COUNT)}
        self._events = []
        self._serial = 0
        self._links = {(a, b): True for a in self.nodes for b in self.nodes if a != b}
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
            node.boot_id = self._boot_id(node)
            node.running = True
            self._record("boot", node=node.node_id, boot_id=node.boot_id,
                         user_cores=self.USER_CORES)

    def schedule_task(self, time_ns: int, node: int, core: int, task: int) -> None:
        if core not in self.USER_CORES or type(task) is not int or task < 0:
            raise ValueError("invalid user core or task")
        self._schedule(time_ns, node, core, task, "task", None)

    def schedule_fault(self, time_ns: int, node: int, fault: str, peer: int | None = None) -> None:
        if fault not in ("reboot", "stop", "link_down", "link_up"):
            raise ValueError("unknown fault")
        if fault in ("link_down", "link_up") and (peer not in self.nodes or peer == node):
            raise ValueError("invalid peer")
        self._schedule(time_ns, node, -1, -1, fault, peer)

    def send(self, source: int, destination: int, payload: bytes, delay_ns: int) -> None:
        if source not in self.nodes or destination not in self.nodes or source == destination:
            raise ValueError("invalid transport endpoints")
        if delay_ns < 0 or not isinstance(payload, bytes):
            raise ValueError("invalid transport payload or delay")
        sender = self.nodes[source]
        if not sender.running:
            raise RuntimeError("source node stopped")
        self._schedule(self.now_ns + delay_ns, destination, -1, 0, "packet",
                       (source, sender.boot_id, payload))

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
            node.boot_count += 1
            node.boot_id = self._boot_id(node)
            node.running = True
            self._record("reboot", node=node_id, boot_id=node.boot_id)
        elif kind == "stop":
            node.running = False
            self._record("stop", node=node_id, boot_id=node.boot_id)
        elif kind in ("link_down", "link_up"):
            self._links[(node_id, data)] = kind == "link_up"
            self._record(kind, node=node_id, peer=data)
        elif kind == "task":
            self._record("task" if node.running else "task_skipped",
                         node=node_id, core=core, task=task)
        else:
            source, source_boot, payload = data
            if not node.running or not self._links[(source, node_id)]:
                outcome = "gap"
            elif self.nodes[source].boot_id != source_boot:
                outcome = "stale_boot"
            else:
                outcome = "delivered"
            self._record("packet", source=source, destination=node_id,
                         source_boot=source_boot, payload_hex=payload.hex(), outcome=outcome)
        return True

    def run_until(self, time_ns: int) -> None:
        if time_ns < self.now_ns:
            raise ValueError("cannot reverse virtual time")
        while self._events and self._events[0][0] <= time_ns:
            self.step()
        self.now_ns = time_ns
