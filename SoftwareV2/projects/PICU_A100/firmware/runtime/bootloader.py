from __future__ import annotations

import hashlib
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Optional


class Bootloader:
    """Prototype bootloader that stages and applies runtime zip packages."""

    def __init__(self, device_root: Path):
        self.device_root = device_root
        self.runtime_dir = device_root / "runtime"
        self.state_dir = device_root / "state"
        self.staging_dir = self.state_dir / "bootloader"
        self.log_path = self.staging_dir / "bootloader.log"
        self.staging_dir.mkdir(parents=True, exist_ok=True)

    def _log(self, message: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as fp:
            fp.write(message + "\n")

    def verify_hash(self, payload: Path, expected_sha256: str) -> None:
        digest = hashlib.sha256()
        with payload.open("rb") as fp:
            for chunk in iter(lambda: fp.read(65536), b""):
                digest.update(chunk)
        actual = digest.hexdigest()
        if actual.lower() != expected_sha256.lower():
            raise ValueError(f"hash mismatch: expected {expected_sha256}, got {actual}")

    def stage_package(self, payload: Path, expected_sha256: str, label: Optional[str] = None) -> Path:
        """Copy an incoming package into the staging directory after verifying its hash."""
        self.verify_hash(payload, expected_sha256)
        label = label or payload.name
        staged = self.staging_dir / label
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(payload, staged)
        self._log(f"Staged {label} ({staged.stat().st_size} bytes)")
        return staged

    def apply_runtime_package(self, package_path: Path, destination: Optional[Path] = None) -> None:
        """Extract a staged runtime package into the runtime directory."""
        destination = destination or self.runtime_dir
        destination.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="bootloader_extract_") as tmpdir:
            with zipfile.ZipFile(package_path, "r") as archive:
                archive.extractall(tmpdir)
            self._log(f"Applying {package_path.name} to {destination}")
            self._clean_destination(destination)
            extracted_root = Path(tmpdir)
            for item in extracted_root.iterdir():
                target = destination / item.name
                if item.is_dir():
                    shutil.copytree(item, target)
                else:
                    shutil.copy2(item, target)
        self._log(f"Runtime updated from {package_path.name}")
        try:
            package_path.unlink()
        except FileNotFoundError:
            pass

    def _clean_destination(self, destination: Path) -> None:
        for child in destination.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
