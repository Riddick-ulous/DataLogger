"""Control plane for an independently bounded native Profile C stream."""
import hashlib
import os
import subprocess


class NativeCanSession:
    def __init__(self, path, binary, bank):
        self.path, self.bank = path, bank
        self.pending = path / "raw-can.open.mf4"
        fifo = path / "raw-can.fifo"
        os.mkfifo(fifo, 0o600)
        try:
            with os.fdopen(os.open(fifo, os.O_RDWR | os.O_NONBLOCK), "rb"):
                with fifo.open("rb", buffering=0) as capture:
                    self.writer = subprocess.Popen([binary, self.pending], stdin=capture)
                try:
                    bank.send(f"17 {os.fsencode(fifo.resolve()).hex()}")
                    if bank.reply() != "raw 1":
                        raise RuntimeError("native raw CAN route rejected")
                except BaseException:
                    self.writer.kill()
                    self.writer.wait()
                    raise
        finally:
            fifo.unlink()

    def close(self):
        try:
            self.bank.send("18")
            tag, accepted, lost, terminal_loss = self.bank.reply().split()
            if tag != "raw":
                raise RuntimeError("native raw CAN status unavailable")
            result = {"records": int(accepted), "lost": int(lost), "terminal_loss": int(terminal_loss)}
            rc = self.writer.wait(timeout=10)
            if rc:
                result["writer_exit"] = rc
            elif result["records"]:
                final = self.path / "raw-can.mf4"
                self.pending.rename(final)
                with final.open("rb") as stream:
                    result["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
            return result
        finally:
            if self.writer.poll() is None:
                self.writer.kill()
                self.writer.wait()
