import os
import unittest

from core.datasets.cdf import export_cdf, import_cdf
from core.datasets.revision import Dataset
from test_dataset_revision import catalog, SCALAR, CURVE, MAP


def fixture():
    # Declare the axis display units in the same Catalog as the physical values.
    import json
    from core.catalog.catalog import Catalog

    source = json.loads(catalog().export())
    for item in source["objects"]:
        if item["kind"] in ("curve", "map"):
            for field in item["type"]["fields"]:
                if field["name"] in ("x", "y"):
                    field["unit"] = "1"
    model = Catalog(source["objects"], source["units"], 1)
    revision = Dataset.create(model, {
        SCALAR: 17, CURVE: {"x": [1, 2], "values": [0.125, -0.5]},
        MAP: {"x": [1, 2], "y": [2, 4], "values": [[2, 3], [5, 7]]},
    })
    return model, revision


class CatalogCdf(unittest.TestCase):
    def test_roundtrip_preserves_values_identity_shape_and_type(self):
        model, revision = fixture()
        data = export_cdf(model, revision)
        self.assertEqual(import_cdf(model, data).identity, revision.identity)
        self.assertIn(b"<VG>\n", data)
        self.assertIn(b"<V>5.0</V>", data)
        with self.assertRaises(ValueError):
            import_cdf(catalog("percent"), data)
        for malformed in (data[:-10], data.replace(b"<V>17</V>", b"<V>-1</V>"),
                          data.replace(b"<V>17</V>", b"<VT>17</VT>"),
                          data.replace(b"STD_AXIS", b"COM_AXIS"),
                          data.replace(b"UNIT-DISPLAY-NAME>1", b"UNIT-DISPLAY-NAME>m")):
            with self.assertRaises(ValueError):
                import_cdf(model, malformed)

    @unittest.skipUnless(os.environ.get("VCLP_CDF_DTD"), "external CDF 2.0 DTD unavailable")
    def test_external_schema(self):
        from lxml import etree

        model, revision = fixture()
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        schema = etree.DTD(os.environ["VCLP_CDF_DTD"])
        schema.assertValid(etree.fromstring(export_cdf(model, revision), parser=parser))
