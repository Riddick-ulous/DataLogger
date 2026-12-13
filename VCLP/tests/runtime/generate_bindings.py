"""Build the native runtime integration artifact from the canonical Catalog."""
import json
from pathlib import Path
import sys
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core.catalog.catalog import Catalog
from core.config_compiler.runtime_bindings import compile_task_bindings

virtual = len(sys.argv) > 2 and sys.argv[2] == "virtual"
identities = [str(UUID(int=i)) for i in (1, 2)]
objects = [{
    "object_id": identity, "name": f"Signal.Value{i}", "kind": "signal",
    "type": {"kind": "f64", "allow_nan": False, "allow_inf": False} if virtual else {"kind": "u32"},
    "owner": "CanRx" if virtual and i == 0 else "Task9", "source_key": f"native:{i}",
    "unit": "1", "dimension": "scalar",
    "capabilities": (["measurable", "loggable"] if i else ["override"]) if virtual else [],
} for i, identity in enumerate(identities)]
gain = str(UUID(int=3))
if virtual:
    objects.append({"object_id": gain, "name": "Parameter.Gain", "kind": "parameter",
                    "owner": "Calibration", "source_key": "param:gain", "unit": "1",
                    "dimension": "scalar", "capabilities": ["calibratable"],
                    "type": {"kind": "f64", "allow_nan": False, "allow_inf": False}})
curve, table = (str(UUID(int=n)) for n in (4, 5))
structured = {}
if virtual:
    for identity, kind, axes in ((curve, "curve", ("x",)), (table, "map", ("x", "y"))):
        fields = [{"name": axis, "unit": "1", "type": {
            "kind": "array", "dimensions": [2], "element": {"kind": "f64", "allow_nan": False, "allow_inf": False}}} for axis in axes]
        fields.append({"name": "values", "type": {"kind": "array",
                       "dimensions": [2] * len(axes), "element": {"kind": "f64", "allow_nan": False, "allow_inf": False}}})
        objects.append({"object_id": identity, "name": kind, "kind": kind, "unit": "1",
                        "owner": "Calibration", "source_key": kind, "dimension": "scalar",
                        "capabilities": ["calibratable"],
                        "type": {"kind": "struct", "revision": 1, "fields": fields}})
        structured[identity] = {"max_x": 2, "max_y": 2 if kind == "map" else 0,
                                "fixed": True, "full_copy": False}
