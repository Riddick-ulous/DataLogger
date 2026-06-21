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
| `copy_artifacts(project_name, destination, project_root)` | IO | Copies `parameters/config/log_layout` plus optional `artefacts/synthetic_signals.toml` and `artefacts/stm_io_config.toml` into `<device-root>/artefacts/active`, returns metadata. |
| `write_device_info(project_name, artifacts_meta, device_name, device_id)` | Metadata | Writes `<device-root>/state/device_info.json` with hash and slot info. |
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

## sysadmin/scripts/can_dbc_import.py  DBC import helpers
| Function | Category | Description |
|----------|----------|-------------|
| `parse_dbc_file(path)` | Parsing | Prefers `cantools`, otherwise falls back to a minimal built-in DBC parser for BO_/SG_/VAL_/selected BA_ lines. |
| `extract_dbc_nodes(path)` | Parsing | Collects DBC nodes from `BU_`, `BO_` transmitters and `SG_` receivers for UI local-node selection. |
| `build_can_config(existing, local_node=...)` | Normalization | Builds the stable Phase-5 CAN config while preserving user-maintained override sections. |
| `apply_role_derivation(model, can_config)` | Role model | Derives `rx_observable` / `tx_capable` from `local_node`, receivers and overrides. |
| `build_signal_catalog(model, source_file, local_node)` | Normalization | Produces the runtime-friendly CAN message/signal catalog. |
| `build_merged_signal_catalog(model_entries, primary_local_node=..., registry=...)` | Normalization | Merges enabled DBC registry entries, keeps channel IDs message-scoped, and scopes duplicated signal parameter aliases instead of rejecting valid duplicates. |
| `build_routing_config(signal_catalog, can_config)` | Routing | Produces reduced STM routing (`rx_routes`, `tx_allow`) with resource-limit checks. |
| `import_dbc_into_project(project_root, dbc_path, local_node)` | Workflow | Copies the DBC into the project artefacts directory, updates `dbc_registry.toml`, and regenerates the Phase-5 CAN artefacts. |
| `rebuild_can_artifacts_from_registry(project_root)` | Workflow | Regenerates `can_signal_catalog.toml`, `can_config.toml`, and `can_routing_config.toml` from enabled registry entries. |
| `set_dbc_enabled(project_root, dbc_id, enabled)` | Workflow | Enables/disables one registry entry and rebuilds generated CAN artefacts. |
| `remove_dbc_from_project(project_root, dbc_id, delete_file=False)` | Workflow | Removes one registry entry, optionally deletes the copied DBC, and rebuilds generated CAN artefacts. |
| `list_dbc_files(project_root)` | IO | Returns the current `dbc_registry.toml` entries for display/TUI hooks. |

## sysadmin/scripts/import_dbc.py  DBC import CLI
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Imports a DBC, lists/rebuilds registry-managed CAN artefacts, enables/disables/removes registry entries, and prints text or JSON summaries. |

## sysadmin/core/channel_catalog.py  Project channel catalog
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `Channel` | Model | GUI/CLI-facing channel record with source, category, CAN metadata, readability/writability, quality support and widget hints. |
| `ChannelCatalog` | Model | Project-scoped channel collection with filtering by source/category/RX/TX/search/network/DBC id. |
| `load_channel_catalog(project_root)` | IO | Builds channels from normalized CAN artefacts, STM IO config and parameter metadata without parsing DBC files directly. |

## sysadmin/core/live_layout.py  Project live layout model
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `LiveLayout`, `LayoutPage`, `LayoutWidget` | Model | Persistent project layout model stored as `projects/<project>/artefacts/live_layout.toml`. |
| `load_layout(project_root)` / `save_layout(project_root, layout)` | IO | Loads and saves the project live layout artefact. |
| `add_widget(...)`, `remove_widget(...)`, `move_widget(...)`, `update_widget_type(...)` | Editing | Testable layout editing operations used by GUI and tests. |
| `validate_layout(layout, channel_catalog)` | Validation | Reports missing channels, invalid widget types and control widgets on non-writable channels. |

