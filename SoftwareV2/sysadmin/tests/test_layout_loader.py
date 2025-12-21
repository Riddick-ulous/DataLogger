import unittest
from pathlib import Path

from sysadmin.layouts.layout_loader import (
    find_unused_bindings,
    generate_dynamic_table_entries,
    generate_page_dynamic_table_entries,
    load_layout,
)


class LayoutLoaderTests(unittest.TestCase):
    def test_loads_default_layout(self) -> None:
        layout = load_layout()
        self.assertEqual(layout.layout_id, "sysadmin_default")
        pages = {page.page_id for page in layout.pages}
        self.assertIn("overview", pages)
        widget_ids = {widget.widget_id for widget in layout.iter_widgets()}
        self.assertIn("cpu_load", widget_ids)
        self.assertIn("brake_front_numeric", widget_ids)

    def test_dynamic_table_generation(self) -> None:
        layout = load_layout()
        entries = generate_page_dynamic_table_entries(layout, "overview")
        params = {entry["parameter"] for entry in entries}
        self.assertIn("cpuLoadPercent", params)
        self.assertIn("pBrakeFront", params)

    def test_no_unused_bindings(self) -> None:
        layout = load_layout()
        unused = find_unused_bindings(layout)
        self.assertEqual(unused, [])

    def test_layout_metadata(self) -> None:
        layout = load_layout()
        default_page = layout.get_page()
        self.assertEqual(default_page.page_id, "overview")
        all_entries = generate_dynamic_table_entries(layout)
        page_entries = generate_page_dynamic_table_entries(layout)
        self.assertGreaterEqual(len(all_entries), len(page_entries))


if __name__ == "__main__":
    unittest.main()
