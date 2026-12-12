"""Control-plane native bank adapter for the Virtual ECU host executable."""
import json
from struct import iter_unpack, pack
from uuid import UUID

from core.catalog.catalog import Catalog
from core.datasets.native_image import encode_native_image

GAIN = str(UUID(int=3))


class NativeBank:
    def __init__(self, process, build):
        self.process = process
        self.catalog = Catalog.load((build / "generated_virtual_bindings.catalog.json").read_bytes(), 3)
        artifact = json.loads((build / "generated_virtual_bindings.bindings.json").read_bytes())
        self.record_outputs = {entry["object_id"]: entry["token"] & 0xFFFF
                               for entry in (*artifact["bindings"], *artifact.get("additional_record_outputs", ()))
                               if entry["writable"] and
                               "loggable" in self.catalog.resolve(self.catalog.handle(entry["object_id"]))["capabilities"]}
        self.bindings = [entry for entry in artifact["bindings"] if "structured" in entry]

    def send(self, command):
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()

    def reply(self):
        return self.process.stdout.readline().strip()

    def revision(self):
        self.send("10")
        kind, digest = self.reply().split()
        if kind != "revision":
            raise RuntimeError("native revision unavailable")
        return digest

    def command(self, command):
        self.send(command)
        response = self.reply()
        if response != "cal 0":
            raise RuntimeError(f"native transaction rejected: {response}")

    def prepare(self, base, target):
        bits = int.from_bytes(pack("<d", target.read(GAIN)), "little")
        chunks = []
        for binding in self.bindings:
            layout = binding["structured"]
            image = encode_native_image(self.catalog, target, binding["object_id"],
                                        max_x=layout["max_x"], max_y=layout["max_y"],
                                        fixed=layout["fixed"])
            chunks.extend([str(len(image) // 8), *(str(word) for word, in iter_unpack("<Q", image))])
        self.command(f"7 {base} {target.identity} {bits} " + " ".join(chunks))

    def activate(self):
        self.command("8")

    def abort(self):
        self.command("9")
