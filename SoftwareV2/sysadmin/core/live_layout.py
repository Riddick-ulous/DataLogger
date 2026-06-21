from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Optional
import sys

from sysadmin.core.channel_catalog import ChannelCatalog, load_channel_catalog

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_ROOT = REPO_ROOT / "sysadmin" / "scripts"
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.append(str(SCRIPTS_ROOT))

import simple_toml  # type: ignore

WIDGET_TYPES = {"numeric", "gauge", "graph", "table", "control"}


@dataclass
class LayoutPage:
    id: str = "main"
    title: str = "Main"


@dataclass
class LayoutWidget:
    id: str
    page: str
    channel_id: str
    widget_type: str = "numeric"
    title: str = ""
    x: int = 0
    y: int = 0
    w: int = 2
    h: int = 1
    unit: str = ""
    properties: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = {
            "id": self.id,
            "page": self.page,
            "channel_id": self.channel_id,
            "widget_type": self.widget_type,
            "title": self.title,
            "x": self.x,
            "y": self.y,
            "w": self.w,
            "h": self.h,
            "unit": self.unit,
        }
        data.update(self.properties)
        return data


@dataclass
class LiveLayout:
    name: str = "Project Live"
    refresh_hz: float = 10.0
    grid_columns: int = 12
    pages: list[LayoutPage] = field(default_factory=lambda: [LayoutPage()])
    widgets: list[LayoutWidget] = field(default_factory=list)

    def page_ids(self) -> set[str]:
        return {page.id for page in self.pages}


def layout_path(project_root: Path) -> Path:
    return project_root.resolve() / "artefacts" / "live_layout.toml"


def load_layout(project_root: Path) -> LiveLayout:
    path = layout_path(project_root)
    if not path.exists():
        return create_default_layout(project_root, load_channel_catalog(project_root))
    data = simple_toml.load(path)
    layout_data = data.get("layout") or {}
    pages = [
        LayoutPage(id=str(page.get("id", "main")), title=str(page.get("title", page.get("id", "Main"))))
        for page in data.get("pages", []) or []
        if isinstance(page, Mapping)
    ]
    if not pages:
        pages = [LayoutPage()]
    widgets: list[LayoutWidget] = []
    for entry in data.get("widgets", []) or []:
        if not isinstance(entry, Mapping):
            continue
        widget_type = str(entry.get("widget_type", "numeric"))
        properties = {
            str(key): value
            for key, value in entry.items()
            if key not in {"id", "page", "channel_id", "widget_type", "title", "x", "y", "w", "h", "unit"}
        }
        widgets.append(
            LayoutWidget(
                id=str(entry.get("id", "")) or _new_widget_id(widgets),
                page=str(entry.get("page", pages[0].id)),
                channel_id=str(entry.get("channel_id", "")),
                widget_type=widget_type,
                title=str(entry.get("title", "")),
                x=int(entry.get("x", 0) or 0),
                y=int(entry.get("y", 0) or 0),
                w=max(1, int(entry.get("w", 2) or 2)),
                h=max(1, int(entry.get("h", 1) or 1)),
                unit=str(entry.get("unit", "")),
                properties=properties,
            )
        )
    return LiveLayout(
        name=str(layout_data.get("name", "Project Live")),
        refresh_hz=float(layout_data.get("refresh_hz", 10) or 10),
        grid_columns=max(1, int(layout_data.get("grid_columns", 12) or 12)),
        pages=pages,
        widgets=widgets,
    )


def save_layout(project_root: Path, layout: LiveLayout) -> Path:
    path = layout_path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_layout(layout), encoding="utf-8")
    return path


def create_default_layout(project_root: Path, channel_catalog: Optional[ChannelCatalog] = None) -> LiveLayout:
    name = project_root.resolve().name
    return LiveLayout(name=f"{name} Live", pages=[LayoutPage(id="main", title="Main")], widgets=[])


def add_widget(layout: LiveLayout, channel_id: str, widget_type: Optional[str] = None, *, title: str = "", unit: str = "") -> LayoutWidget:
    page = layout.pages[0].id if layout.pages else "main"
    widget_id = _new_widget_id(layout.widgets)
    x, y = _next_position(layout)
    widget = LayoutWidget(
        id=widget_id,
        page=page,
        channel_id=channel_id,
        widget_type=widget_type or "numeric",
        title=title,
        x=x,
        y=y,
        w=2,
        h=1,
        unit=unit,
    )
    layout.widgets.append(widget)
    return widget