if virtual:
    # Preserve the existing parameter handles and append typed native outputs.
    kinds = ("u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "f32", "bool", "enum32")
    for slot, kind in enumerate(kinds, 5):
        identity = str(UUID(int=slot + 1))
        identities.append(identity)
        schema = {"kind": kind}
        if kind == "f32":
            schema.update(allow_nan=False, allow_inf=False)
        objects.append({"object_id": identity, "name": f"Signal.Sequence.{kind}", "kind": "signal",
                        "owner": "Task9", "source_key": f"native:{slot}", "unit": "1",
                        "dimension": "scalar", "capabilities": ["loggable", "measurable"], "type": schema})
slow = str(UUID(int=17))
if virtual:
    objects.append({"object_id": slow, "name": "Signal.SlowSequence", "kind": "signal",
                    "owner": "Task10", "source_key": "native:16", "unit": "1", "dimension": "scalar",
                    "capabilities": ["loggable", "measurable"], "type": {"kind": "u32"}})
if virtual:
    for offset in range(1012):
        slot = 17 + offset
        identity = str(UUID(int=slot + 1))
        identities.append(identity)
        objects.append({"object_id": identity, "name": f"Signal.Sequence.Offset{offset}", "kind": "signal",
                        "owner": "Task9", "source_key": f"native:{slot}", "unit": "1",
                        "dimension": "scalar", "capabilities": ["loggable"], "type": {"kind": "u32"}})
peer_input = str(UUID(int=1030))
if virtual:
    objects.append({"object_id": peer_input, "name": "Signal.PeerSecondary", "kind": "signal",
                    "owner": "Peer", "source_key": "peer:secondary", "unit": "1",
                    "dimension": "scalar", "capabilities": [],
                    "type": {"kind": "f64", "allow_nan": False, "allow_inf": False}})
catalog = Catalog(objects, {"1": "scalar"}, 3)
artifact = json.loads(compile_task_bindings(catalog, 3, 3, "Task9",
                                         inputs=identities[:1] + ([peer_input] if virtual else []),
                                         outputs=identities[1:] if virtual else identities,
                                         parameters=(gain, curve, table) if virtual else (), structured=structured))
if virtual:
    slow_artifact = json.loads(compile_task_bindings(catalog, 3, 3, "Task10",
                                                    inputs=identities[:1], outputs=[slow]))
    artifact["additional_record_outputs"] = [
        item for item in slow_artifact["bindings"] if item["writable"]]
rows = []
for item in artifact["bindings"]:
    fields = [str(item[key]).lower() for key in
              ("token", "type", "readable", "writable", "allow_nan", "allow_inf", "parameter")]
    if layout := item.get("structured"):
        fields.extend(str(layout[key]).lower() for key in ("kind", "max_x", "max_y", "full_copy", "fixed"))
    if item["object_id"] == table:
        fields.append("1")  # map lookup instance for this host fixture
    slot = item["token"] & 0xFFFF
    while len(rows) < slot:
        rows.append("    {},")
    rows.append("    {" + ", ".join(fields) + "},")
Path(sys.argv[1]).write_text(
    "#pragma once\n#include \"core/runtime/host.hpp\"\n"
    "inline constexpr vclp::runtime::Binding generated_bindings[]{\n"
    + "\n".join(rows) + "\n};\n"
    + f"inline constexpr unsigned generated_generation = {artifact['generation']};\n",
    encoding="utf-8")

if virtual:
    Path(sys.argv[1]).with_suffix(".catalog.json").write_bytes(catalog.export())
    from core.can.dbc_rx import compile_route
    from core.datasets.revision import Dataset
    from struct import pack

    from core.datasets.native_image import encode_native_image
    from struct import iter_unpack

    dataset = Dataset.create(catalog, {gain: 2.0,
        curve: {"x": [0., 4.], "values": [1., 1.]},
        table: {"x": [0., 4.], "y": [0., 2.], "values": [[0., 0.], [0., 0.]]}})
    Path(sys.argv[1]).with_suffix(".bindings.json").write_text(json.dumps(artifact), encoding="utf-8")
    revision = ", ".join(str(byte) for byte in bytes.fromhex(dataset.identity))
    bits = int.from_bytes(pack("<d", dataset.read(gain)), "little")
    Path(sys.argv[1]).with_suffix(".dataset.json").write_bytes(dataset.serialized)

    def cpp_field(field):
        return "{" + ", ".join(str(value).lower() for value in
                               (field.start, field.width, field.motorola, field.signed)) + "}"

    lines = []
    for bus, name in enumerate(("Intel", "Motorola", "Intel", "Motorola")):
        dbc = Path(__file__).with_name("dbc") / f"bus{bus % 2}.dbc"
        identifier, selector, field = compile_route(dbc.read_text(encoding="utf-8"), name, "Value")
        mux_field = "vclp::can::Field" + cpp_field(selector) if selector else "{}"
        mux_value = field.role[1:] if selector else "{}"
        lines.append(
            f"inline vclp::can::RxRoute make_route_{bus}(vclp::signal_store::Store& store) {{\n"
            f"    return {{store, 1, generated_generation, {bus}, {identifier}, false, {mux_field},\n"
            f"             {{{{0, {cpp_field(field)}, {field.factor}, {field.offset}, {mux_value}}}}}}};\n"
            "}\n"
        )
    with Path(sys.argv[1]).open("a", encoding="utf-8") as generated:
        generated.write('#include "core/can/acquisition.hpp"\n' + "".join(lines))
        for entry in slow_artifact["bindings"]:
            if entry["writable"]:
                generated.write(f"inline constexpr vclp::runtime::Binding slow_output"
                                f"{{{entry['token']}, {entry['type']}, false, true}};\n")
        generated.write(f"inline constexpr unsigned peer_secondary_slot = {catalog.handle(peer_input).index};\n")
        generated.write(f"inline constexpr vclp::runtime::ParameterRevision initial_revision{{{revision}}};\n")
        parameters = [f"{{0x30002, 10, {bits}ULL}}"]
        for index, identity in enumerate((curve, table), 3):
            layout = structured[identity]
            image = encode_native_image(catalog, dataset, identity, max_x=layout["max_x"],
                                        max_y=layout["max_y"], fixed=True)
            data = ", ".join(f"{word}ULL" for word, in iter_unpack("<Q", image))
            generated.write(f"inline constexpr std::uint64_t image_{index}[]{{{data}}};\n")
            parameters.append(f"{{0x3000{index}, 10, 0, image_{index}}}")
        generated.write("inline constexpr vclp::runtime::ParameterValue initial_parameters[]{"
                        + ", ".join(parameters) + "};\n")
