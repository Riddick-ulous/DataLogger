"""Generate deterministic scalar bindings for one admitted native task."""
from core.catalog.catalog import canonical_bytes

SCALAR_CODES = dict(zip(
    ("u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64", "f32", "f64", "bool", "enum32"),
    range(1, 13),
))


def compile_task_bindings(catalog, generation, tag, owner, *, inputs, outputs, parameters=(), structured=None):
    if (type(generation) is not int or not 0 <= generation <= 0xFFFFFFFF
            or type(tag) is not int or not 0 <= tag <= 0xFFFF or not owner):
        raise ValueError("invalid deployment binding identity")
    bindings = {}
    structured = {} if structured is None else dict(structured)
    for identities, capability in ((inputs, "readable"), (outputs, "writable"),
                                   (parameters, "parameter")):
        for identity in identities:
            handle = catalog.handle(identity)
            if handle.generation != generation:
                raise ValueError("binding generation differs from catalog")
            descriptor = catalog.resolve(handle)
            schema = descriptor["type"]
            kinds = ("parameter",) if capability == "parameter" else ("signal", "diagnostic")
            layout = structured.get(descriptor["object_id"])
            if layout is not None:
                kind = descriptor["kind"]
                if capability != "parameter" or kind not in ("curve", "map"):
                    raise ValueError("structured layout requires a curve or map parameter")
                if not isinstance(layout, dict) or set(layout) != {"max_x", "max_y", "fixed", "full_copy"}:
                    raise ValueError("incomplete structured binding admission")
                a, b = layout["max_x"], layout["max_y"]
                if (type(a) is not int or type(b) is not int or not 1 <= a <= 0xffffffff
                        or not 0 <= b <= 0xffffffff or bool(b) != (kind == "map")
                        or type(layout["fixed"]) is not bool or type(layout["full_copy"]) is not bool):
                    raise ValueError("invalid admitted structured shape")
                if 32 + 8 * (a + b + a * (b or 1)) > 0xffffffff:
                    raise ValueError("admitted image exceeds local layout")
            elif descriptor["kind"] not in kinds or schema["kind"] not in SCALAR_CODES:
                raise ValueError("runtime binding requires an admitted scalar or structured parameter")
            if capability == "parameter" and "calibratable" not in descriptor["capabilities"]:
                raise PermissionError("parameter is not admitted for calibration snapshots")
            if capability == "writable" and descriptor["owner"] != owner:
                raise PermissionError("task does not own output")
            record = bindings.setdefault(handle.index, {
                "token": (tag << 16) | handle.index,
                "object_id": descriptor["object_id"],
                "type": 10 if layout is not None else SCALAR_CODES[schema["kind"]],
                "readable": False,
                "writable": False,
                "allow_nan": schema.get("allow_nan", False),
                "allow_inf": schema.get("allow_inf", False),
                "parameter": False,
            })
            if layout is not None:
                record["structured"] = {**layout, "kind": 1 if kind == "curve" else 2}
            if record[capability]:
                raise ValueError("duplicate task binding")
            record[capability] = True
    return canonical_bytes({
        "catalog_sha256": catalog.sha256, "generation": generation, "owner": owner,
        "bindings": [bindings[index] for index in sorted(bindings)],
    })
