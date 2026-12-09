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
catalog = Catalog([{
    "object_id": identity, "name": f"Signal.Value{i}", "kind": "signal",
    "type": {"kind": "f64", "allow_nan": False, "allow_inf": False} if virtual else {"kind": "u32"},
    "owner": "CanRx" if virtual and i == 0 else "Task9", "source_key": f"native:{i}",
    "unit": "1", "dimension": "scalar",
} for i, identity in enumerate(identities)], {"1": "scalar"}, 3)
artifact = json.loads(compile_task_bindings(catalog, 3, 3, "Task9",
                                         inputs=identities[:1], outputs=identities[1:] if virtual else identities))
rows = []
for item in artifact["bindings"]:
    fields = [str(item[key]).lower() for key in
              ("token", "type", "readable", "writable", "allow_nan", "allow_inf")]
    rows.append("    {" + ", ".join(fields) + "},")
Path(sys.argv[1]).write_text(
    "#pragma once\n#include \"core/runtime/host.hpp\"\n"
    "inline constexpr vclp::runtime::Binding generated_bindings[]{\n"
    + "\n".join(rows) + "\n};\n"
    + f"inline constexpr unsigned generated_generation = {artifact['generation']};\n",
    encoding="utf-8")
