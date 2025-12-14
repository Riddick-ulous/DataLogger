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
To feed real Windows system stats via `modules/windows_system.collect_metrics()` you need `psutil`:

```powershell
py -3.9 -m pip install --upgrade pip
py -3.9 -m pip install psutil>=5.9
```
Once installed, `collect_metrics()` can be wired into the runtime to replace the current synthetic values.

## Optional
- Any Python-aware editor/IDE (VS Code, PyCharm) – not required by the scripts themselves.

Keep this file updated when new third-party dependencies are introduced.
