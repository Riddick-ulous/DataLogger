import unittest
from uuid import UUID

from core.catalog.catalog import Catalog
from core.datasets.revision import CheckpointHistory, Dataset

SCALAR, CURVE, MAP = (str(UUID(int=n)) for n in (71, 72, 73))
U32 = {"kind": "u32"}
F32 = {"kind": "f32", "allow_nan": False, "allow_inf": False}


def array(element, *dimensions):
    return {"kind": "array", "dimensions": list(dimensions), "element": element}


def structure(**fields):
    return {"kind": "struct", "revision": 1,
            "fields": [{"name": name, "type": field} for name, field in fields.items()]}


def catalog(scalar_unit="1"):
    records = [
        (SCALAR, "parameter", U32, scalar_unit),
        (CURVE, "curve", structure(x=array(U32, 2), values=array(F32, 2)), "1"),
        (MAP, "map", structure(x=array(U32, 2), y=array(U32, 2), values=array(F32, 2, 2)), "1"),
    ]
    return Catalog([{"object_id": id_, "name": kind, "kind": kind, "type": schema,
                     "unit": unit, "dimension": "number", "source_key": kind,
                     "owner": "param", "capabilities": ["calibratable"]}
                    for id_, kind, schema, unit in records],
                   {"1": "number", "percent": "number"}, 1)


class DatasetRevision(unittest.TestCase):
    def test_hash_comparison_and_immutable_checkpoint_reconstruction(self):
        model = catalog()
        table = {"x": [1, 2], "y": [2, 3], "values": [[1, 2], [3, 4]]}
        first = Dataset.create(model, {SCALAR: 7, MAP: table})
        self.assertEqual(first, Dataset.create(model, {MAP: table, SCALAR: 7}))
        table["values"][0][0] = 9
        self.assertEqual(first.read(MAP)["values"][0][0], 1)
        second = Dataset.create(model, {MAP: first.read(MAP), SCALAR: 8})
        self.assertEqual(first.compare(second), {SCALAR: (7, 8)})
        history = CheckpointHistory(model, [(50, first.identity), (80, second.identity)],
                                    {first.identity: first.serialized, second.identity: second.serialized})
        self.assertEqual(history.at(79).identity, first.identity)
        self.assertEqual(history.at(80).read(SCALAR), 8)
        with self.assertRaises(LookupError):
            history.at(49)
        with self.assertRaises(ValueError):
            Dataset.load(catalog("percent"), first.serialized, first.identity)
        with self.assertRaises(ValueError):
            Dataset.load(model, first.serialized + b" ", first.identity)

    def test_curve_rejects_nonmonotonic_axis_and_dimension_mismatch(self):
        model = catalog()
        for value in ({"x": [2, 1], "values": [1, 2]},
                      {"x": [1, 2], "values": [1]}):
            with self.assertRaises(ValueError):
                Dataset.create(model, {CURVE: value})
        self.assertEqual(Dataset.create(model, {CURVE: {"x": [1, 2], "values": [1, 2]}})
                         .read(CURVE)["values"], [1, 2])

    def test_merge_preserves_distinct_edits_and_reports_same_object_conflict(self):
        from core.datasets.revision import merge

        model = catalog()
        curve = {"x": [1, 2], "values": [1, 2]}
        base = Dataset.create(model, {SCALAR: 7, CURVE: curve})
        left = Dataset.create(model, {SCALAR: 8, CURVE: curve})
        right = Dataset.create(model, {SCALAR: 7, CURVE: {"x": [1, 2], "values": [3, 4]}})
        result, conflicts = merge(model, base, left, right)
        self.assertEqual(conflicts, ())
        self.assertEqual(result.read(SCALAR), 8)
        self.assertEqual(result.read(CURVE)["values"], [3, 4])
        incompatible = Dataset.create(model, {SCALAR: 9, CURVE: curve})
        self.assertEqual(merge(model, base, left, incompatible), (None, (SCALAR,)))
