"""Catalog-bound ASAM CDF 2.0 numeric subset, with strict lossless import."""
import json
import re
from xml.etree import ElementTree as XML

from core.datasets.revision import Dataset

CATEGORIES = {"parameter": "VALUE", "curve": "CURVE", "map": "MAP"}
NUMERIC = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
INTEGER = re.compile(r"[+-]?[0-9]+")


def _node(parent, name, value=None):
    child = XML.SubElement(parent, name)
    child.text = value
    return child


def _descriptors(catalog):
    return {entry["name"]: entry for entry in json.loads(catalog.export())["objects"]
            if entry["kind"] in CATEGORIES and "calibratable" in entry["capabilities"]}


def _array_field(descriptor, name):
    field = next(field for field in descriptor["type"]["fields"] if field["name"] == name)
    return field["type"], field.get("unit")


def _number(text, schema):
    kind = schema["kind"]
    if not text or len(text) > 128:
        raise ValueError("invalid CDF number")
    if kind in ("f32", "f64") and NUMERIC.fullmatch(text):
        return float(text)
    if kind in ("u8", "u16", "u32", "u64", "i8", "i16", "i32", "i64", "enum32") and INTEGER.fullmatch(text):
        return int(text)
    raise ValueError("unsupported physical number or Catalog scalar type")


def _values(parent, values):
    for value in values:
        _node(parent, "V", str(value))


def export_cdf(catalog, dataset):
    dataset = Dataset.load(catalog, dataset.serialized, dataset.identity)
    descriptors = {entry["object_id"]: entry for entry in _descriptors(catalog).values()}
    root = XML.Element("MSRSW")
    _node(root, "SHORT-NAME", "VCLP_" + catalog.sha256)
    _node(root, "CATEGORY", "CDF20")
    system = _node(_node(root, "SW-SYSTEMS"), "SW-SYSTEM")
    _node(system, "SHORT-NAME", "VCLP")
    tree = _node(_node(system, "SW-INSTANCE-SPEC"), "SW-INSTANCE-TREE")
    _node(tree, "SHORT-NAME", "VCLP")
    _node(tree, "CATEGORY", "VCD")
    for identity, value in json.loads(dataset.serialized)["parameters"].items():
        descriptor = descriptors[identity]
        category = CATEGORIES[descriptor["kind"]]
        instance = _node(tree, "SW-INSTANCE")
        _node(instance, "SHORT-NAME", descriptor["name"])
        _node(instance, "CATEGORY", category)
        variant = _node(_node(instance, "SW-INSTANCE-PROPS-VARIANTS"),
                        "SW-INSTANCE-PROPS-VARIANT")
        container = _node(variant, "SW-VALUE-CONT")
        _node(container, "UNIT-DISPLAY-NAME", descriptor["unit"])
        physical = _node(container, "SW-VALUES-PHYS")
        if category == "VALUE":
            _number(str(value), descriptor["type"])
            _values(physical, (value,))
            continue
        element, _ = _array_field(descriptor, "values")
        if category == "CURVE":
            for item in value["values"]:
                _number(str(item), element["element"])
            _values(physical, value["values"])
        else:
            for column in zip(*value["values"], strict=True):
                for item in column:
                    _number(str(item), element["element"])
                _values(_node(physical, "VG"), column)
        axes = _node(variant, "SW-AXIS-CONTS")
        for key in ("x", "y") if category == "MAP" else ("x",):
            axis_type, unit = _array_field(descriptor, key)
            if not unit:
                raise ValueError("CDF axis requires explicit Catalog unit")
            axis = _node(axes, "SW-AXIS-CONT")
            _node(axis, "CATEGORY", "STD_AXIS")
            _node(axis, "UNIT-DISPLAY-NAME", unit)
            for item in value[key]:
                _number(str(item), axis_type["element"])
            _values(_node(axis, "SW-VALUES-PHYS"), value[key])
    XML.indent(root)
    return XML.tostring(root, encoding="utf-8", xml_declaration=True)


