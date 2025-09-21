from __future__ import annotations

from pathlib import Path
from typing import Any, List

import pytest

from datalogger import __main__ as cli


class DummySession:
    def __init__(self, settings: Any) -> None:
        self.settings = settings
        self.prepared = False
        self.started = False
        self.stopped = False
        self.ran = False
        self.last_send_rate = None
        self.last_duration = None
        self._logfile = Path("demo.dlg")

    @property
    def current_logfile(self) -> Path:
        return self._logfile

    def prepare(self, _config: Any) -> None:
        self.prepared = True

    def start(self) -> None:
        self.started = True

    def run(self, *, send_rate_hz: int, duration: float | None) -> None:
        self.ran = True
        self.last_send_rate = send_rate_hz
        self.last_duration = duration

    def stop(self) -> None:
        self.stopped = True

    def inspect_status(self) -> Any:
        class Status:
            def __init__(self, path: Path):
                self.frames_written = 0
                self.current_logfile = path

            def format_human(self) -> str:
                return f"frames: {self.frames_written} | file: {self.current_logfile}"

        return Status(self._logfile)


class DummyConfig:
    def __init__(self, name: str) -> None:
        self.base_name = name


def test_cli_start_invokes_session(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dummy_config = DummyConfig("demo")
    created_sessions: List[DummySession] = []

    monkeypatch.setattr(cli, "_load_configuration", lambda path: dummy_config)

    def session_factory(settings: Any) -> DummySession:
        session = DummySession(settings)
        created_sessions.append(session)
        return session

    monkeypatch.setattr(cli, "LoggingSession", session_factory)

    exit_code = cli.main([
        "start",
        "--config",
        str(tmp_path / "logconfig.csv"),
        "--output",
        str(tmp_path / "logs"),
        "--duration",
        "0",
    ])
    assert exit_code == 0
    assert created_sessions
    session = created_sessions[0]
    assert session.prepared is True
    assert session.started is True
    assert session.ran is True
    assert session.stopped is True
    captured = capsys.readouterr()
    assert "logging started" in captured.out
    assert "frames:" in captured.out


def test_cli_stop_invokes_stop(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    dummy_session = DummySession(cli.SessionSettings())

    def session_factory(_settings: Any) -> DummySession:
        return dummy_session

    monkeypatch.setattr(cli, "LoggingSession", session_factory)

    exit_code = cli.main(["stop"])
    assert exit_code == 0
    assert dummy_session.stopped is True
    captured = capsys.readouterr()
    assert "logging stop request dispatched" in captured.out


def test_cli_status_prints_status(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    dummy_session = DummySession(cli.SessionSettings())
    monkeypatch.setattr(cli, "LoggingSession", lambda settings: dummy_session)

    exit_code = cli.main(["status"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "frames:" in captured.out
