from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import Optional

from ..metadata import MetadataTable
from ..util.timing import monotonic_time_ns
from .log_format import Frame, build_header, pack_frame


class BinaryLogWriter:
    def __init__(self, metadata: MetadataTable, directory: Path, base_name: str) -> None:
        self._metadata = metadata
        self._directory = directory
        self._base_name = base_name
        self._file: Optional[object] = None
        self._frame_index = 0
        self._start_ns = monotonic_time_ns()
        self._session_id = int(self._start_ns & 0xFFFFFFFF)
        self.current_path: Optional[Path] = None

    def open(self) -> Path:
        self._directory.mkdir(parents=True, exist_ok=True)
        timestamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"{self._base_name}_{timestamp}.dlg"
        self.current_path = self._directory / filename
        header = build_header(self._metadata, self._session_id, self._start_ns)
        self._file = self.current_path.open("wb")
        self._file.write(header)
        self._file.flush()
        return self.current_path

    def write_frame(self, payload: bytes, monotonic_ns: Optional[int] = None) -> None:
        if self._file is None:
            raise RuntimeError("writer not opened")
        monotonic_ns = monotonic_ns if monotonic_ns is not None else monotonic_time_ns()
        frame = Frame(index=self._frame_index, monotonic_ns=monotonic_ns, payload=payload)
        self._file.write(pack_frame(frame))
        self._frame_index += 1

    def close(self) -> None:
        if self._file is not None:
            self._file.flush()
            self._file.close()
            self._file = None

    def __enter__(self) -> "BinaryLogWriter":
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

