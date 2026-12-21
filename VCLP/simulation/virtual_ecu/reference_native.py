"""Private host adapter for the four-app native coordinator and ICD-05 TX bytes."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import file_digest
from pathlib import Path
from secrets import token_hex
from struct import Struct, pack
import subprocess

from core.can.frame import CanFrame
from services.deployment.native import NativePublication
from services.mdf.committed import Observation


TX = Struct('<QQIIBBBBB3x64s')


@dataclass(frozen=True)
class NativeRequest:
    generation: int
    accepted_ns: int
    earliest_ns: int
    deadline_ns: int
    request_id: int
    bus: int
    priority: int
    frame: CanFrame

    @classmethod
    def parse(cls, line):
        generation, accepted, encoded = line.split()
        raw = bytes.fromhex(encoded)
        earliest, deadline, request, identifier, bus, dlc, flags, size, priority, payload = TX.unpack(raw)
        if flags & ~23 or size > 64 or any(raw[29:32]) or any(payload[size:]):
            raise ValueError('Malformed native CAN request')
        return cls(int(generation), int(accepted), earliest, deadline, request, bus, priority,
                   CanFrame(identifier, payload[:size], dlc, bool(flags & 1), bool(flags & 2),
                            bool(flags & 4), bool(flags & 16)))


class NativeVehicle:
    def __init__(self, process, boot, plans):
        self.process, self.plans = process, plans
        if boot is not None:
            self.expect(' '.join((*boot, token_hex(32))), 'ready')

    def request(self, command):
        self.process.stdin.write(command + '\n')
        self.process.stdin.flush()
        return self._line()

    def _line(self):
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError(f'Native reference vehicle closed its control stream ({self.process.poll()})')
        return line.strip()

    def expect(self, command, expected):
        actual = self.request(command)
        if actual != expected:
            raise RuntimeError(f'Native reference operation {command.split()[0]} returned {actual}')

    def revision(self):
        prefix, digest = self.request('revision').split()
        if prefix != 'revision':
            raise RuntimeError('No verified native calibration revision')
        return digest

    def deployment_status(self):
        prefix, generation, *tasks = self.request('deploy-status').split()
        if prefix != 'deployment':
            raise RuntimeError('No verified native lifecycle state')
        return int(generation), tuple(map(int, tasks))

    def applications(self):
        prefix, generation, *apps = self.request('deploy-apps').split()
        if prefix != 'apps':
            raise RuntimeError('No verified application deployment state')
        return int(generation), tuple(tuple(map(int, app.split(':'))) for app in apps)

    def deployment_incarnation(self):
        prefix, boot = self.request('deploy-boot').split()
        if prefix != 'boot' or len(bytes.fromhex(boot)) != 32:
            raise RuntimeError('Native deployment incarnation unavailable')
        return boot

    def dynamics_state(self):
        prefix, generation, value, retired = self.request('state-read').split()
        if prefix != 'state':
            raise RuntimeError('Dynamics state is unavailable')
        return int(generation), int(value), int(retired)

    def executable_digest(self):
        # Host-only readback. The live process owns the inode even if a
        # subsequent build replaces its former pathname.
        with Path(f'/proc/{self.process.pid}/exe').open('rb') as binary:
            return file_digest(binary, 'sha256').hexdigest()

    def operating_state(self):
        generation, tasks = self.deployment_status()
        state = 'RUNNING' if len(tasks) == len(self.plans) else 'DEGRADED' if generation else 'READY'
        return {'local': state, 'aggregate': state}

    def readback(self):
        generation, apps = self.applications()
        values = tuple({'task': plan['task'], 'generation': app[0], 'variant': app[1], 'running': bool(app[2])}
                       for plan, app in zip(self.plans, apps))
        return 'reference-four-app', NativePublication(generation, values)

    def prepare(self, base, candidate):
        values = (int.from_bytes(pack('<d', candidate.read(plan['gain'])), 'little') for plan in self.plans)
        self.expect(f'prepare {base} {candidate.identity} ' + ' '.join(map(str, values)), 'cal 0')

    def activate(self):
        self.expect('activate', 'cal 0')

    def abort(self):
        self.expect('abort', 'cal 0')

    def step(self, core, now, *, deadline_met=True):
        result = self.request(f'step {core} {now} {int(deadline_met)}').split()
        if result == ['offline']:
            return None, None
        if result != ['step', str(core), '0' if deadline_met else '-8']:
            raise RuntimeError(f'Native release fault: {result}')
        row, tx = None, None
        for _ in range(3):  # one output, one TX, terminator
            line = self._line()
            if line == 'done' and (row is not None) == deadline_met:
                return row, tx
            if line.startswith('data ') and row is None:
                row = Observation.from_native_line(line[5:])
            elif line.startswith('tx ') and tx is None:
                tx = NativeRequest.parse(line[3:])
            else:
                raise RuntimeError('Native step exceeded the admitted output profile')
        raise RuntimeError('Incomplete native release')


def open_native(build):
    return subprocess.Popen([build / 'vclp_reference_vehicle'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, bufsize=1)


@contextmanager
def open_native_node(build, plans, node, boot, start_ns=0):
    """Start one trusted prelinked SIL owner with only its local User Cores."""
    local = [plan for plan in plans if plan['node'] == node]
    if node not in (1, 2) or len(local) != 2 or not 0 <= start_ns < 1 << 64:
        raise ValueError('Invalid native reference node placement or start time')
    boots = ['0' * 32, '0' * 32]
    boots[node - 1] = boot
    with subprocess.Popen([build / 'vclp_reference_vehicle', str(node), str(start_ns)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1) as process:
        native = NativeVehicle(process, boots, local)
        try:
            yield native
        finally:
            if process.poll() is None:
                process.stdin.close()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
