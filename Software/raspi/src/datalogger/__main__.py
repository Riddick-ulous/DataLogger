from __future__ import annotations

import argparse
import pathlib
import sys

from . import __version__
from .config import LogConfiguration
from .session import LoggingSession, SessionSettings
from .transport import MockSpiBackend


def _load_configuration(path: pathlib.Path) -> LogConfiguration:
    try:
        return LogConfiguration.from_csv(path)
    except FileNotFoundError as exc:
        raise SystemExit(f"log configuration not found: {path}") from exc


def cmd_start(args: argparse.Namespace) -> int:
    config = _load_configuration(pathlib.Path(args.config))
    spi_backend = MockSpiBackend() if args.mock_spi else None
    session = LoggingSession(SessionSettings(
        log_directory=pathlib.Path(args.output),
        base_name=args.base_name,
        metadata_export=pathlib.Path(args.metadata),
        spi_backend=spi_backend,
    ))
    try:
        session.prepare(config)
    except ValueError as exc:
        raise SystemExit(f"invalid log configuration: {exc}") from exc

    interrupted = False
    try:
        session.start()
        print(f"logging started -> {session.current_logfile}")
        session.run(send_rate_hz=args.send_rate, duration=args.duration)
    except KeyboardInterrupt:
        interrupted = True
        print("logging interrupted by user")
    except Exception as exc:
        raise SystemExit(f"logging failed: {exc}") from exc
    finally:
        session.stop()

    status = session.inspect_status()
    print(status.format_human())
    return 0 if not interrupted else 0


def cmd_status(args: argparse.Namespace) -> int:
    spi_backend = MockSpiBackend() if args.mock_spi else None
    session = LoggingSession(SessionSettings(spi_backend=spi_backend))
    status = session.inspect_status()
    print(status.format_human())
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    spi_backend = MockSpiBackend() if args.mock_spi else None
    session = LoggingSession(SessionSettings(spi_backend=spi_backend))
    session.stop()
    print("logging stop request dispatched")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Vehicle data logger control")
    parser.add_argument("--version", action="version", version=f"datalogger {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    start_p = sub.add_parser("start", help="start logging session")
    start_p.add_argument("--config", default="logconfig.csv", help="path to log configuration CSV")
    start_p.add_argument("--output", default="logs", help="directory for log files")
    start_p.add_argument("--base-name", default="session", help="base name for generated log files")
    start_p.add_argument("--metadata", default="project_variables.json", help="metadata export path")
    start_p.add_argument("--send-rate", type=int, default=50, help="SPI poll rate in Hz")
    start_p.add_argument("--duration", type=float, default=None, help="seconds to run logging (default: until Ctrl+C)")
    start_p.add_argument("--mock-spi", action="store_true", help="use MockSpiBackend instead of spidev")
    start_p.set_defaults(func=cmd_start)

    status_p = sub.add_parser("status", help="show transport/session status")
    status_p.add_argument("--mock-spi", action="store_true", help="use MockSpiBackend instead of spidev")
    status_p.set_defaults(func=cmd_status)

    stop_p = sub.add_parser("stop", help="request logging stop")
    stop_p.add_argument("--mock-spi", action="store_true", help="use MockSpiBackend instead of spidev")
    stop_p.set_defaults(func=cmd_stop)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