def remove_widget(layout: LiveLayout, widget_id: str) -> bool:
    before = len(layout.widgets)
    layout.widgets = [widget for widget in layout.widgets if widget.id != widget_id]
    return len(layout.widgets) != before


def move_widget(layout: LiveLayout, widget_id: str, x: int, y: int, w: int, h: int) -> LayoutWidget:
    widget = _find_widget(layout, widget_id)
    widget.x = max(0, int(x))
    widget.y = max(0, int(y))
    widget.w = max(1, int(w))
    widget.h = max(1, int(h))
    return widget


def update_widget_type(layout: LiveLayout, widget_id: str, widget_type: str) -> LayoutWidget:
    if widget_type not in WIDGET_TYPES:
        raise ValueError(f"Unknown widget type: {widget_type}")
    widget = _find_widget(layout, widget_id)
    widget.widget_type = widget_type
    return widget


def update_widget_properties(layout: LiveLayout, widget_id: str, **properties: Any) -> LayoutWidget:
    widget = _find_widget(layout, widget_id)
    for key, value in properties.items():
        if key == "title":
            widget.title = str(value)
        elif key == "unit":
            widget.unit = str(value)
        elif key in {"x", "y", "w", "h"}:
            setattr(widget, key, int(value))
        elif value is not None:
            widget.properties[str(key)] = value
    return widget


def validate_layout(layout: LiveLayout, channel_catalog: ChannelCatalog) -> dict[str, list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    channel_map = channel_catalog.by_id()
    seen_ids: set[str] = set()
    page_ids = layout.page_ids()
    for widget in layout.widgets:
        if widget.id in seen_ids:
            errors.append(f"duplicate widget id: {widget.id}")
        seen_ids.add(widget.id)
        if widget.page not in page_ids:
            warnings.append(f"widget {widget.id} references unknown page {widget.page}")
        channel = channel_map.get(widget.channel_id)
        if channel is None:
            warnings.append(f"widget {widget.id} references unknown channel {widget.channel_id}")
        elif widget.widget_type == "control" and not channel.writable:
            warnings.append(f"widget {widget.id} is a control for a non-writable channel")
        if widget.widget_type not in WIDGET_TYPES:
            errors.append(f"widget {widget.id} uses unknown widget type {widget.widget_type}")
    return {"errors": errors, "warnings": warnings + list(channel_catalog.warnings)}


def dump_layout(layout: LiveLayout) -> str:
    lines = [
        "[layout]\n",
        "schema_version = 1\n",
        f"name = {_toml_value(layout.name)}\n",
        f"refresh_hz = {_toml_value(layout.refresh_hz)}\n",
        f"grid_columns = {_toml_value(layout.grid_columns)}\n\n",
    ]
    for page in layout.pages:
        lines.append("[[pages]]\n")
        lines.append(f"id = {_toml_value(page.id)}\n")
        lines.append(f"title = {_toml_value(page.title)}\n\n")
    for widget in layout.widgets:
        lines.append("[[widgets]]\n")
        for key, value in widget.to_dict().items():
            if value is None:
                continue
            lines.append(f"{key} = {_toml_value(value)}\n")
        lines.append("\n")
    return "".join(lines)


def _find_widget(layout: LiveLayout, widget_id: str) -> LayoutWidget:
    for widget in layout.widgets:
        if widget.id == widget_id:
            return widget
    raise KeyError(f"Widget not found: {widget_id}")


def _new_widget_id(widgets: list[LayoutWidget]) -> str:
    used = {widget.id for widget in widgets}
    index = len(widgets) + 1
    while f"w_{index}" in used:
        index += 1
    return f"w_{index}"


def _next_position(layout: LiveLayout) -> tuple[int, int]:
    index = len(layout.widgets)
    columns = max(1, layout.grid_columns // 2)
    return (index % columns) * 2, index // columns


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{key} = {_toml_value(item)}" for key, item in value.items()) + " }"
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'

