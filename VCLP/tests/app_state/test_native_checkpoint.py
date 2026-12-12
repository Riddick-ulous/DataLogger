from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from core.app_state.checkpoint import StateCheckpoint
from simulation.virtual_ecu.native_bank import NativeBank
from simulation.virtual_ecu.native_state import NativeStateRegion

BUILD = Path("build/host")


@unittest.skipUnless((BUILD / "vclp_virtual_runtime").is_file(), "native Virtual ECU build required")
class NativeCheckpoint(unittest.TestCase):
    @contextmanager
    def owner(self, store):
        boot = uuid4().hex
        with subprocess.Popen([BUILD / "vclp_virtual_runtime", "--state-fixture"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
            bank = NativeBank(process, BUILD)
            bank.send(boot)

            def frame(sequence):
                bank.send(f"1 0 {sequence} 0 {sequence} {sequence} 1 {boot} 0204000000000000")
                self.assertEqual(bank.reply(), "rx 0")
                bank.send("2")
                kind, _, body = bank.reply().partition(" ")
                self.assertEqual(kind, "data")
                self.assertEqual(bank.reply(), "drained")
                return int(body.split(";")[0].split(",")[11])

            try:
                yield NativeStateRegion(bank, store), frame
            finally:
                bank.send("3")
                self.assertEqual(bank.reply(), "terminal 0")
                process.stdin.close()
                self.assertEqual(process.wait(timeout=5), 0)

    def test_native_state_after_restart_and_interrupted_staging(self):
        schema = sha256(b"host persistent state counter v1: little-endian uint64").hexdigest()
        with TemporaryDirectory() as folder:
            root = Path(folder)
            store = StateCheckpoint(root, schema_digest=schema, region_bytes=8)
            with self.owner(store) as (state, frame):
                self.assertEqual(frame(1), 0x3ff0000000000000)
                state.commit(state.stage())
                self.assertEqual(frame(2), 0x4000000000000000)
                state.commit(state.stage())
                frame(3)
                state.stage()
            reopened = StateCheckpoint(root, schema_digest=schema, region_bytes=8)
            with self.owner(reopened) as (state, frame):
                state.restore()
                self.assertEqual(frame(1), 0x4008000000000000)
                state.restore(previous_good=True)
                self.assertEqual(frame(2), 0x4000000000000000)
            incompatible = StateCheckpoint(root, schema_digest="0" * 64, region_bytes=8)
            with self.owner(incompatible) as (state, frame):
                with self.assertRaisesRegex(ValueError, "schema"):
                    state.restore()
                self.assertEqual(frame(1), 0x3ff0000000000000)
