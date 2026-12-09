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
    "capabilities": ["measurable"] if virtual and i == 1 else [],
} for i, identity in enumerate(identities)]
gain = str(UUID(int=3))
if virtual:
    objects.append({"object_id": gain, "name": "Parameter.Gain", "kind": "parameter",
                    "owner": "Calibration", "source_key": "param:gain", "unit": "1",
                    "dimension": "scalar", "capabilities": ["calibratable"],
                    "type": {"kind": "f64", "allow_nan": False, "allow_inf": False}})
catalog = Catalog(objects, {"1": "scalar"}, 3)
artifact = json.loads(compile_task_bindings(catalog, 3, 3, "Task9",
                                         inputs=identities[:1], outputs=identities[1:] if virtual else identities,
                                         parameters=(gain,) if virtual else ()))
rows = []
for item in artifact["bindings"]:
    fields = [str(item[key]).lower() for key in
              ("token", "type", "readable", "writable", "allow_nan", "allow_inf", "parameter")]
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

    dataset = Dataset.create(catalog, {gain: 2.0})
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
        generated.write(f"inline constexpr vclp::runtime::ParameterRevision initial_revision{{{revision}}};\n")
        generated.write(f"inline constexpr vclp::runtime::ParameterValue initial_parameters[]{{"
                        f"{{0x30002, 10, {bits}ULL}}}};\n")
