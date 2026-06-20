from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass(frozen=True)
class MenuAction:
    id: str
    label: str
    help_text: str = ""
    command: Optional[List[str]] = None
    new_console: bool = False
    requires_device: bool = False
    builtin: Optional[str] = None


@dataclass(frozen=True)
class MenuSection:
    id: str
    label: str
    help_text: str = ""
    actions: List[MenuAction] = field(default_factory=list)


def build_menu() -> List[MenuSection]:
    return [
        MenuSection(
            id="connection",
            label="Connection",
            help_text="Reserve slots, power control, and device selection.",
            actions=[
                MenuAction(
                    id="select_device",
                    label="Select device (from FindSys)",
                    help_text="Pick the active device from the discovery registry.",
                    builtin="select_device",
                ),
                MenuAction(
                    id="status",
                    label="Show status",
                    help_text="Fetch runtime/boot/log status from the device.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/device_control.py",
                        "status",
                        "--registry",
                        "{registry}",
                        "--device",
                        "{device_alias}",
                    ],
                    requires_device=True,
                ),
                MenuAction(
                    id="connect",
                    label="Connect (reserve slot)",
                    help_text="Reserve a writable slot on the device.",
                    builtin="connect",
                    requires_device=True,
                ),
                MenuAction(
                    id="disconnect",
                    label="Disconnect (release slot)",
                    help_text="Release the active slot on the device.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/device_control.py",
                        "disconnect",
                        "--registry",
                        "{registry}",
                        "--device",
                        "{device_alias}",
                    ],
                    requires_device=True,
                ),
                MenuAction(
                    id="power_off",
                    label="Power off device",
                    help_text="Request a simulated power-off.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/device_control.py",
                        "power_off",
                        "--registry",
                        "{registry}",
                        "--device",
                        "{device_alias}",
                    ],
                    requires_device=True,
                ),
                MenuAction(
                    id="reboot",
                    label="Reboot device",
                    help_text="Request a simulated reboot.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/device_control.py",
                        "reboot",
                        "--registry",
                        "{registry}",
                        "--device",
                        "{device_alias}",
                    ],
                    requires_device=True,
                ),
            ],
        ),
        MenuSection(
            id="artifacts",
            label="Artefacts",
            help_text="Push configs and log layouts or build artefacts.",
            actions=[
                MenuAction(
                    id="build",
                    label="Build artefacts (no copy)",
                    help_text="Run the artefact build pipeline without opening the legacy interactive menu.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/build_artifacts.py",
                        "--project-root",
                        "{project_root}",
                    ],
                    requires_device=False,
                ),
                MenuAction(
                    id="push_config",
                    label="Push config via network",
                    help_text="Send current config artefact to the device.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/push_via_network.py",
                        "--device",
                        "{device_alias}",
                        "--registry",
                        "{registry}",
                        "--target",
                        "artefact",
                        "--file",
                        "{config_path}",
                        "--remote-name",
                        "config.toml",
                    ],
                    requires_device=True,
                ),
                MenuAction(
                    id="push_layout",
                    label="Push log layout via network",
                    help_text="Send current log-layout artefact to the device.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/push_via_network.py",
                        "--device",
                        "{device_alias}",
                        "--registry",
                        "{registry}",
                        "--target",
                        "artefact",
                        "--file",
                        "{log_layout_path}",
                        "--remote-name",
                        "log_layout.toml",
                    ],
                    requires_device=True,
                ),
                MenuAction(
                    id="enter_boot_mode",
                    label="Request boot mode",
                    help_text="Set boot-mode request on the device. Reboot/power-cycle before pushing runtime packages.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/device_control.py",
                        "enter_boot_mode",
                        "--registry",
                        "{registry}",
                        "--device",
                        "{device_alias}",
                    ],
                    requires_device=True,
                ),
                MenuAction(
                    id="push_runtime",
                    label="Push runtime via network (zip)",
                    help_text="Update device runtime via bootloader.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/push_via_network.py",
                        "--device",
                        "{device_alias}",
                        "--registry",
                        "{registry}",
                        "--target",
                        "runtime",
                        "--remote-name",
                        "runtime_package.zip",
                        "--zip-dir",
                        "{project_runtime}",
                    ],
                    requires_device=True,
                ),
                MenuAction(
                    id="start_runtime",
                    label="Start runtime",
                    help_text="Exit boot mode and start the normal runtime.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/device_control.py",
                        "start_runtime",
                        "--registry",
                        "{registry}",
                        "--device",
                        "{device_alias}",
                    ],
                    requires_device=True,
                ),
            ],
        ),
        MenuSection(
            id="live",
            label="Live",
            help_text="Live layout, GUI preview, and stream tools.",
            actions=[
                MenuAction(
                    id="launch_gui",
                    label="Launch live GUI preview",
                    help_text="Open the live GUI in a new window.",
                    builtin="launch_live_gui",
                    requires_device=True,
                ),
                MenuAction(
                    id="heartbeat_tester",
                    label="Run heartbeat tester",
                    help_text="Watch the keep-alive channel from CLI.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/heartbeat_tester.py",
                        "--device",
                        "{device_alias}",
                        "--registry",
                        "{registry}",
                    ],
                    new_console=True,
                    requires_device=True,
                ),
            ],
        ),
        MenuSection(
            id="tools",
            label="Tools",
            help_text="Start monitors and simulated device utilities.",
            actions=[
                MenuAction(
                    id="start_power_on",
                    label="Start device power_on (live)",
                    help_text="Launch receiver + discovery with live streaming enabled.",
                    command=[
                        "{python}",
                        "{project_runtime}/power_on.py",
                        "--device-root",
                        "{device_root}",
                        "--live-enabled",
                    ],
                    new_console=True,
                    requires_device=False,
                ),
                MenuAction(
                    id="start_findsys",
                    label="Start FindSys monitor",
                    help_text="Launch the FindSys discovery monitor.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/findsys.py",
                        "--output",
                        "{registry}",
                    ],
                    new_console=True,
                    requires_device=False,
                ),
                MenuAction(
                    id="start_spi_monitor",
                    label="Start SPI monitor",
                    help_text="Tail SPI0/SPI1/SPI2 traffic logs in a terminal.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/spi_monitor.py",
                        "--device",
                        "{device_alias}",
                        "--registry",
                        "{registry}",
                    ],
                    new_console=True,
                    requires_device=True,
                ),
                MenuAction(
                    id="start_can_monitor",
                    label="Start CAN monitor",
                    help_text="Monitor STM-edge virtual CAN/CAN-FD traffic.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/can_monitor.py",
                        "--device",
                        "{device_alias}",
                        "--registry",
                        "{registry}",
                    ],
                    new_console=True,
                    requires_device=True,
                ),
            ],
        ),
        MenuSection(
            id="debug",
            label="Debug",
            help_text="Direct file-copy helpers (local testing only).",
            actions=[
                MenuAction(
                    id="sync_runtime",
                    label="Sync runtime (direct copy)",
                    help_text="Copy runtime from project into device sandbox.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/sync_runtime.py",
                        "--device-root",
                        "{device_root}",
                        "--source-runtime",
                        "{project_runtime}",
                    ],
                    requires_device=False,
                ),
                MenuAction(
                    id="sync_bootloader",
                    label="Sync bootloader/receiver/discovery",
                    help_text="Copy bootloader files into device sandbox.",
                    command=[
                        "{python}",
                        "{repo_root}/sysadmin/scripts/sync_bootloader.py",
                        "--device-root",
                        "{device_root}",
                        "--source-runtime",
                        "{project_runtime}",
                    ],
                    requires_device=False,
                ),
            ],
        ),
        MenuSection(
            id="system",
            label="System",
            help_text="Exit and system-level actions.",
            actions=[
                MenuAction(
                    id="exit",
                    label="Exit TUI",
                    help_text="Close the SysAdmin TUI.",
                    builtin="exit",
                ),
            ],
        ),
    ]
