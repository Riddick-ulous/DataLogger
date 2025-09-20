from pathlib import Path

from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.metadata import MetadataTable
from datalogger.storage.log_writer import BinaryLogWriter


def build_metadata() -> MetadataTable:
    config = LogConfiguration(
        base_name="demo",
        channels=[
            ChannelDefinition(1, "a", 100, 4, 1.0, 0.0),
        ],
    )
    return MetadataTable.from_log_configuration(config)


def test_writer_creates_file(tmp_path: Path) -> None:
    metadata = build_metadata()
    writer = BinaryLogWriter(metadata, tmp_path, "demo")
    path = writer.open()
    writer.write_frame(b"\x01\x02\x03\x04")
    writer.close()
    assert path.exists()
    assert path.stat().st_size > 0
