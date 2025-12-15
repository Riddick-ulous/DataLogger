# Implementation Status - Simulation Prototype

## Overview
- Ziel: End-to-end Flow ohne Hardware – SysAdmin baut und deployt Artefakte, Firmware-Sandbox loggt, SysInspector lädt `.dlg` herunter und inspiziert sie.
- Komponenten:
  - SysAdmin (`sysadmin/…`): Parameterquellen (`params/pi_params.toml`, `params/stm_params.toml`), Module, Skripte (`export_module_params.py`, `merge_params.py`, `gen_config.py`, `gen_log_layout.py`, `deploy_project.py`, `push_artifacts.py`, `discover_devices.py`), Tests.
  - Firmware (`firmware/…`): Artefaktspeicher (`artefacts/active`), Runtime (`runtime/simulate_logging.py`), Logs (`logs/` + `laplist.toml`), State (`state/device_info.json`, `state/log_counter.txt`).
  - SysInspector (`sysinspect/tools`): CLI-Viewer (`inspect_log.py`, `view_log.py`), Konverter (`dlg_to_json.py`), Laplist-Utilities (`list_laps.py`, `download_logs.py`), Hilfsmodul (`laplist_utils.py`).
- `python sysadmin/scripts/run_example.py` führt Build + Deploy durch, startet die Firmware-Simulation (die aus `<device-root>/artefacts/active` liest), inspiziert das neueste `.dlg`, erzeugt JSON und verifiziert den Test-Counter.

## Repository Structure
- `docs/`: Architektur-, Status-, Abhängigkeits- und Funktionsdoku.
- `sysadmin/` (Build + Deployment):
  - `modules/`, `params/`, `build/`, `tests/` wie oben.
  - `scripts/`: Build/Deploy (`export_module_params.py`, `merge_params.py`, `gen_config.py`, `gen_log_layout.py`, `deploy_project.py`, `push_artifacts.py`, `sync_runtime.py`, `discover_devices.py`, `run_example.py`, `simple_toml.py`).
- `firmware/`:
  - `artefacts/active`: per Deploy bereitgestellte TOMLs.
  - `runtime/`: `simulate_logging.py` (liest ausschließlich aus `artefacts/active`).
  - `logs/`: `.dlg` + `.json` + `laplist.toml`.
  - `state/`: `device_info.json`, `log_counter.txt`.
- `devices/`: enthält gerätespezifische Deploy-Ziele (Standard `devices/local-sim/` wird von den CLI-Beispielen verwendet).
- `sysinspect/`:
  - `tools/`: Analyse/Download (`inspect_log.py`, `dlg_to_json.py`, `view_log.py`, `list_laps.py`, `download_logs.py`, `laplist_utils.py`).

## Dependencies / Setup
- See `docs/DEPENDENCIES.md` for detailed instructions.
- Base workflow: Python 3.9+ (built-in modules only). Verify via `python --version`.
- Full system metrics (optional): install `psutil>=5.9` to enable `modules/windows_system.collect_metrics()` or other psutil-based modules.

## Build & Deploy Pipeline
1. Parameter pflegen (`sysadmin/params/...`), Module aktualisieren.
2. `python sysadmin/scripts/deploy_project.py --project demo_project --device-root devices/local-sim`:
   - ruft Export/Merge/Config/Loglayout automatisch auf (wenn `--skip-build` nicht gesetzt),
   - kopiert `parameters/config/log_layout` nach `<device-root>/artefacts/active/`,
   - aktualisiert `<device-root>/state/device_info.json` (Discovery-Mock),
   - synchronisiert optional (`--skip-runtime` zum Überspringen) die Runtime nach `<device-root>/runtime/`.
3. `python sysadmin/scripts/discover_devices.py --device-root devices/local-sim` liest die Device-Info und zeigt Slots/Hashes an.

- Run via `python firmware/runtime/simulate_logging.py --device-root devices/local-sim --cycles 100` (cycles = number of ticks at the highest requested log rate).
- Steps:
  - Load `build/parameters.toml` plus `build/log_layout.toml`. The layout selects which parameters are active, their target rates, and whether they are enabled.
  - `select_log_parameters()` matches layout entries back to the canonical parameter definitions, then `prepare_schedule()` picks a base rate (max requested Hz) and per-parameter intervals so that each signal is sampled at its requested frequency (rounded to the base-rate grid).
  - `simulate_values()` now receives a per-parameter sample index (instead of raw loop cycles) so that counters increment by 1/sample and other signals stay smooth even when decimated.
- Metadata + entries:
  - Header format `<4s B B I Q>` stores magic `DLG2`, version, entry count, log counter (unchanged).
  - Metadata block remains `<u32 length><JSON array>`, but each entry now advertises `requested_rate_hz` and the actual `log_rate_hz` achieved on the base-rate grid.
  - Entry format `<I H B B f Q>` still stores timestamp, parameter id, effective rate byte (rounded, saturated at 255), value, and absolute entry counter.
- On every run the simulator updates `<device-root>/state/log_counter.txt` and adds an entry to `<device-root>/logs/laplist.toml`.
- Real measurements: `--metrics-source windows` (default `auto`) attempts to use `modules.windows_system.collect_metrics()` (requires `psutil`). Fall back to synthetic curves via `--metrics-source synthetic`.
- Calibration: writable Gain/Offset-Parameter (z. B. `cpuTemperatureCGain`, `cpuTemperatureCOffset`) leben in `config.toml`. Vor dem Start pushen (`push_artifacts.py --config`), werden dann bei jedem Sample angewendet.

