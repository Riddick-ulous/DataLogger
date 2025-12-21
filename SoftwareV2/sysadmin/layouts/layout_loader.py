from __future__ import annotations

from dataclasses import dataclass, field
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import simple_toml  # type: ignore

LAYOUTS_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = LAYOUTS_DIR / "templates"
LAYOUTS_MANIFEST = LAYOUTS_DIR / "layout_manager.toml"


@dataclass
class TemplateSpec:
    template_id: str
    version: int
    widget_type: str
    allows_children: bool
    defaults: Dict[str, Any] = field(default_factory=dict)


@dataclass
class BindingSpec:
    binding_id: str
    parameter: str
    stream: str
    rate_hz: Optional[float]
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class WidgetSpec:
    widget_id: str
    template: str
    template_version: int
    binding: Optional[str]
    position: Dict[str, Any] = field(default_factory=dict)
    config: Dict[str, Any] = field(default_factory=dict)
    children: List["WidgetSpec"] = field(default_factory=list)
    template_ref: Optional[TemplateSpec] = None

    def walk(self) -> Iterator["WidgetSpec"]:
        yield self
        for child in self.children:
            yield from child.walk()


@dataclass
class PageSpec:
    page_id: str
    title: str
    description: str
    widgets: List[WidgetSpec] = field(default_factory=list)
    source_file: Optional[Path] = None
    bindings: Dict[str, BindingSpec] = field(default_factory=dict)


@dataclass
class LayoutModel:
    layout_id: str
    layout_version: int
    title: str
    default_page: Optional[str]
    metadata: Dict[str, Any]
    bindings: Dict[str, BindingSpec]
    pages: List[PageSpec]
    layout_root: Path
    layout_file: Path

    def iter_widgets(self) -> Iterator[WidgetSpec]:
        for page in self.pages:
            for widget in page.widgets:
                yield from widget.walk()

    def iter_binding_specs(self) -> Iterator[BindingSpec]:
        seen: set[str] = set()
        for page in self.pages:
            for binding_id, spec in page.bindings.items():
                if binding_id not in seen:
                    seen.add(binding_id)
                    yield spec

    def get_page(self, page_id: Optional[str] = None) -> PageSpec:
        target_id = page_id or self.default_page
        if target_id:
            for page in self.pages:
                if page.page_id == target_id:
                    return page
        if self.pages:
            return self.pages[0]
        raise ValueError("Layout has no pages defined.")

    def iter_page_widgets(self, page_id: Optional[str] = None) -> Iterator[WidgetSpec]:
        page = self.get_page(page_id)
        for widget in page.widgets:
            yield from widget.walk()

    def resolve_binding(self, binding_id: str, page_id: Optional[str] = None) -> Optional[BindingSpec]:
        if page_id:
            page = next((p for p in self.pages if p.page_id == page_id), None)
            if page and binding_id in page.bindings:
                return page.bindings[binding_id]
        for page in self.pages:
            if binding_id in page.bindings:
                return page.bindings[binding_id]
        return self.bindings.get(binding_id)

    def iter_binding_specs(self) -> Iterator[BindingSpec]:
        seen: set[str] = set()
        for widget in self.iter_widgets():
            if widget.binding and widget.binding in self.bindings and widget.binding not in seen:
                seen.add(widget.binding)
                yield self.bindings[widget.binding]


def _load_templates(templates_dir: Path) -> Dict[Tuple[str, int], TemplateSpec]:
    templates: Dict[Tuple[str, int], TemplateSpec] = {}
    for path in sorted(templates_dir.glob("*.toml")):
        data = simple_toml.load(path)
        template_id = data.get("template_id")
        version = int(data.get("template_version", 1))
        widget_type = data.get("widget_type", "generic")
        allows_children = bool(data.get("allows_children", False))
        defaults = data.get("defaults", {})
        if not template_id:
            raise ValueError(f"Template {path} is missing template_id")
        key = (template_id, version)
        templates[key] = TemplateSpec(
            template_id=template_id,
            version=version,
            widget_type=widget_type,
            allows_children=allows_children,
            defaults=defaults,
        )
    return templates


def _parse_bindings(raw_bindings: Dict[str, dict]) -> Dict[str, BindingSpec]:
    bindings: Dict[str, BindingSpec] = {}
    for binding_id, cfg in raw_bindings.items():
        parameter = cfg.get("parameter")
        if not parameter:
            raise ValueError(f"Binding '{binding_id}' is missing the 'parameter' field.")
        stream = cfg.get("stream", "telemetry")
        rate = cfg.get("rate_hz")
        rate_value = float(rate) if rate is not None else None
        metadata = {k: v for k, v in cfg.items() if k not in {"parameter", "stream", "rate_hz"}}
        bindings[binding_id] = BindingSpec(
            binding_id=binding_id,
            parameter=parameter,
            stream=stream,
            rate_hz=rate_value,
            metadata=metadata,
        )
    return bindings