def _children(node, *tags):
    if node.attrib or (node.text or "").strip() or [child.tag for child in node] != list(tags):
        raise ValueError(f"{node.tag}: unsupported content or child layout")
    if any((child.tail or "").strip() for child in node):
        raise ValueError(f"{node.tag}: unexpected mixed content")
    return tuple(node)


def _text(node):
    if node.attrib or len(node) or not (node.text or "").strip():
        raise ValueError(f"{node.tag}: text value required")
    return node.text.strip()


def _read_values(container, schema):
    if not len(container):
        raise ValueError("empty physical value array")
    return [_number(_text(node), schema) for node in _children(container, *("V" for _ in container))]


def import_cdf(catalog, content, *, max_bytes=8 * 1024 * 1024):
    # Parse a bounded UTF-8 artifact with no document type or entity declarations.
    if not isinstance(content, bytes) or len(content) > max_bytes:
        raise ValueError("CDF input exceeds admission or is not bytes")
    text = content.decode("utf-8")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper() or "\x00" in text:
        raise ValueError("CDF subset forbids DTD/entity declarations")
    try:
        root = XML.fromstring(text)
    except XML.ParseError as error:
        raise ValueError("malformed CDF XML") from error
    if root.tag != "MSRSW":
        raise ValueError("unsupported CDF root")
    name, version, systems = _children(root, "SHORT-NAME", "CATEGORY", "SW-SYSTEMS")
    if _text(name) != "VCLP_" + catalog.sha256 or _text(version) != "CDF20":
        raise ValueError("CDF Catalog or version differs")
    system, = _children(systems, "SW-SYSTEM")
    _, spec = _children(system, "SHORT-NAME", "SW-INSTANCE-SPEC")
    tree, = _children(spec, "SW-INSTANCE-TREE")
    name, category, *instances = _children(tree, "SHORT-NAME", "CATEGORY",
                                          *("SW-INSTANCE" for _ in range(max(0, len(tree) - 2))))
    if _text(category) != "VCD":
        raise ValueError("unsupported CDF instance tree category")
    descriptors = _descriptors(catalog)
    parameters = {}
    for instance in instances:
        name, category, variants = _children(instance, "SHORT-NAME", "CATEGORY",
                                            "SW-INSTANCE-PROPS-VARIANTS")
        descriptor = descriptors.get(_text(name))
        kind = _text(category)
        if descriptor is None or CATEGORIES[descriptor["kind"]] != kind:
            raise ValueError("CDF instance is not an admitted Catalog parameter")
        identity = descriptor["object_id"]
        if identity in parameters:
            raise ValueError("duplicate CDF parameter")
        variant, = _children(variants, "SW-INSTANCE-PROPS-VARIANT")
        containers = _children(variant, "SW-VALUE-CONT", *(() if kind == "VALUE" else ("SW-AXIS-CONTS",)))
        unit, physical = _children(containers[0], "UNIT-DISPLAY-NAME", "SW-VALUES-PHYS")
        if _text(unit) != descriptor["unit"]:
            raise ValueError("CDF physical unit differs from Catalog")
        if kind == "VALUE":
            scalar, = _children(physical, "V")
            parameters[identity] = _number(_text(scalar), descriptor["type"])
            continue
        axes = ("x", "y") if kind == "MAP" else ("x",)
        value = {}
        for label, item in zip(axes, _children(containers[1], *("SW-AXIS-CONT" for _ in axes)), strict=True):
            role, unit, points = _children(item, "CATEGORY", "UNIT-DISPLAY-NAME", "SW-VALUES-PHYS")
            field, expected_unit = _array_field(descriptor, label)
            if _text(role) != "STD_AXIS" or _text(unit) != expected_unit:
                raise ValueError("CDF axis type or unit is incompatible")
            value[label] = _read_values(points, field["element"])
        field, _ = _array_field(descriptor, "values")
        if kind == "MAP":
            columns = [_read_values(column, field["element"]) for column in
                       _children(physical, *("VG" for _ in value["y"]))]
            value["values"] = [list(row) for row in zip(*columns, strict=True)]
        else:
            value["values"] = _read_values(physical, field["element"])
        parameters[identity] = value
    return Dataset.create(catalog, parameters)
