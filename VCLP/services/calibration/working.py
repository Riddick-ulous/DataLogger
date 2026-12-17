"""Deployment-bound persistent Working Calibration for the local Host owner."""

import json
import re
from shutil import disk_usage

from core.datasets.revision import Dataset
from services.calibration.journal import FileJournal
from services.calibration.named import NamedDatasets
from services.calibration.recovery import recover_state
from services.mdf.native_segments import persist
from services.mdf.session_probe import _sync_directory


class WorkingCalibration(FileJournal):
    ARTIFACT_LIMIT = 256
    BYTE_LIMIT = 32 * 1024 * 1024

    def __init__(self, path, selection):
        super().__init__(path)
        self.root = path.with_name(path.name + '.state')
        self.selection = selection

    @staticmethod
    def write(path, data):
        # The owner lock excludes a writer. An orphaned temporary file never
        # armed a transaction and can be discarded on the next attempt.
        path.with_suffix('.tmp').unlink(missing_ok=True)
        persist(path, data)

    def artifact(self, digest):
        if not isinstance(digest, str) or re.fullmatch(r'[0-9a-f]{64}', digest) is None:
            raise ValueError('Invalid working Dataset identity')
        path = self.root / digest
        if not path.is_file() or path.is_symlink() or path.stat().st_size > self.BYTE_LIMIT:
            raise ValueError('Working Dataset artifact is missing or invalid')
        return Dataset.load(self.catalog, path.read_bytes(), digest)

    def save_candidate(self, dataset):
        path = self.root / dataset.identity
        if not path.exists():
            artifacts = [file for file in self.root.iterdir() if re.fullmatch(r'[0-9a-f]{64}', file.name)]
            size = len(dataset.serialized)
            if (len(artifacts) >= self.ARTIFACT_LIMIT or
                    sum(file.stat().st_size for file in artifacts) + size > self.BYTE_LIMIT or
                    disk_usage(self.root).free < size + 16 * 1024):
                raise ValueError('Working Dataset artifact admission exhausted')
            self.write(path, dataset.serialized)
        self.artifact(dataset.identity)

    def startup(self, manifest, catalog, bundle, configuration):
        self.catalog = catalog
        binding = {'deployment': manifest.identity, 'catalog': catalog.sha256}
        context = self.root / 'context.json'
        if context.is_symlink() or self.path.is_symlink():
            raise ValueError('Invalid Working Calibration storage')
        if context.exists():
            if context.stat().st_size > 512:
                raise ValueError('Invalid Working Calibration deployment anchor')
            if not self.path.is_file():
                raise RuntimeError('Working Calibration IN_DOUBT; deployment audit is missing')
            if self.path.stat().st_size > self.BYTE_LIMIT:
                raise ValueError('Working Calibration audit exceeds its admitted size')
            saved = json.loads(context.read_bytes())
            if not isinstance(saved, dict) or set(saved) != {*binding, 'initial'} or any(
                    saved[key] != value for key, value in binding.items()):
                raise ValueError('Working Calibration belongs to a different Catalog or deployment')
            initial = self.artifact(saved['initial'])
            transactions, revision, committed = recover_state(self.path, initial.identity)
            if any(state == 'IN_DOUBT' for _, _, state in transactions.values()):
                raise RuntimeError('Working Calibration IN_DOUBT; authoritative recovery required')
            self.history = {digest: self.artifact(digest) for digest in committed}
            active = self.history[revision]
        else:
            if self.path.exists() and self.path.stat().st_size:
                raise RuntimeError('Working Calibration IN_DOUBT; legacy audit has no deployment anchor')
            self.root.mkdir(exist_ok=True)
            _sync_directory(self.root.parent)
            initial_name = self.selection or configuration.get('operation', {}).get('initial_dataset')
            active = self.selected(bundle, initial_name)
            self.save_candidate(active)
            self.history = {active.identity: active}
            self.write(self.path, b'')
            self.write(context, json.dumps(binding | {'initial': active.identity}).encode())
        if self.selection is not None and active.identity != self.selected(bundle, self.selection).identity:
            raise ValueError('Startup Dataset differs from the verified Working Calibration')
        return active

    def selected(self, bundle, name):
        if name in (None, 'bundle'):
            return bundle
        return NamedDatasets(self.path.parent / 'datasets', self.catalog).load(name, {})
