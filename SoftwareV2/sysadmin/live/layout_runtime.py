from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from sysadmin.layouts.layout_loader import (
    LayoutModel,
    generate_page_dynamic_table_entries,
    load_layout,
)


@dataclass
class DynamicTableArtifact:
    entries: List[dict]

    def to_toml(self) -> str:
        lines: List[str] = []
        for entry in self.entries:
            lines.append("[[entries]]")
            for key, value in entry.items():
                if isinstance(value, str):
                    lines.append(f'{key} = "{value}"')
                else:
                    lines.append(f"{key} = {value}")
            lines.append("")
        return "\n".join(lines).strip() + "\n"

    def write(self, path: Path) -> None:
        path.write_text(self.to_toml(), encoding="utf-8")


class LayoutManager:
    def __init__(
        self,
        layout_id: Optional[str] = None,
        layout_file: Optional[Path] = None,
        default_page: Optional[str] = None,
    ):
        self.layout: LayoutModel = load_layout(layout_id=layout_id, layout_path=layout_file)
        self.current_page_id = default_page or self.layout.default_page or (
            self.layout.pages[0].page_id if self.layout.pages else None
        )

    def list_pages(self) -> List[str]:
        return [page.page_id for page in self.layout.pages]

    def get_page(self, page_id: Optional[str] = None):
        return self.layout.get_page(page_id or self.current_page_id)

    def set_current_page(self, page_id: str) -> None:
        if page_id not in self.list_pages():
            raise ValueError(f"Unknown page '{page_id}'")
        self.current_page_id = page_id

    def build_dynamic_table(self, page_id: Optional[str] = None) -> DynamicTableArtifact:
        entries = generate_page_dynamic_table_entries(self.layout, page_id or self.current_page_id)
        return DynamicTableArtifact(entries=entries)

    def write_dynamic_table(self, path: Path, page_id: Optional[str] = None) -> Path:
        artifact = self.build_dynamic_table(page_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        artifact.write(path)
        return path

    def describe_page(self, page_id: Optional[str] = None) -> str:
        page = self.get_page(page_id)
        lines = [f"Page: {page.page_id} ({page.title})", f"Description: {page.description}", ""]
        lines.append("Widgets:")
        for widget in page.widgets:
            lines.extend(self._describe_widget(widget, indent=2))
        return "\n".join(lines)

    def _describe_widget(self, widget, indent: int = 0) -> List[str]:
        prefix = " " * indent
        lines = [
            f"{prefix}- id={widget.widget_id} template={widget.template}"
            + (f" binding={widget.binding}" if widget.binding else "")
        ]
        for child in widget.children:
            lines.extend(self._describe_widget(child, indent=indent + 4))
        return lines
