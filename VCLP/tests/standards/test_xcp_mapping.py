import unittest
import hashlib
import json
from uuid import UUID

from core.catalog.catalog import Catalog
from services.standards.xcp_mapping import XcpAddressMap


def descriptor(number, capability):
    return {
        "object_id": str(UUID(int=number)), "name": f"item{number}",
        "kind": "signal", "owner": "producer:a", "source_key": f"test:{number}",
        "unit": "1", "dimension": "dimensionless", "type": {"kind": "u32"},
        "capabilities": [capability],
    }


class XcpMappingProbe(unittest.TestCase):
    def test_derived_map_is_deterministic_and_catalog_bound(self):
        first = descriptor(1, "measurable")
        second = descriptor(2, "calibratable")
        catalog = Catalog([second, first], {"1": "dimensionless"}, 7)
        mapping = XcpAddressMap(catalog, 7)
        replay = XcpAddressMap(Catalog([first, second], {"1": "dimensionless"}, 7), 7)
        self.assertEqual(mapping.export(), replay.export())
        self.assertEqual(mapping.sha256, hashlib.sha256(mapping.export()).hexdigest())
        manifest = json.loads(mapping.export())
        self.assertEqual(manifest["catalog_sha256"], catalog.sha256)
        self.assertEqual(manifest["generation"], 7)
        self.assertEqual([item["address"] for item in manifest["objects"]], [1, 2])
        self.assertFalse(manifest["objects"][0]["writable"])
        self.assertFalse(manifest["objects"][1]["readable"])
        renamed = Catalog([dict(first, name="renamed"), second],
                          {"1": "dimensionless"}, 7)
        self.assertNotEqual(mapping.sha256, XcpAddressMap(renamed, 7).sha256)

    def test_virtual_addresses_are_catalog_bound_and_no_raw_writes(self):
        measurement = descriptor(1, "measurable")
        calibration = descriptor(2, "calibratable")
        catalog = Catalog([measurement, calibration], {"1": "dimensionless"}, 7)
        mapping = XcpAddressMap(catalog, 7)
        measure_address = catalog.handle(measurement["object_id"]).index + 1
        calibrate_address = catalog.handle(calibration["object_id"]).index + 1
        self.assertEqual(mapping.resolve(measure_address, 7, catalog.sha256).object_id,
                         measurement["object_id"])
        self.assertEqual(mapping.resolve(calibrate_address, 7, catalog.sha256, write=True).object_id,
                         calibration["object_id"])
        with self.assertRaises(PermissionError):
            mapping.resolve(measure_address, 7, catalog.sha256, write=True)
        with self.assertRaises(PermissionError):
            mapping.resolve(calibrate_address, 7, catalog.sha256)
        with self.assertRaises(ValueError):
            mapping.resolve(measure_address, 8, catalog.sha256)
        with self.assertRaises(KeyError):
            mapping.resolve(0, 7, catalog.sha256)
        with self.assertRaises(ValueError):
            XcpAddressMap(catalog, 8)
        changed = Catalog([dict(measurement, name="newName"), calibration],
                          {"1": "dimensionless"}, 7)
        self.assertNotEqual(changed.sha256, catalog.sha256)
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            mapping.resolve(measure_address, 7, changed.sha256)
