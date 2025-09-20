from __future__ import annotations

from pathlib import Path

import pytest

from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.session import LoggingSession, SessionSettings
from datalogger.transport import MockSpiBackend


TEST_CONFIG = LogConfiguration(
    base_name="demo",
    channels=[ChannelDefinition(1, "demo", 100, 4, 1.0, 0.0, device="pi")],
)


def _make_session(tmp_path: Path, response: bytes = b"\xAA\xBB\xCC\xDD") -> LoggingSession:
    backend = MockSpiBackend(response=response)
    settings = SessionSettings(
        log_directory=tmp_path / "logs",
        metadata_export=tmp_path / "meta.json",
        spi_backend=backend,
    )
    return LoggingSession(settings)


def test_session_roundtrip(tmp_path: Path) -> None:
    session = _make_session(tmp_path)
    session.prepare(TEST_CONFIG)
    session.start()
    session.pump_once(4)
    status = session.inspect_status()
    assert status.frames_written == 1
    assert status.current_logfile is not None
    session.stop()


def test_session_requires_prepare(tmp_path: Path) -> None:
    session = _make_session(tmp_path)
    with pytest.raises(RuntimeError):
        session.start()


def test_session_multiple_pumps_and_repeated_stop(tmp_path: Path) -> None:
    session = _make_session(tmp_path, response=b"\x01\x02")
    session.prepare(TEST_CONFIG)
    session.start()
    for _ in range(5):
        session.pump_once(2)
    status = session.inspect_status()
    assert status.frames_written == 5
    session.stop()
    # calling stop again should be a no-op
    session.stop()


def test_session_prepare_multiple_times(tmp_path: Path) -> None:
    session = _make_session(tmp_path)
    session.prepare(TEST_CONFIG)
    session.stop()  # stop without start should be safe
    session.prepare(TEST_CONFIG)
    session.start()
    session.pump_once(4)
    session.stop()