## SysInspector CLI
- `python sysinspect/tools/list_laps.py --laplist devices/local-sim/logs/laplist.toml --clean-missing` – zeigt/aufräumt die Lapliste.
- `python sysinspect/tools/download_logs.py --mode latest` – kopiert ausgewählte Logs (und JSON) in `sysinspect/logs/<device>/`.
- `python sysinspect/tools/inspect_local.py --logs-dir sysinspect/logs/local-sim` bietet eine interaktive Auswahl für heruntergeladene Dateien samt optionaler Zeitreihen-Ausgabe (`--no-series` unterdrückt das Prompt).
- `python sysinspect/tools/inspect_log.py ...`, `dlg_to_json.py`, `view_log.py` funktionieren direkt auf den heruntergeladenen Dateien (oder direkt auf `<device-root>/logs`).
- `python sysadmin/tests/verify_counter.py --log sysinspect/logs/<device>/<file>.dlg` verifiziert den Monotonic Counter.

## Orchestrated Test Run
- `python sysadmin/scripts/run_example.py` chained workflow:
  1. `deploy_project.py` (inkl. Export/Merge/Config/Loglayout + Kopie nach `firmware/artefacts/active`).
  2. `firmware/runtime/simulate_logging.py --device-root devices/local-sim --cycles 50` (schreibt `.dlg` unter `<device-root>/logs`).
  3. `sysinspect/tools/inspect_log.py` + `dlg_to_json.py` auf dem neuesten File.
  4. `sysadmin/tests/verify_counter.py` prüft `testCounter`.
- Expected console output: merge/config summaries, `Created log ...`, and a header dump similar to:
  ```
  Header: {'version': 1, 'entry_count': 250, 'log_counter': 1}
  {'ts_us': 0, 'param_id': 1, 'rate': 255, 'value': 1200.0, 'abs_counter': 1}
  ```

## Test Cases
| Test | Description | Command | Expected Result |
|------|-------------|---------|-----------------|
| Param merge | Build combined parameter list | `python sysadmin/scripts/merge_params.py` | `sysadmin/build/parameters.toml` exists, IDs sorted |
| Config generation | Emit defaults for `writable` parameters | `python sysadmin/scripts/gen_config.py` | `sysadmin/build/config.toml` lists writable defaults |
| Log layout generation | Produce enabled log subset + rates | `python sysadmin/scripts/gen_log_layout.py` | `sysadmin/build/log_layout.toml` populated |
| Deploy | Build + copy artefacts + update device info | `python sysadmin/scripts/deploy_project.py --device-root devices/local-sim` | Files under `<device-root>/artefacts/active`, device info JSON updated |
| Discover device | Show mock device info | `python sysadmin/scripts/discover_devices.py --device-root devices/local-sim` | Prints ID/name/hash/slots |
| Logging simulation | Produce `.dlg` and update laplist | `python firmware/runtime/simulate_logging.py --device-root devices/local-sim --cycles 50` | `.dlg` created, laplist updated |
| Laplist view | Show available logs | `python sysinspect/tools/list_laps.py` | Enumerated list |
| Download logs | Copy logs to SysInspector store | `python sysinspect/tools/download_logs.py --mode latest` | File copied to `sysinspect/logs/...` |
| Header dump | Verify `.dlg` structure | `python sysinspect/tools/inspect_log.py sysinspect/logs/<device>/<file>.dlg` | Header/metadata printed |
| DLG -> JSON | Convert `.dlg` to JSON | `python sysinspect/tools/dlg_to_json.py sysinspect/logs/<device>/<file>.dlg` | JSON created |
| View values | Print table for parameter | `python sysinspect/tools/view_log.py sysinspect/logs/<device>/<file>.dlg --param cpuLoadPercent --limit 10` | Timestamp/value rows printed |
| Runtime sync | Copy firmware runtime into device sandbox | `python sysadmin/scripts/sync_runtime.py --device-root devices/local-sim` | `devices/<device>/runtime/` mirrors `firmware/runtime` |
| Partial artefact push | Copy config/log layout without full deploy | `python sysadmin/scripts/push_artifacts.py --device-root devices/local-sim --config --log-layout` | Selected TOMLs updated under `<device-root>/artefacts/active` |
| Counter verification | Ensure diagnostic counter increments | `python sysadmin/tests/verify_counter.py --log sysinspect/logs/<device>/<file>.dlg --param-name testCounter` | Script reports number of verified samples |
| Local inspect | Interactive picker for downloaded logs | `python sysinspect/tools/inspect_local.py --logs-dir sysinspect/logs/local-sim --auto-latest` | Runs `inspect_log` for the selected file |
| Orchestrated run | Full pipeline | `python sysadmin/scripts/run_example.py` | Deploy + simulate + inspect + verify succeed |

## Next Steps
- Implement real TLV/JSON-Line streamers once the communication layer is ready.
- Replace demo STM params with actual exports generated from firmware.
- Layer the real SysAdmin/SysInspector GUIs on top of these scripts to provide visualization and control.

## Example User Module
- `sysadmin/modules/windows_system.py` declares system metrics plus a diagnostic `testCounter` parameter and exposes `collect_metrics()` (uses `psutil` when available).
- Export workflow:
  1. `python sysadmin/scripts/export_module_params.py --module modules.windows_system --output params/pi_params.toml`
  2. Run `python sysadmin/scripts/run_example.py` to regenerate merged parameters/logs.
- The simulator now recognizes these parameter names and synthesizes plausible traces (sin/cos/random noise, incremental counter). Later, the runtime can call `collect_metrics()` to push real measurements when `psutil` is installed on Windows.
- Because each `.dlg` embeds the metadata JSON, the log remains self-describing even without `parameters.toml`.
