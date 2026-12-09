"""Replay a bounded virtual scenario through the native host runtime."""
from dataclasses import dataclass
import subprocess

from simulation.virtual_ecu.model import VirtualECU


@dataclass(frozen=True)
class RawFrame:
    boot: str
    bus: int
    sequence: int
    epoch: int
    source_ns: int
    rx_ns: int
    quality: int
    payload: bytes
    fd: bool = True
    brs: bool = True


@dataclass(frozen=True)
class Replay:
    boot: str
    raw: tuple[RawFrame, ...]
    rows: tuple[str, ...]
    outcomes: tuple[int, ...]
    terminal_loss: int


def run_capture(executable, seed=42):
    ecu = VirtualECU(seed)
    ecu.boot()
    ecu.schedule_fault(600_000, 1, "clock_step", offset_ns=-100_000)
    ecu.schedule_fault(1_000_000, 1, "reboot")
    replays = []
    commands, raw = [], []
    boot = ecu.nodes[1].boot_id
    epoch = 0
    previous_boot = None

    def flush():
        output = subprocess.run([str(executable)], input="\n".join([boot, *commands, ""]),
                                text=True, capture_output=True, check=True, timeout=15).stdout
        rows, outcomes, terminal = [], [], None
        for line in output.splitlines():
            if line == "drained":
                continue
            kind, value = line.split(" ", 1)
            if kind == "data":
                rows.append(value)
            elif kind == "rx":
                outcomes.append(int(value))
            elif kind == "terminal" and terminal is None:
                terminal = int(value)
            else:
                raise ValueError(f"unexpected native runtime output: {kind}")
        if terminal is None or len(outcomes) != len(raw):
            raise ValueError("incomplete native runtime replay")
        replays.append(Replay(boot, tuple(raw), tuple(rows), tuple(outcomes), terminal))

    # Modulo wrap, duplicate, clock discontinuity and a missing sequence.
    for time, bus, seq, action, payload in (
        (100_000, 0, 0xFFFFFFFF, 1, "0234f2a000000000"),
        (200_000, 0, 0xFFFFFFFF, 1, "0234f2a000000000"),
        (300_000, 1, 0, 0, "0234f2a000000000"),
        (700_000, 1, 2, 1, "0234f2a000000000"),
        (1_050_000, 0, 3, 1, "0234f2a000000000"),
        (1_100_000, 0, 1, 1, "0204000000000000"),
        (1_200_000, 1, 2, 1, "0200010000000000"),
    ):
        previous_trace = len(ecu.trace)
        ecu.run_until(time)
        for event in ecu.trace[previous_trace:]:
            if event["kind"] == "clock_step":
                epoch += 1
        if boot != ecu.nodes[1].boot_id:
            flush()
            previous_boot, boot = boot, ecu.nodes[1].boot_id
            commands, raw, epoch = [], [], 0
        # The injected discontinuity is explicitly visible as time
        # uncertainty, and the known missing frame marks a gap.
        quality = 1 | (12 if time == 700_000 else 0)
        delayed = time == 1_050_000
        frame = RawFrame(previous_boot if delayed else boot, bus, seq,
                         1 if delayed else epoch, 900_000 if delayed else ecu.source_time_ns(1),
                         ecu.now_ns, quality, bytes.fromhex(payload))
        raw.append(frame)
        commands.append(f"{action} {bus} {seq} {epoch} {frame.source_ns} "
                        f"{frame.rx_ns} {quality} {frame.boot} {payload}")
        if time in (100_000, 700_000):
            commands.append("2")
    flush()
    return tuple(replays)
