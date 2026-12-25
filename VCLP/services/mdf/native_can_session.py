"""Control plane for an independently bounded native Profile C stream."""
import hashlib
import json
import os
import subprocess


from services.mdf.native_segments import NativeSegments


class NativeCanSession:
    def __init__(self, path, binary, bank, segment_rows=0):
        self.path, self.bank = path, bank
        self.pending = path / "raw-can.open.mf4"
        self.segments = None
        self.segment_rows = segment_rows
        self.publication_error = None
        self.fence_status = None
        self.start_status = {}
        if segment_rows:
            root = path / "raw-can"
            root.mkdir()
            self.segments = NativeSegments(root, stream_id="raw-can")
        fifo = path / "raw-can.fifo"
        os.mkfifo(fifo, 0o600)
        try:
            with os.fdopen(os.open(fifo, os.O_RDWR | os.O_NONBLOCK), "rb"):
                with fifo.open("rb", buffering=0) as capture:
                    command = [binary, self.pending]
                    if self.segments:
                        command.append(str(segment_rows))
                    self.writer = subprocess.Popen(command, stdin=capture)
                try:
                    bank.send(f"17 {os.fsencode(fifo.resolve()).hex()}")
                    fields = bank.reply().split()
                    if fields[:2] != ["raw", "1"] or len(fields) not in (2, 4):
                        raise RuntimeError("native raw CAN route rejected")
                    if len(fields) == 4:
                        self.start_status = {"start_owner_time_ns": int(fields[2]),
                                             "start_monotonic_ns": int(fields[3])}
                except BaseException:
                    self.writer.kill()
                    self.writer.wait()
                    raise
        finally:
            fifo.unlink()

    def publish_ready(self, context):
        if self.segments is None or self.publication_error is not None:
            return
        plan = json.dumps(context, sort_keys=True).encode()
        dependencies = tuple(f"dataset-{digest}.json"
                             for digest in context.get("revision_references", {}))
        number = self.segments.next_sequence
        try:
            while self.segments.publish(number, self.pending.with_name(f"{self.pending.name}.{number}"),
                                        segment_plan=plan, dependencies=dependencies):
                number += 1
        except (OSError, ValueError) as error:
            self.publication_error = str(error)

    def failed(self):
        rc = self.writer.poll()
        return self.publication_error is not None or rc is not None and rc != 0

    @property
    def committed_bytes(self):
        return self.segments.committed_bytes if self.segments is not None else 0

    def fence(self):
        """Stop native Raw CAN admission without waiting for writer drain."""
        if self.fence_status is not None:
            return dict(self.fence_status)
        self.bank.send("18")
        fields = self.bank.reply().split()
        if fields[:1] != ["raw"] or len(fields) not in (4, 6):
            raise RuntimeError("native raw CAN fence/status unavailable")
        self.fence_status = {"records": int(fields[1]), "lost": int(fields[2]),
                             "terminal_loss": int(fields[3])}
        if len(fields) == 6:
            self.fence_status.update(stop_owner_time_ns=int(fields[4]),
                                     stop_monotonic_ns=int(fields[5]))
        return dict(self.fence_status)

    def close(self, context):
        try:
            result = self.fence()
            rc = self.writer.wait(timeout=10)
            if self.segments:
                self.publish_ready(context)
                result["retained_segments"] = len(self.segments.committed)
                result["committed_segments"] = self.segments.next_sequence
                if self.segments.committed:
                    result["manifest_sha256"] = hashlib.sha256(
                        (self.segments.root / "manifest.json").read_bytes()).hexdigest()
                expected = (result["records"] + self.segment_rows - 1) // self.segment_rows
                if self.publication_error is not None:
                    result["error"] = self.publication_error
                elif self.segments.next_sequence != expected:
                    result["error"] = "native CAN total segment count differs from accepted rows"
            if rc:
                result["writer_exit"] = rc
            elif result["records"] and self.segments is None:
                final = self.path / "raw-can.mf4"
                self.pending.rename(final)
                with final.open("rb") as stream:
                    result["sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
            return result
        finally:
            if self.writer.poll() is None:
                self.writer.kill()
                self.writer.wait()
