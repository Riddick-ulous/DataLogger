# Dependencies

## Base Simulation (required)
- Python 3.9+ (tested with 3.9.13)
- Standard Library only (argparse, struct, math, random, json, pathlib, datetime).

### Setup
```powershell
py -3.9 --version
```
No third-party packages are needed to run `scripts/run_example.py` or the logging simulator/PC-tool stubs.

## Full Debug / Windows Metrics
To feed real Windows system stats via `modules/windows_system.collect_metrics()` you need `psutil` (optional `wmi` to read temperatures on Hosts where `psutil` alone cannot):

```powershell
py -3.9 -m pip install --upgrade pip
py -3.9 -m pip install psutil>=5.9
py -3.9 -m pip install wmi  # optional, Windows temperature fallback
```
Once installed, `collect_metrics()` can be wired into the runtime to replace the current synthetic values.

## Optional Components

### Live Layout Preview (PySide6)
The PySide6-based dashboard preview (`python sysadmin/live/live_gui.py` or via SysAdmin menu option *Live layout → Launch GUI preview*) requires Qt bindings:

```powershell
py -3.9 -m pip install PySide6>=6.6
```

Without PySide6 the CLI prints a descriptive error and the live preview simply can’t start (the rest of the toolchain keeps working).

### BIOS-style TUI (Textual)
The BIOS-style SysAdmin UI (`python sysadmin/scripts/sysadmin_bios.py`) uses Textual for keyboard + mouse navigation:

```powershell
py -3.9 -m pip install "textual>=0.58"
```

If Textual is missing, the script prints a short install hint and exits.


### Test Runner (pytest)
Layout loader/unit tests live under `sysadmin/tests/`. Install pytest when you want to run them locally:

```powershell
py -3.9 -m pip install pytest>=7.4
python -m pytest sysadmin/tests
```

### Tooling
- Any Python-aware editor/IDE (VS Code, PyCharm) – not required by the scripts themselves.

Keep this file updated when new third-party dependencies are introduced.
