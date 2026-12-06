import unittest
from uuid import UUID

from core.catalog.catalog import Catalog, Handle, MAX_SLOTS, dbc_source_key
from test_model import SIGNAL, UNITS


def signal(index):
    return dict(SIGNAL, object_id=str(UUID(int=index + 1)), name=f"signal{index}",
                source_key=f"test:{index}")


class CatalogAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.descriptors = [signal(index) for index in range(MAX_SLOTS)]
        cls.catalog = Catalog(cls.descriptors, UNITS, 1)

    def test_cat_004_entire_u16_range(self):
        indices = {self.catalog.handle(obj["object_id"]).index for obj in self.descriptors}
        self.assertEqual(indices, set(range(MAX_SLOTS)))
        self.assertEqual(self.catalog.resolve(Handle(1, 65_535))["object_id"],
                         self.descriptors[-1]["object_id"])

    def test_cat_005_capacity_and_deterministic_hash(self):
        with self.assertRaisesRegex(ValueError, "exceeds 65536"):
            Catalog([*self.descriptors, signal(MAX_SLOTS)], UNITS, 1)
        reverse = Catalog(list(reversed(self.descriptors)), UNITS, 2)
        self.assertEqual(reverse.sha256, self.catalog.sha256)

    def test_cat_006_export_and_generation(self):
        first = Catalog([SIGNAL], UNITS, 7)
        second = Catalog.load(first.export(), 8)
        identity = SIGNAL["object_id"]
        descriptor = second.resolve(second.handle(identity))
        self.assertEqual((descriptor["object_id"], descriptor["type"]), (identity, SIGNAL["type"]))
        self.assertEqual(first.sha256, second.sha256)
        with self.assertRaisesRegex(ValueError, "stale"):
            second.resolve(first.handle(identity))

    def test_reg_003_equal_signal_names_in_distinct_messages(self):
        first = dict(signal(0), name="bus0.MessageA.rpm",
                     source_key=dbc_source_key("bus0", False, 10, "MessageA", "rpm"))
        second = dict(signal(1), name="bus0.MessageB.rpm",
                      source_key=dbc_source_key("bus0", False, 11, "MessageB", "rpm"))
        catalog = Catalog([first], UNITS, 1).merge([first, second], 2)
        self.assertNotEqual(catalog.handle(first["object_id"]), catalog.handle(second["object_id"]))
        with self.assertRaisesRegex(ValueError, "conflicting"):
            catalog.merge([dict(first, owner="other")], 3)