def _parse_widget(entry: dict, templates: Dict[Tuple[str, int], TemplateSpec]) -> WidgetSpec:
    widget_id = entry.get("id") or entry.get("widget_id")
    if not widget_id:
        raise ValueError("Widget entry is missing 'id'.")
    template_name = entry.get("template")
    version = int(entry.get("template_version", 1))
    template_key = (template_name, version)
    template_ref = templates.get(template_key)
    if template_ref is None:
        raise ValueError(f"Unknown template '{template_name}' (version {version}) for widget '{widget_id}'.")
    binding = entry.get("binding")
    position = entry.get("position", {})
    known_fields = {"id", "widget_id", "template", "template_version", "binding", "position", "children"}
    config = {k: v for k, v in entry.items() if k not in known_fields}
    children_data = entry.get("children", [])
    if children_data and not template_ref.allows_children:
        raise ValueError(f"Widget '{widget_id}' ({template_name}) does not allow children.")
    children = [_parse_widget(child, templates) for child in children_data]
    return WidgetSpec(
        widget_id=widget_id,
        template=template_name,
        template_version=version,
        binding=binding,
        position=position,
        config=config,
        children=children,
        template_ref=template_ref,
    )


def _parse_pages_from_source(
    page_file: Path,
    templates: Dict[Tuple[str, int], TemplateSpec],
    *,
    explicit_id: Optional[str] = None,
) -> List[PageSpec]:
    data = simple_toml.load(page_file)
    entries: List[dict] = []
    if "pages" in data:
        raw_pages = data.get("pages", [])
        if isinstance(raw_pages, list):
            entries.extend(raw_pages)
        else:
            entries.append(raw_pages)
    if "page" in data:
        entries.append(data["page"])
    if not entries:
        return []
    pages: List[PageSpec] = []
    page_bindings = _parse_bindings(data.get("bindings", {}))
    for entry in entries:
        page_id = entry.get("id") or entry.get("page_id") or page_file.stem
        if explicit_id:
            page_id = explicit_id
        title = entry.get("title", page_id)
        description = entry.get("description", "")
        widgets_data = entry.get("widgets", [])
        widgets = [_parse_widget(widget_entry, templates) for widget_entry in widgets_data]
        pages.append(
            PageSpec(
                page_id=page_id,
                title=title,
                description=description,
                widgets=widgets,
                source_file=page_file,
                bindings=page_bindings,
            )
        )
    return pages


def _discover_layouts() -> Dict[str, Dict[str, Dict[str, Path]]]:
    result: Dict[str, Dict[str, Dict[str, Path]]] = {}
    if LAYOUTS_MANIFEST.exists():
        raw_manifest = simple_toml.load(LAYOUTS_MANIFEST)
        for entry in raw_manifest.get("layouts", []):
            layout_id = entry.get("id")
            rel_path = entry.get("path")
            pages = entry.get("pages", [])
            if layout_id and rel_path:
                layout_file = (LAYOUTS_DIR / rel_path).resolve()
                page_map: Dict[str, Path] = {}
                for page_entry in pages:
                    page_id = page_entry.get("id")
                    page_path = page_entry.get("path")
                    if page_id and page_path:
                        page_map[page_id] = (LAYOUTS_DIR / page_path).resolve()
                result[layout_id] = {"layout": {"file": layout_file}, "pages": page_map}
    else:
        for candidate in LAYOUTS_DIR.glob("*.toml"):
            result[candidate.stem] = {"layout": {"file": candidate}, "pages": {}}
        for folder in LAYOUTS_DIR.iterdir():
            if folder.is_dir():
                definition = folder / "layout.toml"
                if definition.exists():
                    page_map = (
                        {page.stem: page for page in (folder / "pages").glob("*.toml")} if (folder / "pages").exists() else {}
                    )
                    result[folder.name] = {"layout": {"file": definition}, "pages": page_map}
    return result


def resolve_layout_definition(layout_id: Optional[str]) -> Tuple[Path, Dict[str, Path]]:
    layouts = _discover_layouts()
    if layout_id:
        target = layouts.get(layout_id)
        if not target:
            raise FileNotFoundError(f"Layout '{layout_id}' not defined in {LAYOUTS_MANIFEST}.")
        return target["layout"]["file"], target["pages"]
    if not layouts:
        raise FileNotFoundError("No layouts found.")
    first = next(iter(layouts.values()))
    return first["layout"]["file"], first["pages"]


