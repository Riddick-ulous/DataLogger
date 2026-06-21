#!/usr/bin/env python3
import argparse
import os
import sys
import threading
import time
import subprocess
from pathlib import Path
from typing import Optional

from device_state import update_network_info
from discovery_sender import send_discovery
from network_receiver import DeviceContext, DeviceServer, TransferRequestHandler
from runtime_manager import RuntimeManager
from live_stream import LiveStreamServer
from runtime_state import load_runtime_state, update_runtime_state
from can_processing.artifacts import load_can_artifact_bundle
from spi_comm.config_artifacts import load_stm_io_config
from spi_comm.manager import create_spi_comm_manager
from spi_comm.traffic_monitor import default_spi_bus_settings

SCRIPT_PATH = Path(__file__).resolve()
PROJECT_ROOT = SCRIPT_PATH.parents[2]
REPO_ROOT = SCRIPT_PATH.parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from config_loader import load_project_config  # type: ignore
from sysadmin.scripts.log_utils import rotate_log_file  # type: ignore

PROJECT_CONFIG = load_project_config(PROJECT_ROOT)
PROJECT_NETWORK = PROJECT_CONFIG["network"]
PROJECT_SPI_COMM = PROJECT_CONFIG.get("spi_comm", {})
DEFAULT_DEVICE_ROOT = Path(PROJECT_CONFIG["project"]["device_root"])


class PowerController:
    def __init__(self) -> None:
        self.shutdown_event = threading.Event()
        self.reboot_event = threading.Event()

    def request_shutdown(self) -> None:
        self.shutdown_event.set()

    def request_reboot(self) -> None:
        self.shutdown_event.set()
        self.reboot_event.set()


def _spi_bus_settings_from_config(config: dict) -> dict:
    settings = default_spi_bus_settings()
    common = {
        "mode": int(config.get("spi_mode", 0)),
        "bits_per_word": int(config.get("spi_bits_per_word", 8)),
        "bit_order": str(config.get("spi_bit_order", "msb")),
        "cs_polarity": str(config.get("spi_cs_polarity", "active_low")),
    }
    buses = {
        "SPI0_CONTROL": ("spi0", 1_000_000, "/dev/spidev0.0"),
        "SPI1_DATA": ("spi1", 8_000_000, "/dev/spidev0.1"),
        "SPI2_SERVICE": ("spi2", 1_000_000, "/dev/spidev0.2"),
    }
    for bus_name, (prefix, default_speed, default_device) in buses.items():
        settings[bus_name].update(common)
        settings[bus_name]["speed_hz"] = int(config.get(f"{prefix}_speed_hz", default_speed))
        settings[bus_name]["device"] = str(config.get(f"{prefix}_device", default_device))
    return settings


