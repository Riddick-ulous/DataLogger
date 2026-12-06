from copy import deepcopy
import unittest

from contracts.catalog.model import rebind, validate_objects, validate_value

UNITS = {"m/s": "speed", "s": "time"}
SIGNAL = {
    "object_id": "d7dcdb6a-b0a2-4c48-9bf0-930db5081042",
    "name": "vehicleSpeed", "kind": "signal", "owner": "producer:a",
    "source_key": "dbc:bus1:std:123:msg:speed", "unit": "m/s", "dimension": "speed",
    "type": {"kind": "f32", "allow_nan": False, "allow_inf": False},
}


class CatalogContractAcceptance(unittest.TestCase):
    def test_cat_001_rename_and_rebind(self):
        changed = rebind(SIGNAL, name="roadSpeed", owner="producer:b", source_key="dbc:bus2:std:123:msg:speed")
        validate_objects([changed], UNITS)
        self.assertEqual(changed["object_id"], SIGNAL["object_id"])
        self.assertEqual(changed["aliases"], [SIGNAL["name"]])
        self.assertNotEqual(changed["source_key"], SIGNAL["source_key"])
        self.assertNotEqual(changed["owner"], SIGNAL["owner"])
        for field in ("name", "owner", "source_key"):
            arguments = {"name": "roadSpeed", "owner": "producer:b", "source_key": "source:b"}
            arguments[field] = ""
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "required"):
                rebind(SIGNAL, **arguments)

    def test_cat_002_duplicate_id_two_owners_incompatible_unit(self):
        for objects, diagnostic in [
            ([SIGNAL, deepcopy(SIGNAL)], "duplicate UUID"),
            ([dict(SIGNAL, owner=["producer:a", "producer:b"])], "one writer"),
            ([dict(SIGNAL, unit="s")], "incompatible unit"),
        ]:
            with self.subTest(diagnostic=diagnostic), self.assertRaisesRegex(ValueError, diagnostic):
                validate_objects(objects, UNITS)

    def test_cat_003_primitives_and_bounds(self):
        for bits in (8, 16, 32, 64):
            for prefix, maximum in (("i", (1 << (bits - 1)) - 1), ("u", (1 << bits) - 1)):
                schema = {"kind": f"{prefix}{bits}"}
                validate_value(schema, maximum)
                with self.assertRaises(ValueError):
                    validate_value(schema, maximum + 1)
        for kind in ("f32", "f64"):
            schema = {"kind": kind, "allow_nan": True, "allow_inf": False}
            validate_value(schema, float("nan"))
            with self.assertRaises(ValueError):
                validate_value(dict(schema, allow_nan=False), float("nan"))
            with self.assertRaises(ValueError):
                validate_value(schema, float("inf"))
        validate_value({"kind": "enum32"}, -(1 << 31))
        validate_value({"kind": "bool"}, True)
        with self.assertRaises(ValueError):
            validate_value({"kind": "bool"}, 1)
        validate_value({"kind": "bytes", "max_length": 2}, b"12")
        with self.assertRaises(ValueError):
            validate_value({"kind": "bytes", "max_length": 2}, b"123")
        array = {"kind": "array", "dimensions": [2], "element": {"kind": "u8"}}
        layout = {"kind": "struct", "revision": 1, "fields": [{"name": "samples", "type": array}]}
        validate_value(layout, {"samples": [0, 255]})
        for invalid in ({"samples": [1]}, {"samples": [0, True]}, {"samples": [0, 1], "extra": 0}):
            with self.assertRaises(ValueError):
                validate_value(layout, invalid)

    def test_reg_24_naming_and_capability_boundaries(self):
        descriptor = dict(SIGNAL, capabilities=["rx_observable", "override"])
        validate_objects([descriptor], UNITS)
        with self.assertRaisesRegex(ValueError, "name rejected"):
            validate_objects([descriptor], UNITS, r"[a-z_]+")
        self.assertNotIn("tx_capable", descriptor["capabilities"])
        with self.assertRaisesRegex(ValueError, "TX enable is configuration"):
            validate_objects([dict(descriptor, capabilities=["override", "tx_enabled"])], UNITS)
