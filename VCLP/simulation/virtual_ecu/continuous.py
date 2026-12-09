"""Drive the existing native virtual runtime one frame at a time."""
from collections import defaultdict
import subprocess
from time import monotonic_ns, sleep

from core.diagnostics.core_samples import core_samples
from services.mdf.committed import Observation
from services.mdf.segment_writer import Window
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.runtime_replay import RawFrame

PERIOD_NS = 10_000_000


def run(executable, writer, *, frames, frames_per_segment, seed=42, paced=False,
        observation=None, reboot_at=(), disconnect_at=(), invalidate=None,
        period_ns=PERIOD_NS, buses=2):
    if frames < 1 or not 1 <= frames_per_segment <= writer.limit:
        raise ValueError("invalid replay or segment bounds")
    if type(period_ns) is not int or period_ns < 1 or buses not in (2, 4):
        raise ValueError("invalid virtual rate or bus admission")
    ecu = VirtualECU(seed)
    ecu.boot()
    for index in reboot_at:
        if not 0 < index < frames:
            raise ValueError("reboot outside running interval")
        ecu.schedule_fault(index * period_ns, 1, "reboot")
    for index in disconnect_at:
        if not 0 < index < frames or index in reboot_at:
            raise ValueError("disconnect outside running interval or overlaps reboot")
        ecu.schedule_fault(index * period_ns, 1, "stop")
    boot = ecu.nodes[1].boot_id
    raw, rows, core = [], [], ()
    counters = defaultdict(int)
    cycle_start = monotonic_ns()
    next_core_ns = 0
    latencies = []
    latency_window = 4096
    with subprocess.Popen([str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, bufsize=1) as process:
        def send(command):
            process.stdin.write(command + "\n")
            process.stdin.flush()

        def read_until(marker):
            found = []
            while line := process.stdout.readline():
                tag, _, data = line.strip().partition(" ")
                if tag == marker:
                    return found, data
                if tag != "data":
                    raise RuntimeError(f"unexpected native response {tag}")
                identity, *fields = data.split(",")
                found.append(Observation(bytes.fromhex(identity), *map(int, fields)))
                if len(found) > 1:
                    raise RuntimeError("virtual deployment exceeded its single output contract")
            raise RuntimeError(f"native runtime ended before {marker}")

        def rotate(end_ns, terminal_loss=0):
            nonlocal raw, rows, core
            if raw or rows or core or terminal_loss:
                writer.submit(Window(tuple(rows), tuple(raw), tuple(core), end_ns, terminal_loss))
                raw, rows, core = [], [], ()

        def sample_core(now, *, can_available):
            nonlocal core, next_core_ns
            if now < next_core_ns:
                return False
            active = {
                f"System.Can.{channel}.Rx": (count, now)
                for channel, count in counters.items()
            } if can_available else {}
            active["System.Logging.Committed"] = (writer.bytes_committed, now)
            active["System.Logging.State"] = (5 if writer.failure else 2, now)
            # This admitted deployment publishes exactly one observation per
            # native capture block, including blocks lost at boot shutdown.
            active["System.Logging.Dropped"] = (
                writer.dropped_observations + writer.failed_observations + writer.terminal_loss,
                now,
            )
            core = core_samples(active, now)
            next_core_ns = (now // 1_000_000_000 + 1) * 1_000_000_000
            rotate(now)
            return True

        def close_boot(end_ns):
            send("3")
            remaining, terminal = read_until("terminal")
            rows.extend(remaining)
            rotate(end_ns, int(terminal))
            if invalidate:
                invalidate(boot, end_ns)

        try:
            send(boot)
            active_boot = True
            for index in range(frames):
                now = index * period_ns
                if paced:
                    remaining = cycle_start + now - monotonic_ns()
                    if remaining > 0:
                        sleep(remaining / 1e9)
                ecu.run_until(now)
                node = ecu.nodes[1]
                if not node.running:
                    if active_boot:
                        close_boot(now)
                        active_boot = False
                    sample_core(now, can_available=False)
                    continue
                if node.boot_id != boot:
                    if active_boot:
                        close_boot(now)
                    boot = node.boot_id
                    send(boot)
                    active_boot = True
                    counters.clear()
                bus = index % buses
                payload = bytes((2, index % 128, 1, 0, 0, 0, 0, 0))
                frame = RawFrame(boot, bus, index + 1, 0, ecu.source_time_ns(1),
                                 now, 1, payload)
                started = monotonic_ns()
                send(f"1 {bus} {frame.sequence} 0 {frame.source_ns} {now} 1 {boot} {payload.hex()}")
                _, result = read_until("rx")
                send("2")
                values, _ = read_until("drained")
                counters[bus] += 1
                raw.append(frame)
                rows.extend(values)
                if result != "0":
                    raise RuntimeError(f"unexpected decode outcome {result}")
                if len(latencies) < latency_window:
                    latencies.append(monotonic_ns() - started)
                if observation:
                    observation(boot, values)
                if not sample_core(now, can_available=True) and len(raw) >= frames_per_segment:
                    rotate(now)
            if active_boot:
                close_boot(frames * period_ns)
            process.stdin.close()
            if process.wait(timeout=5):
                raise RuntimeError("virtual runtime returned an error")
        except BaseException as error:
            writer.fail_input(error)
            if process.poll() is None:
                process.kill()
            raise
    return tuple(latencies)
