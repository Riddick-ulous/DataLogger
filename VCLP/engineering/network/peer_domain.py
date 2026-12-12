"""Optional explicit SIL peer fault profile for the experimental host service."""

from dataclasses import replace
from struct import pack
import subprocess
from uuid import UUID

from core.time.coordination import HostTimeCoordinator
from core.time.mapping import AffineMapping, ClockMapping
from core.time.status import TimeStatus
from core.wire.recovery import RecoveringReceiver
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.native_peer import NativePeerInput
from simulation.virtual_ecu.peer_measurement import PeerMeasurements
from simulation.virtual_ecu.peer_recovery import RecoveryLink, VirtualWirePeer

PEER_SOURCE = ("peer-group", 0)


class PeerDomain:
    def __init__(self, process, acquisition, catalog, seed):
        self.process = process
        self.model = VirtualECU(seed)
        self.model.boot()
        slots = {0: 10, 1029: 10}
        initial = [(slot, 1, 10, offset, int.from_bytes(pack("<d", value), "little"))
                   for slot, offset, value in ((0, 0, 3.), (1029, 1, 4.))]
        peer = VirtualWirePeer(1, 2, 1, 3, catalog, "sil", slots, initial)
        receiver = RecoveringReceiver(2, 3, 1, 3, catalog, "sil", slots)
        self.model.attach_recovery_link(RecoveryLink(self.model, peer, receiver))
        self.peer = peer
        self.bridge = NativePeerInput(receiver, peer)
        self.measured = PeerMeasurements(acquisition, PEER_SOURCE, acquisition.incarnation)
        status = TimeStatus(UUID(int=1), 0, UUID(hex=self.model.nodes[1].boot_id), 1, "LOCKED", 100, 0)
        self.clock = HostTimeCoordinator(ClockMapping(AffineMapping(status, 0, 0, 0)), drift_bound_ppb=100_000)
        self.time = None
        self.link = None
        self._send(self.model.nodes[2].boot_id)

    def _send(self, command):
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()

    def fault(self, fault):
        if fault not in {"link_down", "link_up"}:
            raise ValueError("unadmitted peer fault")
        self.model.schedule_fault(self.model.now_ns + 1, 1, fault, 2)

    def advance(self, now):
        tick = self.model.now_ns + 1_000_000
        if self.bridge.receiver.current is not None:
            self.peer.publish(self.model, self.peer.records, delay_ns=2)
        self.model.run_until(tick)
        command = self.bridge.command(self.model)
        self._send(command)
        status = self.process.stdout.readline().strip()
        if status != "peer 0":
            raise RuntimeError("native peer mirror unavailable")
        self.measured.acknowledge(self.bridge, command, status, now)
        ready = self.bridge.session is not None
        if self.link == "SYNCHRONIZED" and not ready:
            self.clock.master_lost(tick)
        if self.link == "UNAVAILABLE" and ready and self.time.quality == "PARTITIONED":
            # The recovered simulator path supplies the same boot's lock evidence.
            self.clock.rejoin(AffineMapping(replace(self.time, quality="LOCKED", last_sync_ns=tick),
                                            tick, tick, 0))
        _, self.time = self.clock.observe(tick)
        self.link = "SYNCHRONIZED" if ready else "UNAVAILABLE"
        self._send("2")
        reply = self.process.stdout.readline().strip()
        if reply.startswith("data "):
            reply = self.process.stdout.readline().strip()
        if reply != "drained":
            raise RuntimeError("native peer output drain failed")

    def close(self):
        try:
            self._send("3")
            self.process.stdout.readline()
        except OSError:
            pass
        finally:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
