# MANUAL – Prototype Workflows

Use this guide as the living quick reference for day-to-day tasks. All commands assume the repo root (`SoftwareV2/`) as the working directory unless noted otherwise, and Python 3.9 is on `PATH`.

## 1. SysAdmin – Build & Deploy
1. (Optional) edit modules or parameter sources under `sysadmin/modules/` and `sysadmin/params/`.
2. Build + deploy artefacts in eine Device-Sandbox (default `devices/local-sim/`):
   ```powershell
   python sysadmin/scripts/deploy_project.py --project demo_project --device-root devices/local-sim
   ```
   - Runs export → merge → config → log-layout.
   - Copies `parameters.toml`, `config.toml`, `log_layout.toml` into `<device-root>/artefacts/active/`.
   - Updates `<device-root>/state/device_info.json` (hash, slots, project name).
     Add `--skip-build` to reuse the existing artefacts.
3. Inspect mock discovery info:
   ```powershell
   python sysadmin/scripts/discover_devices.py --device-root devices/local-sim
   ```
   Use `--json` for raw output.
4. Runtime liegt nach dem Deploy automatisch unter `devices/<device>/runtime/`. Falls du sie separat aktualisieren willst:
   ```powershell
   python sysadmin/scripts/sync_runtime.py --device-root devices/local-sim
   ```
   Der Simulator lässt sich direkt aus dem Device-Ordner starten:
   ```powershell
   python devices/local-sim/runtime/simulate_logging.py --device-root devices/local-sim --metrics-source windows
   ```
5. Nur Config oder Loglayout aktualisieren (ohne komplettes Deploy):
   ```powershell
   # Config pushen
   python sysadmin/scripts/push_artifacts.py --device-root devices/local-sim --config

   # Loglayout pushen
   python sysadmin/scripts/push_artifacts.py --device-root devices/local-sim --log-layout
   ```
   Du kannst beide Flags kombinieren; Quellen sind immer `sysadmin/build/config.toml` bzw. `log_layout.toml`.

## 2. Firmware Simulation (Logger Runtime)
Run the logger simulator (consumes deployed artefacts, writes logs & laplist under the device root):
```powershell
python firmware/runtime/simulate_logging.py --device-root devices/local-sim --cycles 50
```
- Outputs `.dlg` + `.json` under `<device-root>/logs/`.
- Updates `<device-root>/logs/laplist.toml` and `<device-root>/state/log_counter.txt`.
- Adjust `--cycles` to control recording length (cycles = ticks at max log rate).
- Real Systemdaten verwenden? Installiere `psutil` (und optional `wmi` für Temperatur-Fallback) und füge `--metrics-source windows` (oder `auto`, Default) hinzu. Für reines Demo-Verhalten `--metrics-source synthetic` nutzen.
- Kalibrierung via `config.toml`: Passe z. B. `cpuLoadPercentGain`/`Offset` an und pushe die Datei mit `push_artifacts.py --config`.

## 3. SysInspector – Listing & Downloading Logs
1. List (and optionally clean) runs from the device laplist:
   ```powershell
   python sysinspect/tools/list_laps.py --laplist devices/local-sim/logs/laplist.toml --clean-missing
   ```
2. Download logs into `sysinspect/logs/<device>/`:
   ```powershell
   python sysinspect/tools/download_logs.py --laplist devices/local-sim/logs/laplist.toml --mode latest
   ```
   Modes: `latest`, `all`, or `prompt` (interactive selection). Downloads include the optional `.json` sibling if it exists.

## 4. Inspecting / Converting / Testing Logs
With a log either directly from `<device-root>/logs/` or after download:
```powershell
# Header + first samples
python sysinspect/tools/inspect_log.py devices/local-sim/logs/log_*.dlg

# Convert to JSON
python sysinspect/tools/dlg_to_json.py sysinspect/logs/local-sim/log_*.dlg

# View a parameter series
python sysinspect/tools/view_log.py sysinspect/logs/local-sim/log_*.dlg --param cpuLoadPercent --limit 20

# Verify counter parameter
python sysadmin/tests/verify_counter.py --log sysinspect/logs/local-sim/log_*.dlg --param-name testCounter
```
Need a quick picker for downloaded logs (with optional time-series output)? Use:
```powershell
python sysinspect/tools/inspect_local.py --logs-dir sysinspect/logs/local-sim
```
Add `--auto-latest` to jump straight to the newest `.dlg`, `--no-series` to skip the time-series prompt.

## 5. Full Example Workflow
For an end-to-end smoke test (build → deploy → simulate → inspect → verify):
```powershell
python sysadmin/scripts/run_example.py
```
This runs `deploy_project.py`, launches the simulator (50 cycles), prints/exports the newest log, and runs the counter test.

## 6. Troubleshooting Tips
- Missing artefacts? Re-run `deploy_project.py` without `--skip-build`.
- No logs found? Confirm `simulate_logging.py --device-root …` completed and `<device-root>/logs/laplist.toml` exists.
- Different project/device? Pass `--project`, `--device-name`, `--device-id`, `--device-root` to the deploy script – the discovery output and download folder names will reflect it.

Keep this file in sync whenever a CLI flag or workflow changes.
