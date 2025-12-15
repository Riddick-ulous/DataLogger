# Function Library (Simulation Prototype)

## sysadmin/scripts/simple_toml.py  Minimal parser
| Function | Category | Description |
|----------|----------|-------------|
| `parse_value(raw: str)` | Parsing | Converts literals (bool/int/float/quoted string) into Python types. |
| `_ensure_container(root: dict, path: str)` | Helpers | Builds nested dict structure for table paths (`a.b`). Returns parent dict + final key. |
| `loads(text: str) -> dict` | Parser | Reads a small TOML subset (tables + table arrays) and returns a nested dict. |
| `load(path: Path) -> dict` | IO | Convenience wrapper reading a file and calling `loads`. |

## sysadmin/scripts/merge_params.py  Parameter merge
| Function | Category | Description |
|----------|----------|-------------|
| `load_params(path)` | IO | Reads TOML via `simple_toml` and returns `parameters` list. |
| `normalize(entry)` | Normalization | Applies defaults for optional fields (`unit`, `category`, flags). |
| `write_parameters(params, destination)` | Serialization | Emits consolidated TOML sorted by ID. |
| `main()` | CLI | Parses arguments, loads pi + stm, checks ID collisions, writes `build/parameters.toml`. |

## sysadmin/scripts/gen_config.py  Config generator
| Function | Category | Description |
|----------|----------|-------------|
| `load_parameters(path)` | IO | Reads `build/parameters.toml`. |
| `format_value(value)` | Formatting | Maps bools to `true/false`, leaves numeric values as-is. |
| `main()` | CLI | Filters `writable` parameters and writes `[[config.parameters]]` blocks to `build/config.toml`. |

## sysadmin/scripts/gen_log_layout.py  Log layout generator
| Function | Category | Description |
|----------|----------|-------------|
| `load_parameters(path)` | IO | Loads merged parameters from `build/parameters.toml`. |
| `append_entry(lines, param)` | Serialization | Emits TOML snippets (`[[log.parameters]]`) containing id, name, rate, enabled flag, and provenance info. |
| `main()` | CLI | Filters `loggable` parameters, writes `build/log_layout.toml` with default `rate_hz` values. |

## sysadmin/scripts/deploy_project.py  Build & deploy
| Function | Category | Description |
|----------|----------|-------------|
| `run_build()` | Workflow | Executes Export/Merge/Config/Loglayout commands in order. |
| `copy_artifacts(project_name, destination)` | IO | Copies `parameters/config/log_layout` into `firmware/artefacts/active`, returns metadata. |
| `write_device_info(project_name, artifacts_meta, device_name, device_id)` | Metadata | Writes `firmware/state/device_info.json` with hash and slot info. |
| `main()` | CLI | Handles `--project/--skip-build/--device-*` arguments and prints status. |

## sysadmin/scripts/discover_devices.py  Discovery mock
| Function | Category | Description |
|----------|----------|-------------|
| `load_device_info(path)` | IO | Reads `device_info.json`. |
| `print_summary(info)` | Presentation | Prints human-friendly summary (hash, slots, artifacts). |
| `main()` | CLI | Supports `--json` output or summary mode. |

## sysadmin/scripts/export_module_params.py  Module exporter
| Function | Category | Description |
|----------|----------|-------------|
| `serialize(entry)` | Formatting | Converts a parameter dict to TOML snippet, filling defaults. |
| `main()` | CLI | Imports a module (e.g. `modules.windows_system`), reads `PARAMETERS`, and writes a TOML file supplied via `--output`. |

## firmware/runtime/simulate_logging.py  Logging simulator
| Function | Category | Description |
|----------|----------|-------------|
| `load_parameters(path)` | IO | Loads the canonical parameter list from `build/parameters.toml`. |
| `load_log_layout(path)` | IO | Reads `build/log_layout.toml` and returns layout entries. |
| `select_log_parameters(params, layout)` | Planning | Matches layout entries back to canonical params, applying requested rates. |
| `prepare_schedule(selected)` | Scheduler | Derives a base rate (max requested Hz) and interval counters so each parameter logs at its requested rate (rounded). |
| `load_config(path)` | IO | Reads default values from `config.toml`. |
| `next_log_counter(path)` | State | Maintains persistent log counter (`build/log_counter.txt`). |
| `simulate_values(param, sample_index)` | Signals | Generates synthetic traces (sin/cos/toggle) keyed to per-parameter sample indices. |
| `write_log(selected, base_rate_hz, output_dir, counter_path, cycles)` | Logger | Packs header, metadata (with requested/actual rates), and entries derived from the current schedule. |
| `update_laplist(logfile, laplist, log_counter)` | Metadata | Appends a block to `logs/laplist.toml` with path, counter, size. |
| `main()` | CLI | Connects all steps, parses CLI arguments. |

