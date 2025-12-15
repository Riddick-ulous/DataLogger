# Implementation Status - Simulation Prototype

## Overview
- Goal: end-to-end flow from parameter sources to a generated `.dlg` log without hardware.
- Components: SysAdmin workspace (`sysadmin/…`) with parameter sources (`params/pi_params.toml`, `params/stm_params.toml`), merge/config/log-layout scripts, modules, and tests; firmware simulation (`firmware/runtime/simulate_logging.py`) that consumes the generated artefacts; SysInspector CLI tools (`sysinspect/tools`) for inspection/conversion.
- Result: `python sysadmin/scripts/run_example.py` builds `sysadmin/build/parameters.toml`, `sysadmin/build/config.toml`, `sysadmin/build/log_layout.toml`, runs the firmware simulator (writing to `firmware/logs`), inspects/converts the latest `.dlg`, and verifies the diagnostic counter.

## Repository Structure
- `docs/`: architecture/status/dependency/function-library docs.
- `sysadmin/` (build + deployment workspace):
  - `modules/`: parameter declarations (e.g., `modules/windows_system.py`).
  - `params/`: editable TOML sources (`pi_params.toml`, `stm_params.toml`).
  - `scripts/`: CLI helpers (`simple_toml.py`, `export_module_params.py`, `merge_params.py`, `gen_config.py`, `gen_log_layout.py`, `run_example.py` orchestrator).
  - `build/`: generated artefacts (`parameters.toml`, `config.toml`, `log_layout.toml`).
  - `tests/`: host-side tests (`verify_counter.py`).
- `firmware/` (RasPi project sandbox):
  - `runtime/`: simulator (`simulate_logging.py`) consuming artefacts from `sysadmin/build`.
  - `logs/`: generated `.dlg` files + `laplist.toml`.
  - `state/`: persistent counters (e.g., `log_counter.txt`).
- `sysinspect/` (analysis tooling):
  - `tools/`: `inspect_log.py`, `dlg_to_json.py`, `view_log.py` plus future realtime/laplist clients.

## Dependencies / Setup
- See `docs/DEPENDENCIES.md` for detailed instructions.
- Base workflow: Python 3.9+ (built-in modules only). Verify via `python --version`.
- Full system metrics (optional): install `psutil>=5.9` to enable `modules/windows_system.collect_metrics()` or other psutil-based modules.

## Merge & Config Pipeline
1. Maintain `sysadmin/params/pi_params.toml` (RasPi) und `sysadmin/params/stm_params.toml` (STM). IDs muessen eindeutig bleiben.
2. `python sysadmin/scripts/merge_params.py` -> `sysadmin/build/parameters.toml` (normalisiert, sortiert, collision-check).
3. `python sysadmin/scripts/gen_config.py` -> `sysadmin/build/config.toml` (nur `writable` Parameter erhalten Defaults).
4. Pipeline intentionally small; extend parameter sets as more signals are simulated.

## Logging Simulation
- Run via `python firmware/runtime/simulate_logging.py --cycles 100` (cycles = number of ticks at the highest requested log rate).
- Steps:
  - Load `build/parameters.toml` plus `build/log_layout.toml`. The layout selects which parameters are active, their target rates, and whether they are enabled.
  - `select_log_parameters()` matches layout entries back to the canonical parameter definitions, then `prepare_schedule()` picks a base rate (max requested Hz) and per-parameter intervals so that each signal is sampled at its requested frequency (rounded to the base-rate grid).
  - `simulate_values()` now receives a per-parameter sample index (instead of raw loop cycles) so that counters increment by 1/sample and other signals stay smooth even when decimated.
- Metadata + entries:
  - Header format `<4s B B I Q>` stores magic `DLG2`, version, entry count, log counter (unchanged).
  - Metadata block remains `<u32 length><JSON array>`, but each entry now advertises `requested_rate_hz` and the actual `log_rate_hz` achieved on the base-rate grid.
  - Entry format `<I H B B f Q>` still stores timestamp, parameter id, effective rate byte (rounded, saturated at 255), value, and absolute entry counter.
- On every run the simulator updates `firmware/state/log_counter.txt` and adds an entry to `firmware/logs/laplist.toml`.

## SysInspector Simulation & Verification
- Inspect: `python sysinspect/tools/inspect_log.py firmware/logs/<file>.dlg` prints header, metadata summary, and first samples.
- Convert: `python sysinspect/tools/dlg_to_json.py firmware/logs/<file>.dlg --output firmware/logs/<file>.json` creates a JSON representation.
- View: `python sysinspect/tools/view_log.py firmware/logs/<file>.dlg --param cpuLoadPercent --limit 25` lists timestamp/value rows (omit `--param` to list available names).
- Verify: `python sysadmin/tests/verify_counter.py --log firmware/logs/<file>.dlg --param-name testCounter` ensures the diagnostic counter is present and monotonic.
- `firmware/logs/laplist.toml` lists all recorded files (path, counter, size) for future SysInspector download logic and selective downloads.

## Orchestrated Test Run
- Execute `python sysadmin/scripts/run_example.py` to perform all steps:
  1. Export module parameters (`modules.windows_system`) into `params/pi_params.toml`.
  2. Merge parameter sources.
  3. Generate config defaults.
  4. Build the log layout.
  5. Run the logging simulator (default 50 cycles in this workflow).
  6. Inspect and convert the latest `.dlg`, then run the counter test.
- Expected console output: merge/config summaries, `Created log ...`, and a header dump similar to:
  ```
  Header: {'version': 1, 'entry_count': 250, 'log_counter': 1}
  {'ts_us': 0, 'param_id': 1, 'rate': 255, 'value': 1200.0, 'abs_counter': 1}
  ```

## Test Cases
| Test | Description | Command | Expected Result |
|------|-------------|---------|-----------------|
| Param merge | Build combined parameter list | `python sysadmin/scripts/merge_params.py` | `sysadmin/build/parameters.toml` exists, IDs sorted, success message |
| Config generation | Emit defaults for `writable` parameters | `python sysadmin/scripts/gen_config.py` | `sysadmin/build/config.toml` includes `[[config.parameters]]` blocks |
| Log layout generation | Produce enabled log subset + rates | `python sysadmin/scripts/gen_log_layout.py` | `sysadmin/build/log_layout.toml` lists each loggable parameter with `rate_hz`/`enabled` |
| Logging simulation | Produce `.dlg` and update laplist | `python firmware/runtime/simulate_logging.py --cycles 50` | `.dlg` file created, log counter increments |
| SysInspector header dump | Verify `.dlg` structure | `python sysinspect/tools/inspect_log.py firmware/logs/<file>.dlg` | Header/metadata printed, entries look plausible |
| DLG -> JSON | Convert `.dlg` to JSON | `python sysinspect/tools/dlg_to_json.py firmware/logs/<file>.dlg` | JSON sibling file created |
| View values | Print table for a parameter | `python sysinspect/tools/view_log.py firmware/logs/<file>.dlg --param cpuLoadPercent --limit 10` | Timestamp/value rows printed |
| Counter verification | Ensure diagnostic counter increments | `python sysadmin/tests/verify_counter.py --log firmware/logs/<file>.dlg --param-name testCounter` | Script reports number of verified samples |
| Orchestrated run | Run full pipeline | `python sysadmin/scripts/run_example.py` | All above steps succeed sequentially |
| Module export | Generate `pi_params` from a module | `python sysadmin/scripts/export_module_params.py --module modules.windows_system --output params/pi_params.toml` | `sysadmin/params/pi_params.toml` reflects module definitions |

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
