"""Immutable named references to Catalog-verified calibration datasets."""
import json
import re

from core.datasets.revision import Dataset
from services.mdf.native_segments import persist


class NamedDatasets:
    def __init__(self, root, catalog):
        self.root, self.catalog = root, catalog

    def names(self):
        return {path.stem: json.loads(path.read_bytes())['revision']
                for path in sorted(self.root.glob('*.json'))}

    def freeze(self, name, revision):
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,48}', name):
            raise ValueError('Invalid dataset name')
        self.root.mkdir(parents=True, exist_ok=True)
        reference = self.root / f'{name}.json'
        if reference.exists() or len(self.names()) >= 128:
            raise ValueError('Dataset name already used or namespace full')
        artifact = self.root / revision.identity
        if not artifact.exists():
            persist(artifact, revision.serialized)
        Dataset.load(self.catalog, artifact.read_bytes(), revision.identity)
        persist(reference, json.dumps({'revision': revision.identity}).encode())

    def load(self, name, live):
        if not isinstance(name, str):
            raise ValueError('Dataset name or revision required')
        if name in live:
            return live[name]
        digest = self.names().get(name)
        if not isinstance(digest, str) or not re.fullmatch(r'[a-f0-9]{64}', digest):
            raise ValueError('Unknown dataset name or revision')
        return Dataset.load(self.catalog, (self.root / digest).read_bytes(), digest)
