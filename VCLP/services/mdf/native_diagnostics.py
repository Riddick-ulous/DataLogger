"""Admission and drain of separate native lookup diagnostic FIFOs."""
import hashlib
import os
import subprocess

from services.mdf.native_segments import persist


class NativeDiagnostic:
    def __init__(self, path, binary, bank, kind):
        self.path, self.bank, self.kind = path, bank, kind
        prefix = f"D{kind}"
        self.pending = path / f"{prefix}.open.mf4"
        self.final = path / f"{prefix}.mf4"
        layout = path / f"{prefix}.tsv"
        fields = ["f\t8\ttime", "u\t8\tCaptureNs", "u\t8\tRelease", "u\t8\tCommit",
                  "i\t4\tOutcome", "u\t4\tBinding", "u\t4\tOrdinal", "b\t32\tRevision",
                  "u\t4\tInstance", "u\t4\tFlags", "f\t8\tX", "f\t8\tY", "f\t8\tResult"]
        if kind == 4:
            fields += ["f\t8\tTx", "f\t8\tTy", "u\t4\tXLow", "u\t4\tXHigh",
                       "u\t4\tYLow", "u\t4\tYHigh"]
        persist(layout, ("\n".join(fields) + "\n").encode())
        fifo = path / f"{prefix}.fifo"
        os.mkfifo(fifo, 0o600)
        try:
            with os.fdopen(os.open(fifo, os.O_RDWR | os.O_NONBLOCK), "rb"):
                with fifo.open("rb", buffering=0) as capture:
                    self.writer = subprocess.Popen([binary, self.pending, layout], stdin=capture)
                try:
                    bank.send(f"22 {kind} {os.fsencode(fifo.resolve()).hex()}")
                    if bank.reply() != "diagnostic 1":
                        raise RuntimeError(f"native D{kind} route rejected")
                except BaseException:
                    self.abort()
                    raise
        finally:
            fifo.unlink()

    def close(self):
        try:
            self.bank.send(f"23 {self.kind}")
            tag, accepted, lost = self.bank.reply().split()
            if tag != "diagnostic":
                raise RuntimeError("native diagnostic status unavailable")
            result = {"records": int(accepted), "lost": int(lost)}
            rc = self.writer.wait(timeout=10)
            if rc:
                result["writer_exit"] = rc
            elif result["records"]:
                self.pending.rename(self.final)
                result["sha256"] = hashlib.sha256(self.final.read_bytes()).hexdigest()
            result["status"] = "INCOMPLETE" if rc or result["lost"] else "COMPLETE"
            return result
        finally:
            self.abort()

    def abort(self):
        if self.writer.poll() is None:
            self.writer.kill()
            self.writer.wait()