def start_receiver(
    device_root: Path,
    host: str,
    port: int,
    runtime_manager: RuntimeManager,
    power_controller: PowerController,
    spi_comm_manager=None,
    discovery_address: Optional[str] = None,
    discovery_port: Optional[int] = None,
) -> tuple[DeviceServer, threading.Thread]:
    context = DeviceContext(
        device_root,
        runtime_manager=runtime_manager,
        power_controller=power_controller,
        spi_comm_manager=spi_comm_manager,
        discovery_address=discovery_address,
        discovery_port=discovery_port,
    )
    context.set_receiver_status("online", host=host, port=port)
    server = DeviceServer((host, port), TransferRequestHandler, context)
    context.attach_server(server)
    context.start_session_monitor()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def start_discovery(device_root: Path, address: str, port: int, interval: float) -> threading.Thread:
    thread = threading.Thread(target=send_discovery, args=(device_root, address, port, interval), daemon=True)
    thread.start()
    return thread


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulated device power-on (receiver + discovery)")
    parser.add_argument("--device-root", type=Path, default=DEFAULT_DEVICE_ROOT)
    parser.add_argument("--host", default=PROJECT_NETWORK["default_host"])
    parser.add_argument("--port", type=int, default=PROJECT_NETWORK["control_port"])
    parser.add_argument("--live-port", type=int, default=PROJECT_NETWORK.get("live_port", 9041))
    parser.add_argument("--live-enabled", dest="live_enabled", action="store_true")
    parser.add_argument("--no-live", dest="live_enabled", action="store_false")
    parser.add_argument("--live-inline", action="store_true", help="Run live stream in this process (debug only).")
    parser.add_argument("--live-metrics-source", default="auto")
    parser.add_argument("--live-metrics-module", default="modules.windows_system")
    parser.add_argument("--live-max-fps", type=float, default=float(PROJECT_NETWORK.get("live_max_fps", 20.0)))
    parser.add_argument("--live-stats-path", type=Path, help="Where to write live stream stats (JSON).")
    parser.add_argument("--live-stats-interval", type=float, default=1.0)
    parser.add_argument("--discovery-address", default=PROJECT_NETWORK["discovery_address"])
    parser.add_argument("--discovery-port", type=int, default=PROJECT_NETWORK["discovery_port"])
    parser.add_argument("--discovery-interval", type=float, default=1.0)
    parser.add_argument("--spi-comm", dest="spi_comm_enabled", action="store_true", help="Enable the internal SPI communication layer.")
    parser.add_argument("--no-spi-comm", dest="spi_comm_enabled", action="store_false", help="Disable the internal SPI communication layer.")
    parser.add_argument("--stm-sim", dest="stm_sim", action="store_true", help="Use the internal STM32 simulator behind the SPI comm layer.")
    parser.add_argument("--real-stm", dest="stm_sim", action="store_false", help="Use the real STM transport path instead of the simulator.")
    parser.add_argument("--stm-can-channel", default=PROJECT_SPI_COMM.get("can_channel", "vcan0"), help="CAN channel for the STM simulator (default: vcan0).")
    parser.add_argument("--stm-timeout", type=float, default=float(PROJECT_SPI_COMM.get("timeout_s", 1.0)), help="SPI transport timeout for the internal STM comm layer.")
    parser.add_argument("--stm-heartbeat-interval", type=float, default=float(PROJECT_SPI_COMM.get("heartbeat_interval_s", 1.0)), help="STM heartbeat interval in seconds.")
    parser.add_argument("--stm-boot-timeout", type=float, default=float(PROJECT_SPI_COMM.get("boot_timeout_s", 2.0)), help="STM boot wait timeout in seconds.")
    parser.add_argument("--no-spi-monitor", dest="spi_monitor_enabled", action="store_false", help="Disable SPI traffic monitor logs.")
    parser.set_defaults(
        live_enabled=PROJECT_NETWORK.get("live_enabled", False),
        spi_comm_enabled=bool(PROJECT_SPI_COMM.get("enabled", False)),
        stm_sim=bool(PROJECT_SPI_COMM.get("simulation_mode", False)),
        spi_monitor_enabled=bool(PROJECT_SPI_COMM.get("monitor_enabled", True)),
    )
    args = parser.parse_args()
    device_root = args.device_root if args.device_root.is_absolute() else Path.cwd() / args.device_root

    # Ensure network config knows how to reach this instance
    update_network_info(
        device_root,
        host_ip=args.host,
        port=args.port,
        live_port=args.live_port if args.live_enabled else 0,
        receiver_status="starting",
        discovery_address=args.discovery_address,
        discovery_port=args.discovery_port,
    )

    state = load_runtime_state(device_root)
    boot_mode_request = state.get("boot_mode_request", False)
    boot_mode_active = state.get("boot_mode_active", False)
    if boot_mode_request:
        update_runtime_state(device_root, boot_mode_request=False, boot_mode_active=True)
        boot_mode_active = True
    else:
        update_runtime_state(device_root, boot_mode_active=False)
        boot_mode_active = False

    runtime_manager = RuntimeManager(device_root)
    if not boot_mode_active:
        runtime_manager.start()
    else:
        print("[power_on] boot mode active: runtime not started")
    spi_comm = None
    if args.spi_comm_enabled:
        stm_io_config = load_stm_io_config(device_root / "artefacts" / "active")
        can_artifact_bundle = load_can_artifact_bundle(device_root / "artefacts" / "active")
        telemetry_config = stm_io_config.get("telemetry", {})
        can_config = dict(stm_io_config.get("can", {}))
        can_config.setdefault("channel", args.stm_can_channel)
        spi_comm = create_spi_comm_manager(
            simulation_mode=args.stm_sim,
            can_channel=args.stm_can_channel,
            timeout_s=args.stm_timeout,
            heartbeat_interval_s=args.stm_heartbeat_interval,
            boot_timeout_s=args.stm_boot_timeout,
            device_root=device_root,
            traffic_monitor_enabled=args.spi_monitor_enabled,
            traffic_log_lines=int(PROJECT_SPI_COMM.get("monitor_log_lines", 1000)),
            traffic_log_files=int(PROJECT_SPI_COMM.get("monitor_log_files", 10)),
            traffic_log_max_bytes=int(PROJECT_SPI_COMM.get("monitor_log_max_bytes", 1048576)),
            traffic_clear_on_start=bool(PROJECT_SPI_COMM.get("monitor_clear_on_start", True)),
            bus_settings=_spi_bus_settings_from_config(PROJECT_SPI_COMM),
            telemetry_enabled=bool(telemetry_config.get("enabled", True)),
            telemetry_interval_s=float(telemetry_config.get("drain_interval_s", 0.1)),
            telemetry_batch_size=int(telemetry_config.get("batch_size", 128)),
            telemetry_channels=telemetry_config.get("channels", []),
            can_config=can_config,
            can_artifacts=can_artifact_bundle,
        )
        try:
            stm_status = spi_comm.start()
            if args.stm_sim:
                print(f"[power_on] STM simulator booted via SPI comm layer: {stm_status}")
            else:
                print(f"[power_on] SPI comm layer initialized for real STM transport: {stm_status}")
        except Exception as exc:
            print(f"[power_on] STM/SPI communication startup failed: {exc}")

    power_controller = PowerController()
    server, _thread = start_receiver(
        device_root,
        args.host,
        args.port,
        runtime_manager,
        power_controller,
        spi_comm_manager=spi_comm,
        discovery_address=args.discovery_address,
        discovery_port=args.discovery_port,
    )
    live_server = None
    live_proc = None
    live_log_handle = None
    if args.live_enabled and args.live_port > 0:
        stats_path = args.live_stats_path
        if stats_path is None:
            stats_path = device_root / "state" / "system_logs" / "live_stream_stats.json"
        if args.live_inline:
            live_server = LiveStreamServer(
                device_root,
                host=args.host,
                port=args.live_port,
                metrics_source=args.live_metrics_source,
                metrics_module=args.live_metrics_module,
                max_fps=args.live_max_fps,
                stats_path=stats_path,
                stats_interval=args.live_stats_interval,
            )
            live_server.start()
        else:
            log_dir = device_root / "state" / "system_logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            live_log_path = log_dir / "live_stream.log"
            rotate_log_file(live_log_path, max_files=10)
            live_log_handle = live_log_path.open("w", encoding="utf-8")
            cmd = [
                sys.executable,
                str(SCRIPT_PATH.parent / "live_stream.py"),
                "--device-root",
                str(device_root),
                "--host",
                str(args.host),
                "--port",
                str(args.live_port),
                "--metrics-source",
                str(args.live_metrics_source),
                "--metrics-module",
                str(args.live_metrics_module),
                "--max-fps",
                str(args.live_max_fps),
                "--stats-path",
                str(stats_path),
                "--stats-interval",
                str(args.live_stats_interval),
            ]
            live_proc = subprocess.Popen(cmd, stdout=live_log_handle, stderr=live_log_handle)
            time.sleep(0.1)
            if live_proc.poll() is not None:
                print(f"[power_on] live stream exited early; see {live_log_path}")
    discovery_thread = start_discovery(device_root, args.discovery_address, args.discovery_port, args.discovery_interval)
    print(
        f"[power_on] Device at {device_root} running receiver on {args.host}:{args.port} "
        f"and discovery at {args.discovery_address}:{args.discovery_port}"
    )
    try:
        while not power_controller.shutdown_event.is_set():
            time.sleep(1)
    except KeyboardInterrupt:
        print("[power_on] shutting down")
        power_controller.request_shutdown()
    finally:
        server.shutdown()
        server.server_close()
        try:
            server.context.stop_session_monitor()  # type: ignore[attr-defined]
        except Exception:
            pass
        runtime_manager.shutdown()
        if spi_comm:
            spi_comm.close()
        if live_server:
            live_server.stop()
        if live_proc:
            live_proc.terminate()
            try:
                live_proc.wait(timeout=3.0)
            except Exception:
                live_proc.kill()
        if live_log_handle:
            try:
                live_log_handle.close()
            except Exception:
                pass
        update_network_info(device_root, receiver_status="offline")
        if power_controller.reboot_event.is_set():
            print("[power_on] reboot requested")
            os.execv(sys.executable, [sys.executable, str(SCRIPT_PATH), *sys.argv[1:]])


if __name__ == "__main__":
    main()
