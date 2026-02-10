from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

_LOG_LOCK = threading.Lock()


def _timestamp_suffix() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _archive_path(path: Path) -> Path:
    suffix = path.suffix or ""
    return path.with_name(f"{path.stem}_{_timestamp_suffix()}{suffix}")


def _prune_archives(path: Path, max_files: int) -> None:
    if max_files <= 0:
        return
    suffix = path.suffix or ""
    pattern = f"{path.stem}_*{suffix}"
    archives = sorted(path.parent.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    for stale in archives[max_files:]:
        try:
            stale.unlink()
        except Exception:
            pass


def rotate_log_file(path: Path, *, max_files: int = 10) -> Optional[Path]:
    """Move an existing log aside and keep only the latest archives."""
    if not path.exists():
        return None
    archive = _archive_path(path)
    try:
        path.replace(archive)
    except Exception:
        return None
    _prune_archives(path, max_files)
    return archive


def append_log_line(
    path: Path,
    line: str,
    *,
    max_lines: int = 1000,
    max_files: int = 10,
) -> None:
    path = path if path.is_absolute() else Path.cwd() / path
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_line = line.rstrip("\n")
    with _LOG_LOCK:
        try:
            existing = path.read_text(encoding="utf-8").splitlines()
        except Exception:
            existing = []
        existing.append(safe_line)
        if max_lines > 0 and len(existing) > max_lines:
            rotate_log_file(path, max_files=max_files)
            existing = existing[-max_lines:]
        payload = "\n".join(existing) + "\n" if existing else ""
        try:
            path.write_text(payload, encoding="utf-8")
        except Exception:
            pass


def append_log_lines(
    path: Path,
    lines: Iterable[str],
    *,
    max_lines: int = 1000,
    max_files: int = 10,
) -> None:
    for line in lines:
        append_log_line(path, line, max_lines=max_lines, max_files=max_files)