## sysinspect/tools/inspect_log.py  Log inspection
| Function | Category | Description |
|----------|----------|-------------|
| `read_log(path)` | Parser | Reads `.dlg`, validates magic/header, parses embedded metadata + entries. |
| `main()` | CLI | Argument parsing plus printing header and first entries. |

## sysinspect/tools/dlg_to_json.py  Log conversion
| Function | Category | Description |
|----------|----------|-------------|
| `convert(log_path, output)` | Conversion | Reads `.dlg` and writes JSON (`header`, `metadata`, `entries`). |
| `main()` | CLI | Parses arguments (`--output`) and calls `convert`. |

## sysinspect/tools/view_log.py - CLI viewer
| Function | Category | Description |
|----------|----------|-------------|
| `load_log(path)` | Parser | Loads header, metadata map, and entries. |
| `print_entries(meta_map, entries, filter_name, limit)` | Presentation | Prints timestamp/value rows, optionally filtered. |
| `main()` | CLI | Provides `--param`/`--limit` to inspect logs interactively. |

## sysadmin/scripts/run_example.py  Orchestrator
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | Workflow | Runs `deploy_project.py` (build + copy) -> firmware simulate -> sysinspect inspect/convert -> verify counter. |

## sysadmin/modules/windows_system
| Function | Category | Description |
|----------|----------|-------------|
| `PARAMETERS` | Data | List of parameter dictionaries (CPU load, temperature, memory, disk). Used by `export_module_params.py`. |
| `collect_metrics()` | Data acquisition | Uses `psutil` to gather actual Windows system stats. Raises informative error if `psutil` is missing. |

## sysadmin/tests/verify_counter.py
| Function | Category | Description |
|----------|----------|-------------|
| `load_params(path)` | IO | Reads parameter TOML to map ids to names. |
| `read_log(path)` | Parser | Reads header/metadata/entries similar to the inspection tool. |
| `verify_counter(entries, param_id)` | Validation | Ensures the specified parameter increments monotonically (0..n-1). |
| `main()` | CLI | Parses arguments and executes the verification. |

## sysinspect/tools/laplist_utils.py  Laplist helper
| Function | Category | Description |
|----------|----------|-------------|
| `load_laplist(path)` | IO | Parses TOML laplist and returns the list of log entries. |
| `format_entry(entry)` | Formatting | Renders a single lap entry string with counter/path/size. |

## sysinspect/tools/list_laps.py  Laplist viewer
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Lists lap entries with indices using `laplist_utils`. |
| *(option)* | CLI | `--clean-missing` removes entries whose files were deleted and rewrites the laplist. |

## sysinspect/tools/download_logs.py  Downloader
| Function | Category | Description |
|----------|----------|-------------|
| `choose_entries(entries, mode)` | UI | Interactive selection or auto-select latest/all. |
| `copy_log(entry, destination)` | IO | Copies `.dlg` (+`.json` if present) into `sysinspect/logs/<device>/`. |
| `main()` | CLI | Glues laplist loading, selection, and copying together. |

## sysinspect/tools/inspect_local.py  Interactive inspector
| Function | Category | Description |
|----------|----------|-------------|
| `list_logs(log_dir)` | IO | Returns sorted `.dlg` files from a directory. |
| `prompt_selection(logs)` | UI | Prompts for a log index; returns the chosen path or `None`. |
| `main()` | CLI | Provides `--logs-dir`/`--auto-latest` and shells out to `inspect_log.py` for the selected file. |

Use this list as a reference for the current prototype APIs. Extend it when new modules (streamers, GUIs, STM tooling) are added.
