"""Migrate schema-1 MCU_Sim Live layouts with an explicit Catalog UUID map.

Adapted from SoftwareV2/sysadmin/core/live_layout.py at
0d14dcfc6c853a9d39591bab8c0caa80c7177ff2.
"""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path
import tomllib
from uuid import NAMESPACE_URL, uuid5

from engineering.ui.workspace import DisplayConfig, MAX_DISPLAYS, MAX_FILE, catalog_id, name_value


@dataclass(frozen=True, slots=True)
class LegacyDisplay:
    page: str
    x: int
    y: int
    unit: str
    config: DisplayConfig


def read_layout_file(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise ValueError('Legacy workspace exceeds the file budget')
    return raw.decode('utf-8-sig')


def migrate_live_layout(text, mapping):
    if not isinstance(mapping, dict) or any(not isinstance(key, str) or not key or catalog_id(value) != value
                                            for key, value in mapping.items()):
        raise ValueError('The binding map must map legacy channel IDs to exact Catalog UUIDs')
    data = tomllib.loads(text)
    layout = data.get('layout', {})
    version = layout.get('schema_version') if isinstance(layout, dict) else None
    if type(version) is not int or version != 1:
        raise ValueError('Expected MCU_Sim schema-1 live_layout.toml')
    name = name_value(layout.get('name', 'Imported Live layout'))
    refresh = layout.get('refresh_hz', 10)
    columns = layout.get('grid_columns', 12)
    if type(refresh) not in (int, float) or not isfinite(refresh) or not .1 <= refresh <= 1000:
        raise ValueError('Legacy refresh rate must be in the range 0.1–1000 Hz')
    if type(columns) is not int or not 1 <= columns <= 64:
        raise ValueError('Invalid legacy grid width')
    pages = data.get('pages', [{'id': 'main'}])
    widgets = data.get('widgets', [])
    if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_DISPLAYS or not isinstance(widgets, list) or len(widgets) > MAX_DISPLAYS:
        raise ValueError('Invalid legacy page or display count')
    page_order = {}
    for index, page in enumerate(pages):
        if not isinstance(page, dict):
            raise ValueError('Invalid legacy page definition')
        page_id = name_value(page.get('id'))
        if page_id in page_order:
            raise ValueError(f'Duplicate legacy page {page_id}')
        page_order[page_id] = index
    displays = []
    seen = set()
    kinds = {'numeric': 'Numeric', 'gauge': 'Gauge', 'graph': 'Graph', 'table': 'Table', 'status': 'Status'}
    for widget in widgets:
        if not isinstance(widget, dict):
            raise ValueError('Invalid legacy display definition')
        key = name_value(widget.get('id'))
        page = name_value(widget.get('page', pages[0]['id']))
        if key in seen or page not in page_order:
            raise ValueError(f'Duplicate display or unknown page for legacy display {key}')
        seen.add(key)
        widget_type = widget.get('widget_type', 'numeric')
        if not isinstance(widget_type, str) or widget_type not in kinds:
            raise ValueError(f'Legacy display {key} has unsupported type {widget_type!r}')
        channel = widget.get('channel_id')
        if not isinstance(channel, str) or channel not in mapping:
            raise ValueError(f'No explicit Catalog UUID mapping for legacy channel {channel!r}')
        x, y, w, h = (widget.get(field, default) for field, default in zip('xywh', (0, 0, 2, 1)))
        if any(type(value) is not int for value in (x, y, w, h)) or not (
                0 <= x < x + w <= columns and 0 <= y < y + h <= 1024):
            raise ValueError(f'Display {key} is outside the legacy grid')
        unit = widget.get('unit', '')
        if not isinstance(unit, str):
            raise ValueError(f'Invalid legacy unit for display {key}')
        title = name_value(widget.get('title') or key)
        identity = str(uuid5(NAMESPACE_URL, f'vclp:mcusim:{name}:{key}'))
        config = DisplayConfig(identity, kinds[widget_type], title, (mapping[channel],), round(1000 / refresh),
                               widget.get('min', 0) if widget_type == 'gauge' else 0,
                               widget.get('max', 100) if widget_type == 'gauge' else 100)
        displays.append(LegacyDisplay(page, x, y, unit, config))
    return name, sorted(displays, key=lambda item: (page_order[item.page], item.y, item.x))