## sysadmin/core/dbc_can_workspace.py  DBC/CAN workspace controller
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `DbcCanWorkspaceController` | Controller | Testable backend for the PySide workspace: DBC import/list/enable/disable/remove/rebuild, channel filtering, live-layout edits, artefact status and grouped push. |
| `WorkspaceActionResult` | Model | Stable result object used by GUI actions to keep success/error/warnings visible. |
| `artifact_status()` | Validation | Reports required workflow artefacts, missing files, legacy registry state and rebuild readiness. |
| `push_artifacts()` | Workflow | Calls the grouped DBC/CAN/live artefact push without duplicating the CLI copy logic. |

## sysadmin/core/project_artifacts.py  Project artefact workflow
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `build_and_push_project_artifacts(...)` | Workflow | Textual UI backend for `Build & Push Project Artefacts`: build, rebuild CAN when possible, skip legacy rebuilds safely, and push config/DBC/CAN/live/log artefacts via the network path. |
| `BuildPushResult` | Model | Captures pushed files, warnings and errors for visible Textual UI status/log output. |

## sysadmin/scripts/dbc_browser.py  DBC registry browser CLI
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Thin browser/management wrapper around the existing DBC registry import/rebuild/enable/disable/remove functions. |

## sysadmin/scripts/channel_browser.py  Channel browser CLI
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Lists project channels with filters for source, category, RX/TX, writable/readable, search, network and DBC id. |

## sysadmin/live/live_gui.py  PySide6 live GUI
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `DashboardWindow` | GUI | Live stream dashboard. With `--project-root`, shows channel browser on the left, active project live layout in the center and widget properties on the right. |
| `ProjectValueWidget` | GUI | First-pass numeric/gauge/graph/table display widget for project layout channels with quality text. |
| `ProjectControlWidget` | GUI | Writable-channel control widget that calls the existing `can_set_signal` device-control path. |

## sysadmin/live/dbc_can_workspace.py  DBC/CAN Workspace
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `DbcCanWorkspaceWindow` | GUI | Experimental PySide6 workspace kept for inspiration/debug. Primary DBC workflow is the Textual DBC Manager. |
| `DbcImportDialog` | GUI | File-picker import dialog for `.dbc`, `local_node` and optional stable `id`; results stay visible after import. |
| `main()` | CLI | Opens the workspace and supports `--tab`, `--channel-filter can` and `--import-dialog` for TUI routing. |

## sysadmin/tui/bios_app.py  Textual SysAdmin UI
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `DbcManagerScreen` | Textual UI | Primary DBC manager with registry table, import path/native file picker, local-node dropdown from `extract_dbc_nodes`, manual node override, enable/disable/remove and rebuild. |
| `DbcFileBrowserScreen` | Textual UI | Modal `.dbc` file browser fallback used when the native picker is unavailable. |
| `DbcDirectoryTree` | Textual UI | Fallback directory tree filter that shows folders and `.dbc` files only. |
| `ChannelBrowserScreen` | Textual UI | Separate visible channel catalog browser for CAN, STM, runtime, Raspberry/system and simulation channels. |
| `_build_push_project_artifacts()` | Textual UI | Runs the consolidated build/rebuild/push workflow and writes pushed files, warnings and errors to the UI log. |

## sysadmin/scripts/push_artifacts.py  Artefact push helpers
| Function | Category | Description |
|----------|----------|-------------|
| `push_project_artifacts(device_root, project_root)` | Workflow | Copies the standard DBC/CAN/live workflow artefacts to `<device-root>/artefacts/active`. |
| `--can-all` | CLI flag | Copies CAN catalog/config/routing plus optional DBC registry/files into `artefacts/active`. |
| `--live-layout` | CLI flag | Copies project `artefacts/live_layout.toml` into `artefacts/active`. |
| `--all-project-artifacts` | CLI flag | Copies STM IO, CAN/DBC and live layout project artefacts for local debug workflows. |

## firmware/runtime/simulate_logging.py  Logging simulator
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Dünner Wrapper, der die Funktionen aus `logger_core` orchestriert (Artefakt-Lader, Scheduler, Writer, Laplist-Update). |

