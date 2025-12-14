# Implementation Status - Simulation Prototype

## Overview
- Goal: end-to-end flow from parameter sources to a generated `.dlg` log without hardware.
- Components: parameter sources (`params/pi_params.toml`, `params/stm_params.toml`), merge/config scripts, logging simulator, PC-tool simulator, orchestration helper.
- Result: `python scripts/run_example.py` builds `build/parameters.toml`, `build/config.toml`, generates a sample log under `logs/`, and prints header plus the first entries.

## Repository Structure
- `params/`: editable sources (`pi_params.toml`, `stm_params.toml`).
- `scripts/`:
  - `simple_toml.py`: lightweight TOML parser (only required subset).
  - `merge_params.py`: merges pi + stm into `build/parameters.toml`.
  - `gen_config.py`: collects `writable` parameters into `build/config.toml`.
  - `gen_log_layout.py`: filters loggable parameters into `build/log_layout.toml` with requested rates/enabled flags.
  - `run_example.py`: runs merge -> config -> simulation -> inspection.
  - `export_module_params.py`: imports a user module (`--module modules.windows_system`) and exports its `PARAMETERS` list into a TOML file (e.g. `params/pi_params.toml`).
- `runtime/simulate_logging.py`: produces `.dlg` header + metadata + entries, simulates signals, maintains `build/log_counter.txt` and `logs/laplist.toml`.
- `pc_tool_sim/inspect_log.py`: reads `.dlg` (header + metadata + entries) and prints sample values.
- `pc_tool_sim/dlg_to_json.py`: converts `.dlg` into JSON (`header`, `metadata`, `entries`) for further analysis.
- `pc_tool_sim/view_log.py`: interactive viewer to list parameters and print value rows (optional `--param` filter).
- `tests/verify_counter.py`: parses `.dlg` and asserts that the `testCounter` parameter increments monotonically.
- `build/`: contains generated `parameters.toml`, `config.toml`, `log_layout.toml`, `log_counter.txt`.
- `logs/`: holds generated `.dlg` files and `laplist.toml`.

## Dependencies / Setup
- See `DEPENDENCIES.md` for detailed instructions.
- Base workflow: Python 3.9+ (built-in modules only). Verify via `python --version`.
- Full system metrics (optional): install `psutil>=5.9` to enable `modules.windows_system.collect_metrics()` or other psutil-based modules.

## Merge & Config Pipeline
1. Maintain `params/pi_params.toml` (RasPi) and `params/stm_params.toml` (STM). IDs must remain unique.
2. `python scripts/merge_params.py` -> `build/parameters.toml` (normalized, sorted, collision-checked).
3. `python scripts/gen_config.py` -> `build/config.toml` (only `writable` entries receive defaults).
4. Pipeline intentionally small; extend parameter sets as more signals are simulated.

## Logging Simulation
- Run via `python runtime/simulate_logging.py --cycles 100` (cycles = number of ticks at the highest requested log rate).
- Steps:
  - Load `build/parameters.toml` plus `build/log_layout.toml`. The layout selects which parameters are active, their target rates, and whether they are enabled.
  - `select_log_parameters()` matches layout entries back to the canonical parameter definitions, then `prepare_schedule()` picks a base rate (max requested Hz) and per-parameter intervals so that each signal is sampled at its requested frequency (rounded to the base-rate grid).
  - `simulate_values()` now receives a per-parameter sample index (instead of raw loop cycles) so that counters increment by 1/sample and other signals stay smooth even when decimated.
- Metadata + entries:
  - Header format `<4s B B I Q>` stores magic `DLG2`, version, entry count, log counter (unchanged).
  - Metadata block remains `<u32 length><JSON array>`, but each entry now advertises `requested_rate_hz` and the actual `log_rate_hz` achieved on the base-rate grid.
  - Entry format `<I H B B f Q>` still stores timestamp, parameter id, effective rate byte (rounded, saturated at 255), value, and absolute entry counter.
- On every run the simulator updates `build/log_counter.txt` and adds an entry to `logs/laplist.toml`.

## PC-Tool Simulation & Verification
- Inspect: `python pc_tool_sim/inspect_log.py logs/<file>.dlg` prints header, metadata summary, and first samples.
- Convert: `python pc_tool_sim/dlg_to_json.py logs/<file>.dlg --output logs/<file>.json` creates a JSON representation.
- View: `python pc_tool_sim/view_log.py logs/<file>.dlg --param cpuLoadPercent --limit 25` lists timestamp/value rows (omit `--param` to list available names).
- Verify: `python tests/verify_counter.py --log logs/<file>.dlg --param-name testCounter` ensures the diagnostic counter is present and monotonic.
- `logs/laplist.toml` lists all recorded files (path, counter, size) for future SysInspector download logic.

## Orchestrated Test Run
- Execute `python scripts/run_example.py` to perform all steps:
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
| Param merge | Build combined parameter list | `python scripts/merge_params.py` | `build/parameters.toml` exists, IDs sorted, success message |
| Config generation | Emit defaults for `writable` parameters | `python scripts/gen_config.py` | `build/config.toml` includes `[[config.parameters]]` blocks |
| Log layout generation | Produce enabled log subset + rates | `python scripts/gen_log_layout.py` | `build/log_layout.toml` lists each loggable parameter with `rate_hz`/`enabled` |
| Logging simulation | Produce `.dlg` and update laplist | `python runtime/simulate_logging.py --cycles 50` | `.dlg` file created, log counter increments |
| PC inspection | Verify `.dlg` structure | `python pc_tool_sim/inspect_log.py logs/<file>.dlg` | Header/metadata printed, entries look plausible |
| DLG -> JSON | Convert `.dlg` to JSON | `python pc_tool_sim/dlg_to_json.py logs/<file>.dlg` | JSON sibling file created |
| View values | Print table for a parameter | `python pc_tool_sim/view_log.py logs/<file>.dlg --param cpuLoadPercent --limit 10` | Timestamp/value rows printed |
| Counter verification | Ensure diagnostic counter increments | `python tests/verify_counter.py --log logs/<file>.dlg --param-name testCounter` | Script reports number of verified samples |
| Orchestrated run | Run full pipeline | `python scripts/run_example.py` | All above steps succeed sequentially |
| Module export | Generate `pi_params` from a module | `python scripts/export_module_params.py --module modules.windows_system --output params/pi_params.toml` | `params/pi_params.toml` reflects module definitions |

## Next Steps
- Implement real TLV/JSON-Line streamers once the communication layer is ready.
- Replace demo STM params with actual exports generated from firmware.
- Layer the real SysAdmin/SysInspector GUIs on top of these scripts to provide visualization and control.

## Example User Module
- `modules/windows_system.py` declares system metrics plus a diagnostic `testCounter` parameter and exposes `collect_metrics()` (uses `psutil` when available).
- Export workflow:
  1. `python scripts/export_module_params.py --module modules.windows_system --output params/pi_params.toml`
  2. Run `python scripts/run_example.py` to regenerate merged parameters/logs.
- The simulator now recognizes these parameter names and synthesizes plausible traces (sin/cos/random noise, incremental counter). Later, the runtime can call `collect_metrics()` to push real measurements when `psutil` is installed on Windows.
- Because each `.dlg` embeds the metadata JSON, the log remains self-describing even without `parameters.toml`.
