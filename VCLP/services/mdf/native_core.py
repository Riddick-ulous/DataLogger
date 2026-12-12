"""Bounded host export of the approved System Core V1 profile."""
import hashlib
from struct import pack
import subprocess

from core.diagnostics.core_samples import core_samples
from services.mdf.native_segments import persist


class NativeCore:
    def __init__(self):
        self.payload = bytearray()
        self.layout = None
        self.channels = None
        self.next_ns = 0
        self.samples = 0
        self.lost = 0

    def sample(self, now, bank, recorder_stats):
        if now < self.next_ns:
            return
        self.next_ns = (now // 1_000_000_000 + 1) * 1_000_000_000
        if self.samples == 60:
            self.lost += 1
            return
        bank.send("20")
        tag, *rx = bank.reply().split()
        if tag != "core" or len(rx) != 4:
            raise RuntimeError("native CAN counter provider unavailable")
        providers = {f"System.Can.{bus}.Rx": (int(count), now) for bus, count in enumerate(rx)}
        providers["System.Logging.Dropped"] = (recorder_stats["lost"], now)
        samples = core_samples(providers, now)
        fields = ["f\t8\ttime", "u\t8\tCaptureNs"]
        self.payload.extend(pack("<dQ", now / 1e9, now))
        for sample in samples:
            kind, width, fmt = {"array": ("b", 16, "16s"), "u64": ("u", 8, "Q"),
                                "u32": ("u", 4, "I"), "u8": ("u", 1, "B"),
                                "bool": ("u", 1, "B")}[sample.kind]
            if self.layout is None:
                fields.extend((f"{kind}\t{width}\t{sample.name}", f"u\t1\t{sample.name}.Quality",
                               f"u\t8\t{sample.name}.SourceNs"))
            self.payload.extend(pack("<" + fmt + "BQ", sample.value, sample.quality, sample.source_ns))
        if self.layout is None:
            self.layout = ("\n".join(fields) + "\n").encode()
            self.channels = [{"name": s.name, "uuid": s.uuid, "unit": s.unit, "type": s.kind} for s in samples]
        self.samples += 1

    def finalize(self, root, binary):
        layout = root / "system-core.tsv"
        pending = root / "system-core.open.mf4"
        persist(layout, self.layout)
        subprocess.run([binary, pending, layout], input=self.payload, check=True, timeout=10)
        final = root / "system-core.mf4"
        pending.rename(final)
        return {"sha256": hashlib.sha256(final.read_bytes()).hexdigest(),
                "channels": self.channels, "samples": self.samples, "lost": self.lost}