## firmware/runtime/logger_core/metrics.py  Metrics helpers
| Function | Category | Description |
|----------|----------|-------------|
| `configure_synthetic_signals(path)` | Config | Loads `synthetic_signals.toml` from the artefact directory (if present) so simulator/runtime can override the fallback curves. |
| `configure_telemetry_state_file(path)` | Config | Points STM-produced parameters at the latest `stm_telemetry.json` written by the SPI telemetry bridge. |
| `register_param_override(name, provider)` | Runtime | Registers firmware-level overrides (e.g. `bLogManual`, `logState`). |
| `simulate_synthetic_values(param, sample_index)` | Fallback | Uses the configured synthetic profile (or the built-in defaults) when no live metrics are available. |
| `resolve_param_value(param, entry, metrics, sample_index)` | Sampling | Picks the final value per parameter. STM32 producer sources read `stm_telemetry.json` and fall back only to the parameter default; local runtime parameters can still use metrics or synthetic fallback. |

## firmware/runtime/spi_comm CAN helpers
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `CanFrame` | Data model | Raw classic CAN / CAN-FD frame with ID, EXT/FD/BRS/ESI flags, DLC validation, payload bytes, timestamp and direction metadata. |
| `encode_can_batch()` / `decode_can_batch()` | Protocol | Compact explicit raw-frame batch encoding used inside SPI1 data payloads. |
| `VirtualCanBus` | Simulation | STM-edge virtual CAN/CAN-FD bus with RX/TX queues, loopback, overflow policies and status counters. |
| `VirtualCanNode` | Simulation | Deterministic simulated bus participant for periodic frames and request/response traffic. |
| `CanTrafficRecorder` | Monitoring | FIFO/rotated JSONL event tap for `state/system_logs/can0.log`. |
| `StmControlClient.get_can_status()` | SPI0_CONTROL | Reads CAN capability/status from the STM side. |
| `StmControlClient.apply_can_routing_config()` | SPI0_CONTROL | Sends the reduced active CAN routing config to the STM side. |
| `StmControlClient.get_can_routing_status()` | SPI0_CONTROL | Reads the currently active STM routing hash and route counts. |
| `StmDataClient.read_can_rx_batch()` | SPI1_DATA | Reads raw CAN/CAN-FD frames received by STM. |
| `StmDataClient.write_can_tx_batch()` | SPI1_DATA | Sends raw CAN/CAN-FD frames from Raspberry to STM/bus. |

## firmware/runtime/can_processing/artifacts.py  Phase-5 artefact loaders
| Function | Category | Description |
|----------|----------|-------------|
| `default_can_signal_catalog()` | Defaults | Returns an empty normalized CAN signal catalog structure. |
| `default_can_config()` | Defaults | Returns a default Phase-5 CAN runtime config scaffold. |
| `default_can_routing_config()` | Defaults | Returns a default reduced STM routing config scaffold. |
| `load_can_signal_catalog(artefact_dir)` | IO | Loads `can_signal_catalog.toml` and annotates it with path/existence/hash metadata. |
| `load_can_config(artefact_dir)` | IO | Loads `can_config.toml` and annotates it with path/existence/hash metadata. |
| `load_can_routing_config(artefact_dir)` | IO | Loads `can_routing_config.toml` and annotates it with path/existence/hash metadata. |
| `load_can_artifact_bundle(artefact_dir)` | Integration | Returns the three Phase-5 artefacts plus stable hashes and `local_node` for runtime/status use. |

## firmware/runtime/can_processing/routing.py  STM routing model
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `CanRoutingConfig` | Model | Immutable reduced routing model for STM-facing RX/TX routing decisions. |
| `build_routing_config(data)` | Normalization | Builds the runtime routing model from the loaded artefact structure. |
| `build_routing_config_from_transport(data)` | Protocol | Builds the same routing model from the SPI control payload used for STM apply. |

## firmware/runtime/can_processing/message_lookup.py  Runtime message lookup
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `CanMessageLookup` | Lookup | Maps `(network, can_id, extended, fd_format)` to normalized runtime message definitions. |
| `build_message_lookup(signal_catalog)` | Normalization | Converts the TOML signal catalog into runtime message/signal definition objects. |

