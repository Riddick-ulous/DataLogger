"""BUILD-011C-01 Host adapter candidate; RAM firmware only, not ICD-09 commit.

Single authorized control owner. Existing R02B client and pinned TFTP helper
own the wire protocol. Receipt is subordinate evidence for the coordinator,
not a replacement for its transaction journal or authorization/admission.
"""
import hashlib
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
from uuid import UUID


def require(condition, message):
    if not condition:
        raise ValueError(message)


def transaction_hex(value):
    require(isinstance(value, UUID) and value.int != 0, 'Nonzero coordinator UUID required')
    return value.hex


def sync_directory(path):
    # Windows development profile has file flush and atomic replace, not the
    # qualified POSIX directory durability guarantee.
    if os.name != 'nt':
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


class Receipt:
    def __init__(self, path):
        self.path = Path(path)

    def read(self):
        return json.loads(self.path.read_text(encoding='utf-8'))

    def create(self, data):
        # Never resume a mutation from a prior receipt, even if PREPARED.
        with self.path.open('x', encoding='utf-8') as stream:
            json.dump(data, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        sync_directory(self.path.parent)

    def save(self, data):
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent,
                                         prefix=self.path.name + '.', delete=False) as stream:
            pending = Path(stream.name)
            try:
                json.dump(data, stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                pending.unlink(missing_ok=True)
                raise
        try:
            pending.replace(self.path)
            sync_directory(self.path.parent)
        finally:
            pending.unlink(missing_ok=True)


class TftpServer:
    """Use the original role-bound, pinned TFTP implementation, unchanged."""
    def __init__(self, tools, registry, target, wire, wait):
        self.tools, self.registry, self.target = Path(tools), Path(registry), target
        self.wire, self.wait = wire, wait
        self.lines = queue.Queue(maxsize=256)
        self.stop = threading.Event()
        self.process = None
        self.thread = None
        self.tmp = None

    def __enter__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='vclp-011c-')
        try:
            bundle = Path(self.tmp.name) / 'image.vnb'
            bundle.write_bytes(self.wire)
            self.process = subprocess.Popen([
                sys.executable, '-u', str(self.tools / 'vclp_011a_r02a_stage_fix.py'),
                'serve', '--registry', str(self.registry), '--target', self.target,
                '--bundle', str(bundle), '--mode', 'valid', '--wait', str(self.wait),
            ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
            def read():
                for line in self.process.stdout:
                    while not self.stop.is_set():
                        try:
                            self.lines.put(line.rstrip(), timeout=.1)
                            break
                        except queue.Full:
                            pass
                    if self.stop.is_set():
                        return
            self.thread = threading.Thread(target=read, daemon=True)
            self.thread.start()
            self._until('LISTEN ', 10)
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def _until(self, prefix, duration):
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            try:
                line = self.lines.get(timeout=min(.1, max(.001, deadline-time.monotonic())))
            except queue.Empty:
                if self.process.poll() is not None and not self.thread.is_alive():
                    break
                continue
            if line.startswith(prefix):
                return
        raise TimeoutError('TFTP evidence not observed: ' + prefix)

    def transferred(self):
        self._until('SERVER TRANSFER COMPLETE bytes=' + str(len(self.wire)) + ' ', self.wait)
        require(self.process.wait(timeout=3) == 0, 'TFTP helper returned error')

    def __exit__(self, *_):
        self.stop.set()
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
            if self.thread is not None:
                self.thread.join(timeout=1)
            self.process.stdout.close()
        if self.tmp is not None:
            self.tmp.cleanup()


class RamTransport:
    def __init__(self, client, base, *, server_factory, sleep=time.sleep, clock=time.monotonic):
        self.client, self.base, self.server_factory = client, base, server_factory
        self.sleep, self.clock = sleep, clock

    def _boot(self, boot):
        return {'transaction': boot[0].hex(), 'boot_epoch': boot[1]}

    def _advancing(self, before, after):
        return (self.client.healthy(before) and self.client.healthy(after)
                and all(after['hb' + str(i)] != before['hb' + str(i)] for i in range(3)))

    def _binding(self, data, transaction):
        require(data['schema'] == 1 and data['scope'] == 'AMP_FIRMWARE_RAM_ONLY'
                and data['transaction'] == transaction_hex(transaction)
                and data['target'] == self.client.target
                and data['cid_sha256'] == self.client.cid.hex(), 'Receipt identity mismatch')

    def activate(self, *, transaction, fit, component_sha256, expected_fit, receipt,
                 wait=120, runtime_wait=120, expected_boot=None):
        """Caller has already admitted the component and persisted its own UUID."""
        tx = transaction_hex(transaction)
        require(5 <= wait <= 600 and 5 <= runtime_wait <= 600, 'Timeout outside admitted range')
        before, boot = self.client.status()
        require(self.client.healthy(before) and before['fit_sha256'] == expected_fit,
                'Target baseline differs or is unhealthy')
        require(expected_boot is None or self._boot(boot) == expected_boot,
                'Target boot differs from coordinator prepare')
        require(boot[0] != transaction.bytes, 'Transaction already active')
        digest = hashlib.sha256(fit).hexdigest()
        wire = self.base.envelope(fit, self.client.role, self.client.cid, transaction.bytes)
        require(self.base.unpack(wire, self.client.role, self.client.cid) ==
                (transaction.bytes, bytes.fromhex(digest)), 'Envelope identity mismatch')
        data = dict(schema=1, scope='AMP_FIRMWARE_RAM_ONLY', state='PREPARED',
                    target=self.client.target, cid_sha256=self.client.cid.hex(), transaction=tx,
                    component_sha256=component_sha256, fit_sha256=digest, previous_boot=self._boot(boot),
                    previous_fit_sha256=expected_fit, transfer_observed=False,
                    commit_acknowledged=False)
        receipt.create(data)
        with self.server_factory(wire, wait) as server:
            self.sleep(.25)
            current, current_boot = self.client.status(boot)
            require(current_boot == boot and current['fit_sha256'] == expected_fit
                    and self._advancing(before, current), 'Boot or heartbeat changed before commit')
            rc, echoed_boot, _, token, body = self.client.request(3, boot)
            require(rc == 0 and echoed_boot == boot and len(token) == 16
                    and token != bytes(16) and not body, 'Reboot prepare rejected')
            # Persist the uncertain state BEFORE sending the only reboot commit.
            # An exception, lost reply or process crash cannot authorize a retry.
            data['state'] = 'IN_DOUBT'
            receipt.save(data)
            try:
                rc, echoed_boot, _, echo, body = self.client.request(4, boot, token=token, attempts=1)
                data['commit_acknowledged'] = rc == 0 and echoed_boot == boot and echo == token and not body
            except (TimeoutError, OSError):
                pass
            receipt.save(data)
            try:
                server.transferred()
                data['transfer_observed'] = True
                receipt.save(data)
            except (TimeoutError, OSError, ValueError, subprocess.TimeoutExpired):
                # Target evidence, not the helper's log, resolves activation.
                pass
        return self.reconcile(transaction=transaction, receipt=receipt, runtime_wait=runtime_wait)

    def reconcile(self, *, transaction, receipt, runtime_wait=120):
        """Read-only on target. No TFTP server, prepare, reboot or retransmit."""
        require(5 <= runtime_wait <= 600, 'Timeout outside admitted range')
        data = receipt.read()
        self._binding(data, transaction)
        require(data['state'] in {'IN_DOUBT', 'VERIFIED_RAM_RUNNING'}, 'No uncertain commit to reconcile')
        # A previous success is historical evidence; don't return it as current
        # runtime health without fresh status checks.
        deadline = self.clock() + runtime_wait
        while self.clock() < deadline:
            try:
                first, boot = self.client.status()
                if self._matches(data, first, boot):
                    self.sleep(.3)
                    second, current = self.client.status(boot)
                    if current == boot and self._matches(data, second, current) and self._advancing(first, second):
                        data.update(state='VERIFIED_RAM_RUNNING', verified_boot=self._boot(current),
                                    verified_status=second)
                        receipt.save(data)
                        return data
            except (TimeoutError, OSError):
                pass
            self.sleep(.3)
        data['state'] = 'IN_DOUBT'
        receipt.save(data)
        return data

    def _matches(self, data, status, boot):
        return (boot[0].hex() == data['transaction'] and boot[1] != 0
                and self._boot(boot) != data['previous_boot']
                and ('verified_boot' not in data or self._boot(boot) == data['verified_boot'])
                and status['source'] == 1 and status['fit_sha256'] == data['fit_sha256']
                and self.client.healthy(status))
