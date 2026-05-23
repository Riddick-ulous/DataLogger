# Launcher Batch Files

These batch files are intended for direct start from Windows Explorer.

Defaults:

- device alias: `local-sim`
- project: `PICU_A100`
- FindSys registry: `sysadmin/state/findsys_devices.toml`
- live stream: enabled for `power_on`

Available launchers:

- `start_sysadmin_menu.bat`
- `start_sysadmin_tui.bat`
- `start_sysinspect_menu.bat`
- `start_findsys_monitor.bat`
- `start_local_sim_power_on.bat`
- `start_live_gui.bat`

All launchers switch to the repository root automatically before starting Python.
Additional CLI arguments can be appended when running them from a terminal.
