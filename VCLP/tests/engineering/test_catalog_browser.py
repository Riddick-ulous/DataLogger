"""Browser navigation and binding checks inspired by MCU_Sim Catalog tests."""

import importlib.util
import json
import unittest
from uuid import UUID


@unittest.skipUnless(importlib.util.find_spec('PySide6') is not None, 'Qt required')
class CatalogBrowserTest(unittest.TestCase):
    def test_32768_entries_filter_and_drag_stable_catalog_uuids(self):
        from PySide6.QtCore import QSortFilterProxyModel, Qt
        from PySide6.QtTest import QAbstractItemModelTester
        from engineering.ui.catalog_browser import CatalogModel, MIME

        model = CatalogModel()
        rows = [dict(object_id=str(UUID(int=i + 1)), name=f'Bus.{i // 512}.Measure{i}',
                     owner='Task A', kind='signal', capabilities=['measurable'], unit='V',
                     type={'kind': 'f64'}, source_key=f'TaskASlot{i}') for i in range(32768)]
        with_model = QAbstractItemModelTester(model, QAbstractItemModelTester.FailureReportingMode.Warning)
        model.reset(rows)
        self.assertIsNotNone(with_model)
        proxy = QSortFilterProxyModel()
        proxy.setSourceModel(model)
        proxy.setRecursiveFilteringEnabled(True)
        proxy.setFilterRole(Qt.ItemDataRole.UserRole)
        proxy.setFilterFixedString('TaskASlot32767')
        root = proxy.index(0, 0)
        self.assertEqual((proxy.rowCount(), proxy.rowCount(root)), (1, 1))
        leaf = proxy.index(0, 0, proxy.index(0, 0, root))
        self.assertEqual(model.descriptor(proxy.mapToSource(leaf)), rows[-1])
        first, last = (model.index_for(row['object_id']) for row in (rows[0], rows[-1]))
        mime = model.mimeData([first, last, last])
        self.assertEqual(json.loads(bytes(mime.data(MIME))), [rows[0]['object_id'], rows[-1]['object_id']])
