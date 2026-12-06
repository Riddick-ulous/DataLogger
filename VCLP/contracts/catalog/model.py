"""Host reference validation for the ICD-01 logical data model."""

from collections.abc import Mapping
from copy import deepcopy
import math
import re
from uuid import UUID

INTEGER_TYPES = {
    f"{prefix}{bits}": (-(1 << (bits - 1)), (1 << (bits - 1)) - 1)
    if prefix == "i" else (0, (1 << bits) - 1)
    for bits in (8, 16, 32, 64) for prefix in ("u", "i")
}
INTEGER_TYPES["enum32"] = INTEGER_TYPES["i32"]
CAPABILITIES = frozenset({
    "measurable", "loggable", "telemetry", "calibratable", "override",
    "rx_observable", "tx_capable", "replay", "persistent", "internal",
})
KINDS = frozenset({
    "signal", "parameter", "curve", "map", "message", "event", "task",
    "application", "diagnostic", "dataset",
})


def require(condition, location, message):
    if not condition:
        raise ValueError(f"{location}: {message}")


def text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_type(schema, location="type", depth=0):
    require(depth < 32 and isinstance(schema, Mapping), location, "expected bounded type schema")
    kind = schema.get("kind")
    require(isinstance(kind, str), location, "expected type kind")
    if kind in INTEGER_TYPES or kind == "bool":
        return
    if kind in ("f32", "f64"):
        for policy in ("allow_nan", "allow_inf"):
            require(type(schema.get(policy)) is bool, location, f"explicit {policy} required")
    elif kind == "bytes":
        limit = schema.get("max_length")
        require(type(limit) is int and limit >= 0, location, "invalid byte length bound")
    elif kind == "array":
        dimensions = schema.get("dimensions")
        require(isinstance(dimensions, list) and 0 < len(dimensions) <= 32 and
                all(type(n) is int and n > 0 for n in dimensions), location, "invalid array dimensions")
        validate_type(schema.get("element"), f"{location}.element", depth + 1)
    elif kind == "struct":
        revision = schema.get("revision")
        fields = schema.get("fields")
        require(type(revision) is int and revision > 0, location, "positive struct revision required")
        require(isinstance(fields, list) and fields, location, "ordered fields required")
        names = set()
        for field in fields:
            require(isinstance(field, Mapping) and text(field.get("name")), location, "invalid field")
            name = field["name"]
            require(name not in names, location, f"duplicate field {name}")
            names.add(name)
            validate_type(field.get("type"), f"{location}.{name}", depth + 1)
    else:
        raise ValueError(f"{location}: unknown type {kind}")


def validate_value(schema, value):
    validate_type(schema)
    _validate_value(schema, value, "value")


def _validate_value(schema, value, location):
    kind = schema["kind"]
    if kind in INTEGER_TYPES:
        lower, upper = INTEGER_TYPES[kind]
        require(type(value) is int and lower <= value <= upper, location, f"outside {kind} range")
    elif kind == "bool":
        require(type(value) is bool, location, "expected boolean")
    elif kind in ("f32", "f64"):
        require(type(value) in (float, int), location, "expected number")
        maximum = float.fromhex("0x1.fffffep127") if kind == "f32" else float.fromhex("0x1.fffffffffffffp1023")
        if type(value) is float and math.isnan(value):
            require(schema["allow_nan"], location, "NaN rejected")
        elif type(value) is float and math.isinf(value):
            require(schema["allow_inf"], location, "infinity rejected")
        else:
            require(abs(value) <= maximum, location, f"outside {kind} range")
    elif kind == "bytes":
        require(isinstance(value, bytes) and len(value) <= schema["max_length"], location, "invalid bytes")
    elif kind == "array":
        _validate_array(schema["element"], schema["dimensions"], value, location)
    elif kind == "struct":
        fields = {field["name"]: field["type"] for field in schema["fields"]}
        require(isinstance(value, Mapping) and value.keys() == fields.keys(), location, "struct fields differ")
        for name, field_type in fields.items():
            _validate_value(field_type, value[name], f"{location}.{name}")


def _validate_array(element, dimensions, value, location):
    require(isinstance(value, (tuple, list)) and len(value) == dimensions[0], location, "array shape differs")
    for index, item in enumerate(value):
        item_location = f"{location}[{index}]"
        if len(dimensions) == 1:
            _validate_value(element, item, item_location)
        else:
            _validate_array(element, dimensions[1:], item, item_location)


def validate_objects(objects, units, naming_pattern=None):
    """Validate descriptors against a project unit-to-dimension registry."""
    pattern = re.compile(naming_pattern) if naming_pattern is not None else None
    ids, names, sources = set(), set(), set()
    for index, obj in enumerate(objects):
        location = f"object[{index}]"
        require(isinstance(obj, Mapping), location, "expected descriptor")
        try:
            identity = UUID(obj["object_id"])
        except (KeyError, ValueError, TypeError, AttributeError) as error:
            raise ValueError(f"{location}: invalid UUID") from error
        require(identity.int != 0 and identity not in ids, location, "nil or duplicate UUID")
        ids.add(identity)
        require(text(obj.get("name")), location, "name required")
        aliases = obj.get("aliases", [])
        require(isinstance(aliases, list) and all(text(alias) for alias in aliases), location, "invalid aliases")
        for name in [obj["name"], *aliases]:
            require(name not in names, location, f"duplicate name or alias {name}")
            names.add(name)
        require(pattern is None or pattern.fullmatch(obj["name"]), location, "name rejected by profile")
        require(text(obj.get("kind")) and obj["kind"] in KINDS, location, "invalid object kind")
        owner = obj.get("owner")
        require(text(owner), location, "expected one writer owner")
        source = obj.get("source_key")
        require(text(source) and source not in sources, location, "missing or duplicate source key")
        sources.add(source)
        unit = obj.get("unit")
        require(text(unit) and unit in units and units[unit] == obj.get("dimension"),
                location, "unknown or incompatible unit")
        validate_type(obj.get("type"), f"{location}.type")
        capabilities = obj.get("capabilities", [])
        require(isinstance(capabilities, list) and all(text(cap) and cap in CAPABILITIES for cap in capabilities),
                location, "unknown capability (TX enable is configuration)")
        require(len(capabilities) == len(set(capabilities)), location, "duplicate capability")
        timing = obj.get("timing", {})
        require(isinstance(timing, Mapping), location, "invalid timing")
        for key in ("min_interarrival_ns", "max_age_ns"):
            if key in timing:
                require(type(timing[key]) is int and timing[key] >= 0, location, f"invalid {key}")
        if "nominal_update_hz" in timing:
            rate = timing["nominal_update_hz"]
            require(type(rate) in (int, float) and 0 <= rate <= 1.7976931348623157e308,
                    location, "invalid nominal update rate")
        if "default_value" in timing:
            _validate_value(obj["type"], timing["default_value"], f"{location}.timing.default_value")


def rebind(descriptor, *, name, owner, source_key):
    """Preserve identity and historical aliases across an explicit mapping change."""
    require(text(name) and text(owner) and text(source_key), "rebind", "name, owner and source key required")
    result = deepcopy(descriptor)
    aliases = [alias for alias in result.get("aliases", []) if alias != name]
    if descriptor["name"] != name:
        aliases.append(descriptor["name"])
    result.update(name=name, owner=owner, source_key=source_key, aliases=aliases)
    return result