## firmware/runtime/can_processing/signal_decoder.py  Runtime signal decode
| Function | Category | Description |
|----------|----------|-------------|
| `decode_can_frame(frame, message, timestamp=...)` | Decode | Decodes one raw CAN/CAN-FD frame into normalized decoded signal objects, including factor/offset and validity handling. |

## firmware/runtime/can_processing/parameter_store.py  CAN parameter store
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `CanParameterStore` | State | Thread-safe in-memory CAN parameter store with timeout policies and persisted JSON state output. |
| `get_live_values(...)` | Live | Returns signal values with `valid`, `quality`, `source`, `age_ms`, and raw CAN context for live consumers. |

## firmware/runtime/can_processing/runtime_bridge.py  CAN RX bridge
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `CanRuntimeBridge` | Integration | Polls `READ_CAN_RX_BATCH`, decodes frames via the catalog lookup, updates the CAN parameter store, and tracks runtime counters/errors. |

## firmware/runtime/can_processing/signal_encoder.py  CAN TX/RX frame encoder
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `build_message_payload(...)` | Encode | Encodes physical signal values from the normalized catalog into a raw CAN/CAN-FD payload. |
| `build_message_frame(...)` | Encode | Builds a validated raw `CanFrame` from a normalized message definition and signal values. |
| `CanSignalEncodeError` | Errors | Raised when values are out of range, not encodable, or the payload/DLC does not fit. |

## firmware/runtime/can_processing/tx_message_state.py  TX message state
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `CanTxMessageState` | State | Holds last-known TX signal values per message and merges config defaults / catalog defaults / keep-last state into a complete frame build. |
| `CanTxStateError` | Errors | Raised when a full TX message can not be built from defaults and current state. |

## firmware/runtime/can_processing/tx_control.py  Controlled TX path
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `CanTxControl` | Integration | Validates `tx_capable`, `tx_enable`, min/max, choices and rate-limit, then sends the resulting raw frame through the existing SPI1 data path. |
| `set_can_signal(network, message, signal, value)` | Control | Public TX API for signal-oriented writes above the raw CAN routing layer. |

## firmware/runtime/can_processing/dbc_rx_simulator.py  DBC-backed RX simulation
| Function/Class | Category | Description |
|----------------|----------|-------------|
| `DbcRxSimulator` | Simulation | Generates RX-observable raw CAN/CAN-FD frames from the normalized catalog using constant/counter/ramp/random/sine profiles. |
| `step(now_s=...)` | Simulation | Deterministic tick API that emits due frames without requiring a blocking background thread in tests. |

## sysadmin/scripts/can_monitor.py  CAN monitor
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Network/session-based CAN monitor with `--once`, live terminal mode, `--error-only`, and debug-only `--local-files`. |

## sysadmin/scripts/device_control.py  CAN signal control
| Function | Category | Description |
|----------|----------|-------------|
| `can_set_signal` | CLI action | Sends a signal-oriented CAN TX request over the existing device control/session/network path instead of writing raw frames directly to the simulator. |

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
| `main()` | CLI | Loads laplists, pauses logging via the control channel, copies files, and resumes logging (use `--no-control` to skip pausing). |

## sysinspect/tools/inspect_local.py  Interactive inspector
| Function | Category | Description |
|----------|----------|-------------|
| `list_logs(log_dir)` | IO | Returns sorted `.dlg` files from a directory. |
| `prompt_selection(logs)` | UI | Prompts for a log index; returns the chosen path or `None`. |
| `main()` | CLI | Provides `--logs-dir`/`--auto-latest` and shells out to `inspect_log.py` for the selected file. |

## firmware/runtime/logger_core package
| Module | Description |
|--------|-------------|
| `artefacts.py` | `load_parameters`, `load_log_layout`, `load_config`, `build_gain_offset_map` – kapseln den Zugriff auf TOML-Artefakte. |
| `scheduler.py` | `select_log_parameters`, `prepare_schedule` – planen Sampling-Intervalle und Metadaten. |
| `metrics.py` | `MetricsSampler`, `resolve_metrics_provider`, `simulate_synthetic_values`, `resolve_param_value` – abstrahiert psutil/Synthese. |
| `writer.py` | `write_log`, `build_metadata`, `apply_gain_offset` – erzeugt `.dlg`-Dateien inklusive Header/Metadaten. |
| `state.py` | `next_log_counter`, `update_laplist` – persistenter Counter + Laplist-Anhang. |

