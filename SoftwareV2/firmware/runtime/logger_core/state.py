from __future__ import annotations

from pathlib import Path


def next_log_counter(path: Path) -> int:
    """Increment and persist the global log counter."""
    counter = 0
    if path.exists():
        counter = int(path.read_text(encoding="utf-8").strip() or 0)
    counter += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(counter), encoding="utf-8")
    return counter


def update_laplist(logfile: Path, laplist: Path, log_counter: int) -> None:
    """Append an entry to the laplist file under the device root."""
    laplist.parent.mkdir(parents=True, exist_ok=True)
    line = (
        "[[logs]]\n"
        f"path = \"{logfile.as_posix()}\"\n"
        f"log_counter = {log_counter}\n"
        f"size_bytes = {logfile.stat().st_size}\n\n"
    )
    with laplist.open("a", encoding="utf-8") as fp:
        fp.write(line)