def load_layout(
    layout_id: Optional[str] = None,
    *,
    layout_path: Optional[Path] = None,
    templates_dir: Optional[Path] = None,
) -> LayoutModel:
    page_manifest: Dict[str, Path] = {}
    if layout_path:
        layout_file = layout_path
    else:
        layout_file, page_manifest = resolve_layout_definition(layout_id)
    if not layout_file.exists():
        raise FileNotFoundError(f"Layout file not found: {layout_file}")
    raw_layout = simple_toml.load(layout_file)
    templates = _load_templates(templates_dir or TEMPLATES_DIR)

    layout_id = raw_layout.get("layout_id", layout_file.stem)
    layout_version = int(raw_layout.get("layout_version", 1))
    title = raw_layout.get("title", layout_id)
    default_page = raw_layout.get("default_page")
    metadata = raw_layout.get("metadata", {})

    bindings = _parse_bindings(raw_layout.get("bindings", {}))
    pages: List[PageSpec] = []
    explicit_section = raw_layout.get("pages")
    explicit_pages = explicit_section.get("ids") if isinstance(explicit_section, dict) else None
    if explicit_pages:
        for page_id in explicit_pages:
            page_path = layout_file.parent / "pages" / f"{page_id}.toml"
            if page_path.exists():
                pages.extend(_parse_pages_from_source(page_path, templates, explicit_id=page_id))
            else:
                raise FileNotFoundError(f"Declared page '{page_id}' not found under {page_path.parent}.")
    elif isinstance(explicit_section, list):
        pages.extend(_parse_pages_from_source(layout_file, templates))
    elif explicit_section:
        raise ValueError("Invalid [pages] section: expected list or table with ids.")
    pages_dir = layout_file.parent / "pages"
    if page_manifest:
        for page_id, page_path in page_manifest.items():
            if not page_path.exists():
                raise FileNotFoundError(f"Manifest references missing page '{page_id}' at {page_path}.")
            pages.extend(_parse_pages_from_source(page_path, templates, explicit_id=page_id))
    elif pages_dir.exists():
        for path in sorted(pages_dir.glob("*.toml")):
            pages.extend(_parse_pages_from_source(path, templates))

    for page in pages:
        for binding_id, spec in page.bindings.items():
            existing = bindings.get(binding_id)
            if existing and existing != spec:
                raise ValueError(
                    f"Binding '{binding_id}' defined in {page.source_file} conflicts with layout-level definition."
                )
            bindings.setdefault(binding_id, spec)

    layout = LayoutModel(
        layout_id=layout_id,
        layout_version=layout_version,
        title=title,
        default_page=default_page,
        metadata=metadata,
        bindings=bindings,
        pages=pages,
        layout_root=layout_file.parent,
        layout_file=layout_file,
    )

    for page in layout.pages:
        for widget in page.widgets:
            if widget.binding and not layout.resolve_binding(widget.binding, page.page_id):
                raise ValueError(
                    f"Widget '{widget.widget_id}' on page '{page.page_id}' references unknown binding '{widget.binding}'."
                )
    return layout


def generate_dynamic_table_entries(layout: LayoutModel) -> List[dict]:
    entries: List[dict] = []
    seen: set[str] = set()
    for widget in layout.iter_widgets():
        binding_id = widget.binding
        if not binding_id or binding_id in seen:
            continue
        binding = layout.resolve_binding(binding_id, None)
        if not binding:
            continue
        entry = {
            "parameter": binding.parameter,
            "stream": binding.stream,
            **binding.metadata,
        }
        if binding.rate_hz is not None:
            entry["rate_hz"] = binding.rate_hz
        entries.append(entry)
        seen.add(binding_id)
    return entries


def find_unused_bindings(layout: LayoutModel) -> List[str]:
    used = {widget.binding for widget in layout.iter_widgets() if widget.binding}
    return [binding_id for binding_id in layout.bindings.keys() if binding_id not in used]


def generate_page_dynamic_table_entries(layout: LayoutModel, page_id: Optional[str] = None) -> List[dict]:
    entries: List[dict] = []
    seen: set[str] = set()
    page = layout.get_page(page_id)
    for widget in layout.iter_page_widgets(page.page_id):
        binding_id = widget.binding
        if not binding_id or binding_id in seen:
            continue
        binding = layout.resolve_binding(binding_id, page.page_id)
        if not binding:
            continue
        entry = {
            "parameter": binding.parameter,
            "stream": binding.stream,
            **binding.metadata,
        }
        if binding.rate_hz is not None:
            entry["rate_hz"] = binding.rate_hz
        entries.append(entry)
        seen.add(binding_id)
    return entries