## firmware/runtime/bootloader.py
| Function | Category | Description |
|----------|----------|-------------|
| `Bootloader.stage_package(payload, sha, label)` | Validation | Prüft SHA-256 und verschiebt Pakete ins Staging. |
| `Bootloader.apply_runtime_package(package)` | Runtime update | Entpackt Zip-Pakete, leert `runtime/` und kopiert neuen Inhalt hinein (inkl. Log-Eintrag). |

## firmware/runtime/network_receiver.py
| Function | Category | Description |
|----------|----------|-------------|
| `DeviceContext` | State | Enthält Device-Root, Bootloader und Inbox-Verzeichnisse. |
| `TransferRequestHandler` | Networking | TCP-Handler, der JSON-Header (`command=put`) liest, Dateien empfängt, Hash prüft und sie in die Zielordner oder Bootloader übergibt. |
| `DeviceServer` | Runner | Thin Wrapper um `socketserver.ThreadingTCPServer`. |
| `main()` | CLI | Startet den Receiver (`--device-root`, `--host`, `--port`). |

## sysadmin/scripts/push_via_network.py
| Function | Category | Description |
|----------|----------|-------------|
| `create_zip_from_dir(path)` | Packaging | Packt ein Verzeichnis (z. B. `projects/PICU_A100/firmware/runtime`) in ein temporäres Zip für Runtime-Updates. |
| `push_file(host, port, target, path, remote)` | Networking | Sendet Header + Datei, wartet auf Receiver-Response. |
| `main()` | CLI | Stellt `--file`/`--zip-dir` + `--target` zur Verfügung, löst Host/Port optional über `--device` aus `findsys_devices.toml` und hängt automatisch die Session-Credentials aus `sysadmin/state/device_sessions.toml` an. |

## sysadmin/scripts/session_state.py
| Function | Category | Description |
|----------|----------|-------------|
| `load_key_entries(path)` | IO | Reads `device_keys.toml` and returns stored slot credentials. |
| `find_key_entry(device_id, slot=None)` | Lookup | Finds the matching entry for a device/slot combination. |
| `get_session(device_id)` | Lookup | Reads `device_sessions.toml` and returns the cached session token. |
| `set_session(device_id, session, host, port)` | IO | Stores slot/client plus the resolved host/port (used for watchdog heartbeats). |
| `clear_session(device_id)` | IO | Removes the stored session when disconnecting. |
| `load_foreign_slots(path)` | Lookup | Returns the cached slot owners pulled from the latest FindSys snapshot. |
| `store_foreign_slots(entries, path)` | IO | Writes the `foreign_slots` section based on the registry output so UIs can warn about conflicts. |

## sysadmin/scripts/sysadmin_menu.py
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Startet ein interaktives Menü für häufige Aufgaben (Deploy, Bootloader-Sync, Power-On, FindSys, Netzwerk-Push, Simulator). |
| `run_command()`/`quote_cmd()` | Helpers | Einheitliche Ausführung + Logging der aufgerufenen Skripte. |
| Menü-Aktionen | Wrappers | Nutzen bestehende Skripte (`sync_bootloader.py`, `power_on.py`, `findsys.py`, `push_via_network.py`, `simulate_logging.py` usw.) mit vorkonfigurierten Parametern. |

## sysadmin/scripts/findsys.py
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Startet Registry + Discovery-Listener (`--listen/--port`), aktualisiert `sysadmin/state/findsys_devices.toml` und rendert eine Live-Tabelle. `--devices-dir` kann gesetzt werden, um zusätzlich lokale Sandboxes zu scannen. |

## sysadmin/scripts/sync_bootloader.py
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Kopiert eine Runtime (Default `projects/PICU_A100/firmware/runtime`, override via `--source-runtime`) in eine Device-Sandbox (`devices/<name>/runtime`). |

## sysadmin/scripts/new_project.py
| Function | Category | Description |
|----------|----------|-------------|
| `main()` | CLI | Legt unter `projects/<Name>/` einen neuen Workspace an (Artefakte, Runtime-Kopie, `project.toml`). |
| `copy_directory()` | IO | Kopiert `projects/<template>/firmware/runtime` (optional ohne User-Module). |
| `write_project_manifest()` | Metadata | Schreibt `project.toml` mit Beschreibung, Artefakt-Referenzen und Flags. |

