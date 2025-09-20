from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .config import LogConfiguration
from .metadata import MetadataTable
from .storage.log_writer import BinaryLogWriter
from .transport import MockSpiBackend, SpiBridge, SpiBackend, SpiSettings



@dataclass
class SessionSettings:
    log_directory: Path = Path("logs")
    base_name: str = "session"
    metadata_export: Path = Path("project_variables.json")
    spi_settings: SpiSettings = field(default_factory=SpiSettings)
    spi_backend: Optional[SpiBackend] = None


@dataclass
class SessionStatus:
    frames_written: int
    current_logfile: Optional[Path]

    def format_human(self) -> str:
        target = self.current_logfile or Path("<none>")
        return f"frames: {self.frames_written} | file: {target}"


class LoggingSession:
    def __init__(self, settings: SessionSettings | None = None) -> None:
        self.settings = settings or SessionSettings()
        backend = self.settings.spi_backend
        self.transport = SpiBridge(self.settings.spi_settings, backend=backend)
        self.metadata: Optional[MetadataTable] = None
        self.writer: Optional[BinaryLogWriter] = None
        self.current_logfile: Optional[Path] = None
        self._frames_written = 0
        self._prepared = False

    def prepare(self, config: LogConfiguration) -> None:
        self.metadata = MetadataTable.from_log_configuration(config)
        self._export_metadata(self.metadata)
        self.writer = BinaryLogWriter(self.metadata, self.settings.log_directory, self.settings.base_name)
        self._prepared = True

    def _export_metadata(self, metadata: MetadataTable) -> None:
        payload = metadata.to_json_dict()
        path = self.settings.metadata_export
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2))

    def start(self) -> None:
        if not self._prepared:
            raise RuntimeError("session not prepared")
        self.transport.open()
        if self.writer is None:
            raise RuntimeError("writer not available")
        self.current_logfile = self.writer.open()
        self.transport.send_command(0x02)

    def pump_once(self, request_bytes: int) -> None:
        if self.writer is None:
            raise RuntimeError("writer not opened")
        payload = self.transport.read_block(request_bytes)
        if payload:
            self.writer.write_frame(payload)
            self._frames_written += 1

    def stop(self) -> None:
        try:
            self.transport.send_command(0x03)
        except RuntimeError:
            pass
        if self.writer is not None:
            self.writer.close()
        self.transport.close()
        self._prepared = False

    def inspect_status(self) -> SessionStatus:
        return SessionStatus(frames_written=self._frames_written, current_logfile=self.current_logfile)


