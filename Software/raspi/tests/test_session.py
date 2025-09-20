from pathlib import Path

from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.session import LoggingSession, SessionSettings
from datalogger.transport import MockSpiBackend


def test_session_roundtrip(tmp_path: Path) -> None:
    backend = MockSpiBackend(response=b"\xAA\xBB\xCC\xDD")
    settings = SessionSettings(
        log_directory=tmp_path / "logs",
        metadata_export=tmp_path / "meta.json",
        spi_backend=backend,
    )
    session = LoggingSession(settings)
    config = LogConfiguration(
        base_name="demo",
        channels=[ChannelDefinition(1, "demo", 100, 4, 1.0, 0.0)],
    )
    session.prepare(config)
    session.start()
    session.pump_once(4)
    status = session.inspect_status()
    assert status.frames_written == 1
    assert status.current_logfile is not None
    session.stop()