## findsys/service.py
| Function | Category | Description |
|----------|----------|-------------|
| `FindSysRegistry` | State | Aggregiert Discovery-Pakete (optional lokale Sandbox-Scans) und schreibt `sysadmin/state/findsys_devices.toml`. |
| `DiscoveryListener` | Networking | UDP-Multicast/Broadcast Listener (Defaults from `sysadmin/state/findsys_config.toml`, previously `239.42.0.1:42042`), ruft `registry.update_from_packet`. |
| `monitor_loop` | Workflow | Aktualisiert Registry aus Discovery (und optional lokalen Scans) und rendert Tabelle im Terminal. |
| `find_device()` | Lookup | Liest `sysadmin/state/findsys_devices.toml` und findet einen Eintrag per Alias oder Device-ID (für CLI-Tools). |
| `summarize_slots()` | Presentation | Formats the slot list (free count + in-use labels) for the console view and registry. |

## firmware/runtime/connection_state.py
| Function | Category | Description |
|----------|----------|-------------|
| `load_hardconfig(device_root)` | IO | Reads slot/key definitions from `state/hardconfig.toml`. |
| `merged_slots(device_root)` | Helpers | Combines static slot definitions with the current connection state for discovery/monitoring. |
| `reserve_slot(device_root, slot, client_id, key)` | Control | Validates the key, marks the slot as occupied, and issues a session token. |
| `release_slot(device_root, slot, token)` | Control | Clears a session if the provided token matches. |
| `validate_session(device_root, slot, token)` | Control | Ensures that incoming `put`/control commands originate from the active session. |

## firmware/runtime/runtime_state.py
| Function | Category | Description |
|----------|----------|-------------|
| `load_runtime_state(device_root)` | IO | Reads/merges `state/runtime_state.toml` with defaults. |
| `save_runtime_state(device_root, state)` | IO | Persists the full state file. |
| `update_runtime_state(device_root, **changes)` | Helpers | Loads, patches, and writes the runtime state in one call. |

## firmware/runtime/runtime_manager.py
| Class | Description |
|-------|-------------|
| `RuntimeManager` | Background worker handling the logging loop. Tracks logging state, registers overrides for `bLogManual`/`logState`, pauses/resumes for downloads, clears logs, and exposes `start()/start_logging()/stop_logging()/pause_for_download()/resume_post_download()/clear_logs()`. |

## firmware/runtime/device_state.py
| Function | Category | Description |
|----------|----------|-------------|
| `load_device_info(device_root)` | IO | Lädt `state/device_info.json`. |
| `load_network_info(device_root)` | IO | Parst `[network]` aus `state/network.toml`. |
| `update_network_info(device_root, **changes)` | IO | Merged Aktualisierungen (IP, Port, Status) und schreibt `network.toml`. |

## firmware/runtime/discovery_sender.py
| Function | Category | Description |
|----------|----------|-------------|
| `build_payload(device_root)` | Metadata | Packt Device-ID, Alias, Projekt, Slots, Port etc. in ein JSON-Objekt. |
| `send_discovery(device_root, address, port, interval)` | Networking | Sendet Payload zyklisch als UDP (Multicast oder Broadcast). |
| `main()` | CLI | Startet den Sender (`--address`, `--port`, `--interval`). |

## firmware/runtime/power_on.py
| Function | Category | Description |
|----------|----------|-------------|
| `start_receiver(device_root, host, port)` | Runtime | Startet den Netzwerk-Receiver in einem Hintergrund-Thread und setzt `receiver_status = online`. |
| `start_discovery(device_root, address, port, interval)` | Runtime | Startet den Discovery-Sender als Thread. |
| `main()` | CLI | Simuliert das Einschalten eines Geräts (Receiver + Discovery), hält bis `Ctrl+C` und setzt den Status anschließend auf `offline`. |

Use this list as a reference for the current prototype APIs. Extend it when new modules (streamers, GUIs, STM tooling) are added.
