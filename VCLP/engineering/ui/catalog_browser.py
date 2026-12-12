"""Hierarchical Catalog view. Inspired by MCU_Sim's channel_catalog.py and
channel_browser.py at 0d14dcfc6c853a9d39591bab8c0caa80c7177ff2.
"""

from dataclasses import dataclass, field
import json

from PySide6.QtCore import QAbstractItemModel, QMimeData, QModelIndex, Qt


MIME = 'application/x-vclp-catalog-uuids'
COMPATIBLE_TYPES = frozenset({'u8', 'i8', 'u16', 'i16', 'u32', 'i32', 'u64', 'i64', 'bool', 'enum32', 'f32', 'f64'})


def signal_compatible(row):
    return ('measurable' in row['capabilities'] and row['kind'] == 'signal'
            and row['type']['kind'] in COMPATIBLE_TYPES)


@dataclass(slots=True)
class _Node:
    name: str = ''
    parent: object = None
    index: int = 0
    descriptor: dict | None = None
    children: list = field(default_factory=list)
    folders: dict = field(default_factory=dict)

    def append(self, title, descriptor=None):
        result = _Node(title, self, len(self.children), descriptor)
        self.children.append(result)
        return result


class CatalogModel(QAbstractItemModel):
    fields = ('name', 'kind', 'type', 'unit', 'owner', 'source_key', 'quality')

    def __init__(self):
        super().__init__()
        self.root = _Node()
        self.nodes = {}
        self.quality = {}

    def reset(self, rows):
        root, nodes = _Node(), {}
        for row in rows:
            *parts, leaf = row['name'].split('.')
            parent = root
            for name in parts:
                if name not in parent.folders:
                    parent.folders[name] = parent.append(name)
                parent = parent.folders[name]
            nodes[row['object_id']] = parent.append(leaf, row)
        self.beginResetModel()
        self.root, self.nodes = root, nodes
        self.quality = {}
        self.endResetModel()

    def index(self, row, column, parent=QModelIndex()):
        if not self.hasIndex(row, column, parent):
            return QModelIndex()
        node = parent.internalPointer() if parent.isValid() else self.root
        return self.createIndex(row, column, node.children[row])

    def parent(self, index):
        if not index.isValid():
            return QModelIndex()
        node = index.internalPointer().parent
        return QModelIndex() if node is self.root else self.createIndex(node.index, 0, node)

    def rowCount(self, parent=QModelIndex()):
        if not parent.isValid():
            return len(self.root.children)
        return len(parent.internalPointer().children) if parent.column() == 0 else 0

    def columnCount(self, parent=QModelIndex()):
        return len(self.fields)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.fields[section].replace('_', ' ').title()
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        node = index.internalPointer()
        row = node.descriptor
        if role == Qt.ItemDataRole.UserRole:
            if row:
                return ' '.join((row['name'], *row.get('aliases', ()), row['owner'], row['source_key'], row['object_id']))
            return node.name
        if role == Qt.ItemDataRole.ToolTipRole and row:
            return f"{row['name']} · {row['object_id']}"
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        field = self.fields[index.column()]
        if field == 'name':
            return node.name
        if row is None:
            return None
        if field == 'quality':
            return self.quality.get(row['object_id'], 'Unavailable')
        if field == 'type':
            return row['type']['kind']
        return row[field]

    def descriptor(self, index):
        return index.internalPointer().descriptor if index.isValid() else None

    def by_id(self, identity):
        node = self.nodes.get(identity)
        return node.descriptor if node else None

    def index_for(self, identity, column=0):
        node = self.nodes.get(identity)
        return self.createIndex(node.index, column, node) if node else QModelIndex()

    def observe_quality(self, identity, value):
        if identity in self.nodes and self.quality.get(identity) != value:
            self.quality[identity] = value
            index = self.index_for(identity, self.fields.index('quality'))
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole])

    def flags(self, index):
        row = self.descriptor(index)
        flags = super().flags(index)
        return flags | Qt.ItemFlag.ItemIsDragEnabled if row and signal_compatible(row) else flags

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, indexes):
        selected = {}
        for index in indexes:
            row = self.descriptor(index)
            if row and signal_compatible(row):
                selected[row['object_id']] = None
        mime = QMimeData()
        if 1 <= len(selected) <= 8:
            mime.setData(MIME, json.dumps(list(selected)).encode('utf-8'))
        return mime
