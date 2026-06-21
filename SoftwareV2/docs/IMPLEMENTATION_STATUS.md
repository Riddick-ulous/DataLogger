# Implementation Status - Simulation Prototype

## Overview
- Ziel: End-to-end Flow ohne Hardware – SysAdmin baut und deployt Artefakte, Firmware-Sandbox loggt, SysInspector lädt `.dlg` herunter und inspiziert sie.
- Komponenten:
  - SysAdmin (`sysadmin/…`): Parameterquellen (`params/pi_params.toml`, `params/stm_params.toml`), Module, Skripte (`export_module_params.py`, `merge_params.py`, `gen_config.py`, `gen_log_layout.py`, `deploy_project.py`, `push_artifacts.py`, `discover_devices.py`), Tests.
  - Firmware (pro Projekt unter `projects/<Name>/firmware/…`): Artefaktspeicher (`artefacts/active`), Runtime (`runtime/simulate_logging.py`), Logs (`logs/` + `laplist.toml`), State (`state/device_info.json`, `state/log_counter.txt`).
  - SysInspector (`sysinspect/tools`): CLI-Viewer (`inspect_log.py`, `view_log.py`), Konverter (`dlg_to_json.py`), Laplist-Utilities (`list_laps.py`, `download_logs.py`), Hilfsmodul (`laplist_utils.py`).
- `python sysadmin/scripts/run_example.py` führt Build + Deploy durch, startet die Firmware-Simulation (die aus `<device-root>/artefacts/active` liest), inspiziert das neueste `.dlg`, erzeugt JSON und verifiziert den Test-Counter.

## Repository Structure
- `docs/`: Architektur-, Status-, Abhängigkeits- und Funktionsdoku.
- `sysadmin/` (Build + Deployment):
  - `modules/`, `params/`, `build/`, `tests/` wie oben.
  - `scripts/`: Build/Deploy (`export_module_params.py`, `merge_params.py`, `gen_config.py`, `gen_log_layout.py`, `deploy_project.py`, `push_artifacts.py`, `sync_runtime.py`, `sync_bootloader.py`, `discover_devices.py`, `findsys.py`, `push_via_network.py`, `device_control.py`, `sysadmin_menu.py`, `new_project.py`, `run_example.py`, `simple_toml.py`).
  - `layouts/`: Live-Dashboard-Definitionen. `layout_manager.toml` fungiert als Manifest, `sysadmin_default/layout.toml` enthält Metadaten/Bindings, Pages liegen unter `sysadmin_default/pages/*.toml`, Templates unter `layouts/templates/*.toml`. `sysadmin/live/layout_runtime.py` + `scripts/layout_preview.py` laden die Layouts, erzeugen Dynamic-Table-Einträge und stellen eine textuelle Preview bereit. `sysadmin/live/live_gui.py` (PySide6) und `sysadmin/live/dummy_stream.py` dienen als GUI/Datenstrom-Stubs, bevor der echte Gerätefeed angebunden wird.
  - `layouts/`: deklarative Live-Dashboard-Definitionen (`sysadmin/layouts/sysadmin_default.toml`) plus Widget-Templates (`layouts/templates/*.toml`) und Loader (`layouts/layout_loader.py`). Das Layout beschreibt Seiten, Widgets, Container und Bindings; der Loader erzeugt daraus automatische `dynamic_table`-Einträge, sobald eine Session steht.
  - `projects/`: Projekt-Workspaces (aktuelles Beispiel `PICU_A100/` mit `project.toml`, `artefacts/...`).
- `projects/<Name>/firmware/`:
  - `artefacts/active`: per Deploy bereitgestellte TOMLs.
  - `artefacts/synthetic_signals.toml`: shapes for deterministic local fallback metrics (deploy_project copies the file into <device-root>/artefacts/active).
  - `artefacts/stm_io_config.toml`: STM-side telemetry routing plus virtual CAN/CAN-FD config, queue sizes, overflow policy, loopback, and SimNode definitions.
  - `runtime/`: modularisierter Simulator (`logger_core` Package), Bootloader (`bootloader.py`), Netzwerk-Receiver (`network_receiver.py` mit Staging/Hash-Prüfung + Control-Channel), Discovery-Sender (`discovery_sender.py`), Power-On-Helfer (`power_on.py`) sowie `runtime_manager.py`/`runtime_state.py` für die dauerhaft laufende Logger-Loop (State-Machine, `bLogManual`, `logState`). `device_state.py` kapselt das Lesen/Schreiben von `device_info.json` und `network.toml`. `live_stream.py` betreibt den JSON-Line-Streamer pro Slot (liest `state/live_layouts/*.toml`, validiert Sessions und sendet die Werte per TCP). Power-On startet Receiver + Discovery immer, den Live-Stream aber nur wenn `network.live_enabled = true` (bzw. `power_on.py --live-enabled`) gesetzt ist. Die Session-Lifetime wird ?ber `network.session_timeout_s` und `network.session_check_interval_s` gesteuert.
  - Live-Streaming writes JSON stats to <device-root>/state/system_logs/live_stream_stats.json and is started as a separate process by power_on unless --live-inline is used.
  - `spi_comm/`: STM-edge SPI layer with STM boot/heartbeat/status, STM telemetry batches, raw CAN/CAN-FD batches, virtual CAN bus, deterministic SimNode, SPI/CAN traffic logs, and network/session-safe monitors.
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
   - kopiert `parameters/config/log_layout` nach `<device-root>/artefacts/active/` und übernimmt (falls vorhanden) auch `artefacts/synthetic_signals.toml` und `artefacts/stm_io_config.toml`,
   - aktualisiert `<device-root>/state/device_info.json` (Discovery-Mock),
   - synchronisiert optional (`--skip-runtime` zum Überspringen) die Runtime nach `<device-root>/runtime/`.
3. `python sysadmin/scripts/discover_devices.py --device-root devices/local-sim` liest die Device-Info und zeigt Slots/Hashes an.

## Phase 4: STM-Edge Raw CAN/CAN-FD

- CAN/CAN-FD is modeled at the STM boundary, not as a PC-side shortcut.
- Raspberry reads STM CAN RX batches via `SPI1_DATA / READ_CAN_RX_BATCH`.
- Raspberry sends STM CAN TX batches via `SPI1_DATA / WRITE_CAN_TX_BATCH`.
- CAN status is exposed through `SPI0_CONTROL / GET_CAN_STATUS`.
- `SPI2_SERVICE` remains bootloader/service only.
- `VirtualCanBus` runs without external dependencies on Windows and supports classic CAN, CAN FD, loopback, `drop_oldest`/`drop_newest` overflow policies, and FIFO-limited `can0.log`.
- `VirtualCanNode` can generate deterministic periodic CAN/CAN-FD frames and request/response traffic.
- `sysadmin/scripts/can_monitor.py` monitors the CAN event tap over the existing network/session boundary. It does not consume productive CAN RX frames.

Open for Phase 5: config CAN, DBC import, signal mapping/routing, live GUI parameter binding, and real SocketCAN/HAL-backed CAN paths.

## Phase 5: Artefact Scaffold

- Phase 5 now has dedicated project artefacts alongside `stm_io_config.toml`:
  - `projects/PICU_A100/artefacts/can_signal_catalog.toml`
  - `projects/PICU_A100/artefacts/can_config.toml`
  - `projects/PICU_A100/artefacts/can_routing_config.toml`
- These artefacts are copied into `devices/<device>/artefacts/active/` by `deploy_project.py`. `push_artifacts.py` can also push them selectively with:
  - `--can-catalog`
  - `--can-config`
  - `--can-routing`
- Runtime-side loading now lives in `projects/PICU_A100/firmware/runtime/can_processing/artifacts.py`.
- `power_on.py` loads the active CAN artefact bundle at startup and injects its hashes/local-node metadata into the SPI comm manager status snapshot.
- The raw phase-4 CAN path remains unchanged: STM still speaks raw CAN/CAN-FD over SPI, and the new artefacts only prepare the upper-layer decode/config flow.

## Phase 5A: DBC Import and Normalized CAN Artefacts

- `sysadmin/scripts/import_dbc.py` imports a DBC into a project, copies the source file into `projects/<project>/artefacts/dbc/`, validates `local_node`, and regenerates:
  - `can_signal_catalog.toml`
  - `can_config.toml`
  - `can_routing_config.toml`
- Imported DBCs are tracked in `projects/<project>/artefacts/dbc_registry.toml`.
- Registry management is available through `import_dbc.py --list`, `--rebuild`, `--enable <id>`, `--disable <id>`, and `--remove <id>`.
- Rebuilds use enabled registry entries only and refuse to overwrite legacy CAN artefacts if no registry exists. Re-import the source DBC once to migrate such artefacts.
- The importer prefers `cantools` when available, but also contains a built-in minimal DBC parser so tests and simple workflows do not depend on runtime DBC parsing or a mandatory external package.
- `local_node` drives default role derivation:
  - transmitter == `local_node` -> `tx_capable`
  - transmitter != `local_node` and receiver match (or `observe_all=true`) -> `rx_observable`
- `can_config.toml` preserves operator-managed sections such as:
  - `role_overrides`
  - `signal_overrides`
  - `live_signals`
  - `logging_signals`
  - `tx_enable`
  - `tx_defaults`
- `ignore_messages` wins over force-rx / force-tx overrides.
- `can_routing_config.toml` is reduced STM-facing config only: network, CAN ID, frame type, RX route, TX allow.
- Import writes artefacts atomically and validates the generated TOML before replacing existing files.

Still open after 5A:
- runtime decoder / signal-to-parameter flow
- runtime encoder / TX message state
- SPI0 routing apply toward STM
- CAN-backed logging/live parameter flow
- first dedicated signal viewer / TX control workflow

## Phase 5B1: Runtime CAN RX Decode and Parameter Flow

- Runtime now loads the normalized CAN signal catalog and builds a message lookup without any DBC parser dependency.
- New runtime modules under `projects/PICU_A100/firmware/runtime/can_processing/`:
  - `models.py`
  - `message_lookup.py`
  - `signal_decoder.py`
  - `parameter_store.py`
  - `runtime_bridge.py`
- `CanRuntimeBridge` consumes raw CAN/CAN-FD batches from the existing `StmDataClient.read_can_rx_batch(...)` path, decodes signals and writes them into a thread-safe CAN parameter store.
- The parameter store persists its current state to:
  - `devices/<device>/state/stm_can_parameters.json`
- `logger_core.metrics` now has a CAN-state provider (`configure_can_state_file`, `get_can_parameter_state`) and resolves `producer_source = "stm32_can"` from that persisted store.
- Persisted CAN state carries timeout policy metadata; readers recompute age on read and mark stale values invalid instead of silently falling back to host/synthetic providers for STM/CAN parameters.
- `runtime_manager.py` and `live_stream.py` both configure the CAN state file, so logger/runtime and the separate live-stream process can see the same decoded CAN values.
- Live-stream integration is intentionally minimal: when a parameter has `producer_source = "stm32_can"`, the live stream includes `source`, `valid` and `age_ms` from the CAN state snapshot.

Still open after 5B1:
- SPI0 routing apply toward STM
- TX encoding / TX message state / TX control
- full parameter-store quality plumbing into all log/live outputs
- dedicated signal viewer / signal selection UI

## Phase 5B2: Dynamic CAN Routing Apply to STM

- `can_routing_config.toml` is now normalized into a technical runtime model before use.
- `SpiCommManager.start()` applies the active reduced routing config once over `SPI0_CONTROL`.
- New control commands:
  - `APPLY_CAN_ROUTING_CONFIG`
  - `GET_CAN_ROUTING_STATUS`
- The STM simulator activates routing atomically and exposes:
  - `active_routing_config_hash`
  - `active_routing_rx_count`
  - `active_routing_tx_count`
- Active routing now affects the raw STM-side CAN boundary:
  - only configured RX frames enter the STM RX queue
  - only configured TX frames may leave STM via `WRITE_CAN_TX_BATCH`
- The Raspberry-side runtime decode layer remains above this boundary; STM still has no DBC or signal semantics.

Still open after 5B2:
- TX message state / operator-facing TX control
- runtime-side config CAN editing flow
- DBC-driven live viewer binding
- real STM transport implementation of routing apply

## Phase 5B3/C1: TX Encoding, TX Control and DBC-Based RX Simulation

- Runtime now has a CAN signal encoder above the raw STM/CAN routing boundary.
- TX signal writes are assembled through a message-state layer:
  - defaults from `can_config.toml`
  - optional `default_value` from the normalized catalog
  - keep-last behavior per message instance
- Controlled TX path is now:
  - `device_control.py can_set_signal`
  - network receiver control action
  - runtime TX control
  - `SPI1_DATA / WRITE_CAN_TX_BATCH`
  - STM routing / VirtualCanBus
- CAN monitor / CAN event log now expose accepted and rejected TX attempts:
  - `rpi_to_stm` with `tx_allowed`
  - `rpi_to_stm` or `stm_to_bus` with `tx_rejected`
- DBC-based RX simulation can now generate raw RX-observable frames from the normalized signal catalog without runtime DBC parsing.
- RX simulation stays above STM:
  - encoded frame
  - inject toward VirtualCanBus / STM RX path
  - runtime reads it back through `READ_CAN_RX_BATCH`
  - runtime decodes to `stm32_can` parameter state

Still open after 5B3/C1:
- richer GUI-side signal picker / TX controls
- broader live-view signal selection
- complex DBC features like multiplexing / checksum / rolling counters
- real hardware CAN backend and real STM-side user code

## Phase 5D: DBC/CAN/Live GUI Interface Foundation

- `sysadmin/core/channel_catalog.py` provides the project-scoped channel catalog used by CLI and GUI.
- Channel sources currently include:
  - CAN RX/TX from `can_signal_catalog.toml` + `can_config.toml`
  - STM telemetry from `stm_io_config.toml`
  - Runtime control and Raspberry/system parameters from the existing parameter artefacts
  - Simulation channels only when simulation is explicitly enabled
- Legacy CAN artefacts without `dbc_registry.toml` are shown as warnings; rebuild remains blocked until the source DBC is re-imported.
- `sysadmin/core/live_layout.py` provides the persistent project live layout model at:
  - `projects/<project>/artefacts/live_layout.toml`
- The Textual SysAdmin UI is the primary SysAdmin workflow.
- `sysadmin/tui/bios_app.py` now has:
  - `DbcManagerScreen` for DBC registry/import/enable/disable/remove/rebuild only
  - `ChannelBrowserScreen` as a separate channel catalog browser
  - `Build & Push Project Artefacts` for build, safe CAN rebuild and grouped network push
- DBC node extraction now reads `BU_`, `BO_` transmitters and `SG_` receivers. DIC-style files with `BU_: ECU` and receiver-only `Receiver` can be imported with `local_node=Receiver`.
- Duplicate signal names in different messages no longer abort import. Colliding parameter aliases are scoped, for example `DIC.ADC_Config.ADC0_InputRange`, with warnings.
- `sysadmin/live/dbc_can_workspace.py` remains available as an experimental PySide6 workspace, but it is no longer the primary DBC workflow.
- The PySide6 live GUI accepts `--project-root` and now uses:
  - left channel browser/search/filter dock
  - center active project live layout grid
  - right widget/property dock
  - bottom status/log bar only
  - numeric/gauge/graph/table first-pass widgets
  - control widget that calls the existing `can_set_signal` path
- New CLIs:
  - `sysadmin/scripts/dbc_browser.py`
  - `sysadmin/scripts/channel_browser.py`
- `push_artifacts.py` now supports `--can-all`, `--live-layout`, `--all-project-artifacts`, and exposes `push_project_artifacts(...)` for the workspace button.
- SysAdmin TUI has a simplified `Artefacts` section with `Build Artefacts`, `Build & Push Project Artefacts`, `Push Runtime`, `Start Runtime`, and advanced single-file pushes.
- SysAdmin TUI has a separate `DBC / CAN` section with `Open DBC Manager`, `Open Channel Browser`, `Open Live GUI`, `Open CAN Monitor`, and advanced debug fallbacks.

Still open after 5D:
- true drag-and-drop placement
- right-click context menu
- polished graph/table widgets
- multi-page live layout editing
- richer Textual file picker for DBC import
- complex DBC features like multiplexing, checksum and rolling counters

- Run via `python projects/PICU_A100/firmware/runtime/simulate_logging.py --device-root devices/local-sim --cycles 100` (cycles = number of ticks at the highest requested log rate).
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
- `python sysinspect/tools/list_laps.py --device local-sim --clean-missing` – startet FindSys automatisch, nutzt den Registry-Picker (falls `--device` fehlt) und erzwingt eine aktive Session. Ohne Slot-Reservierung verweigert das Script den Zugriff auf die Lapliste (`can not access lap list …`). `--laplist` ist nur noch für manuelle Sandbox-Tests gedacht, `--no-auto-connect` verhindert den automatischen Connect-Versuch.
- `python sysinspect/tools/download_logs.py --device local-sim --mode latest` – gleicher Verbindungs-Workflow, Zielpfad standardmäßig `sysinspect/logs/<alias>/`. Pausiert/resumiert Logging via Control-Channel, kopiert `.dlg` + `.json` und startet danach eine neue Log-Datei. `--dest`, `--slot`, `--client-id`, `--no-control` und `--no-auto-connect` sind vorhanden, falls der Flow angepasst werden muss.
- `python sysinspect/tools/sysinspect_menu.py` – neues Menü analog zum SysAdmin-Helper: Gerät auswählen (Registry-Picker) innerhalb des Connection-Submenüs, Slot verbinden/trennen, Lapliste anzeigen sowie Logs herunterladen. Der Menüstart prüft zuerst, ob bereits ein FindSys-Monitor die Registry aktualisiert; nur wenn keine frische Aktualisierung vorliegt, wird ein neues Fenster eröffnet. Beim Beenden trennt das Tool automatisch den reservierten Slot. Die Kopfzeile zeigt dauerhaft aktuelles Projekt, Gerät und Verbindungsstatus an.
- `python sysinspect/tools/inspect_local.py --logs-dir sysinspect/logs/local-sim` bietet eine interaktive Auswahl für heruntergeladene Dateien samt optionaler Zeitreihen-Ausgabe (`--no-series` unterdrückt das Prompt).
- `python sysinspect/tools/inspect_log.py ...`, `dlg_to_json.py`, `view_log.py` funktionieren direkt auf den heruntergeladenen Dateien (oder direkt auf `<device-root>/logs`).
- `python sysadmin/tests/verify_counter.py --log sysinspect/logs/<device>/<file>.dlg` verifiziert den Monotonic Counter.

## Orchestrated Test Run
- `python sysadmin/scripts/run_example.py` chained workflow:
  1. `deploy_project.py` (inkl. Export/Merge/Config/Loglayout + Kopie nach `<device>/artefacts/active`).
  2. `projects/PICU_A100/firmware/runtime/simulate_logging.py --device-root devices/local-sim --cycles 50` (schreibt `.dlg` unter `<device-root>/logs`).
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
| Logging simulation | Produce `.dlg` and update laplist | `python projects/PICU_A100/firmware/runtime/simulate_logging.py --device-root devices/local-sim --cycles 50` | `.dlg` created, laplist updated |
| Laplist view | Show available logs (requires active session) | `python sysinspect/tools/list_laps.py --device local-sim` | Enumerated list, errors if laplist is missing/unreachable |
| Download logs | Copy logs to SysInspector store (auto pause/resume) | `python sysinspect/tools/download_logs.py --device local-sim --mode latest` | Files copied to `sysinspect/logs/<alias>/`, logging paused/resumed |
| SysInspector menu | Interactive connect/list/download flow | `python sysinspect/tools/sysinspect_menu.py` | Menu opens, device + session can be selected, list/download commands run |
| Header dump | Verify `.dlg` structure | `python sysinspect/tools/inspect_log.py sysinspect/logs/<device>/<file>.dlg` | Header/metadata printed |
| DLG -> JSON | Convert `.dlg` to JSON | `python sysinspect/tools/dlg_to_json.py sysinspect/logs/<device>/<file>.dlg` | JSON created |
| View values | Print table for parameter | `python sysinspect/tools/view_log.py sysinspect/logs/<device>/<file>.dlg --param cpuLoadPercent --limit 10` | Timestamp/value rows printed |
| Runtime sync | Copy project runtime into device sandbox | `python sysadmin/scripts/sync_runtime.py --device-root devices/local-sim --project-root projects/PICU_A100` | `devices/<device>/runtime/` mirrors `projects/<project>/firmware/runtime` |
| Partial artefact push | Copy config/log layout without full deploy | `python sysadmin/scripts/push_artifacts.py --device-root devices/local-sim --config --log-layout` | Selected TOMLs updated under `<device-root>/artefacts/active` |
| Session cache | Verify host/port persistence + foreign-slot snapshots | `python -m unittest sysadmin.tests.test_session_state` | Ensures `device_sessions.toml` stores our own session plus the current FindSys slot usage for conflict checks |
| Counter verification | Ensure diagnostic counter increments | `python sysadmin/tests/verify_counter.py --log sysinspect/logs/<device>/<file>.dlg --param-name testCounter` | Script reports number of verified samples |
| Local inspect | Interactive picker for downloaded logs | `python sysinspect/tools/inspect_local.py --logs-dir sysinspect/logs/local-sim --auto-latest` | Runs `inspect_log` for the selected file |
| Orchestrated run | Full pipeline | `python sysadmin/scripts/run_example.py` | Deploy + simulate + inspect + verify succeed |

## Next Steps
- Implement real TLV/JSON-Line streamers once the communication layer is ready.
- Replace demo STM params with actual exports generated from firmware.
- Layer the real SysAdmin/SysInspector GUIs on top of these scripts to provide visualization and control.

## Network Transfer Path (Prototype)
- Auch wenn die aktuellen Skripte Dateien direkt ins Device-Verzeichnis kopieren, bleibt der Device-Sandbox-Pfad (`devices/<name>/…`) die einzige Wahrheit. Der Netzwerkpfad schreibt identische Artefakte in dieselben Unterordner – egal, ob sie per Kopie oder Receiver eintreffen.
- `projects/<project>/firmware/runtime/network_receiver.py` nimmt Transfers über eine TCP-Verbindung entgegen, legt sie zunächst im Inbox-Ordner ab, prüft SHA-256 und verschiebt sie anschließend in `artefacts/active`, `logs`, `state` oder ruft für Runtime-Pakete direkt den Bootloader auf.
- Ein Session-Monitor im Receiver prüft alle ~1 s auf Heartbeats und setzt Slots nach ~10 s Inaktivität automatisch zurück; zusätzlich aktualisiert jeder Control-/Transfer-Aufruf den Timestamp. Dadurch verschwinden vergessene Reservierungen ohne manuelles Eingreifen.
- `projects/<project>/firmware/runtime/bootloader.py` entpackt Zip-Pakete und ersetzt danach den kompletten `runtime/`-Ordner. Staging-Logs landen unter `devices/<name>/state/bootloader/bootloader.log`. `sysadmin/scripts/sync_bootloader.py` kopiert Receiver/Bootloader/Discovery in eine Device-Sandbox.
- `projects/<project>/firmware/runtime/power_on.py` startet Receiver + Discovery-Sender gleichzeitig, aktualisiert `state/network.toml` (Host-IP, Port, Status) und blockiert bis `Ctrl+C`. Dadurch lässt sich das simulierte Gerät wie ein einzelner Prozess hochfahren.
- Auf PC-Seite unterstützt `sysadmin/scripts/push_via_network.py` sowohl das Senden einzelner Dateien als auch Zip-Pakete und kann Host/Port direkt aus `sysadmin/state/findsys_devices.toml` ableiten (`--device <alias>`). Hashes werden automatisch berechnet, Fehler quittiert der Receiver direkt.
- Der Receiver besitzt zusätzlich einen Control-Channel (`command="control"`). `RuntimeManager` reagiert auf `start_logging`, `stop_logging`, `pause_for_download`, `resume_after_download`, `clear_logs`, `enter_boot_mode`, `start_runtime`, `power_off` und `reboot`. `sysadmin/scripts/device_control.py` kapselt diese Aufrufe, das SysAdmin-Menü bietet ein eigenes Untermenü dafür, und `sysinspect/tools/download_logs.py` nutzt dieselben Aktionen automatisch.

- Sessions & Keys: Slot-Schlüssel liegen in `devices/<name>/state/hardconfig.toml`, die PC-Seite spiegelt sie nach `sysadmin/state/device_keys.toml`. `device_control.py connect` reserviert einen Slot (z. B. Slot 0 für SysAdmin), schreibt die Session nach `sysadmin/state/device_sessions.toml`, und alle weiteren CLI-Befehle (`push_via_network.py`, `download_logs.py`, `list_laps.py`, Control-Kommandos) lesen diese Datei automatisch. `connection_state.py` auf dem Gerät protokolliert belegte Slots, Discovery meldet sie an FindSys, und der Receiver erzwingt per Session-Token, dass nur verbundene Clients Dateien senden dürfen. Runtime-Updates sind zusätzlich auf Boot-Mode beschränkt (`boot_mode_active=true`).
- Boot-Mode: `enter_boot_mode` setzt `boot_mode_request=true`, beim nächsten Power-On bleibt die Runtime gestoppt (`boot_mode_active=true`). `start_runtime` (oder ein Reboot ohne Flag) verlässt den Modus wieder.
- Authentifizierung bleibt an die Keys aus `hardconfig.toml` gekoppelt: Nach dem Discovery-Handschlag tauschen SysAdmin/SysInspector und Gerät ihre Slot-/Key-Informationen aus, bevor Dateien angenommen werden (Prototyp nutzt noch keine echten Keys, die Schnittstelle ist vorbereitet).

## Discovery & FindSys
- `findsys` existiert jetzt als eigenes Modul mit Registry/Listener (`findsys/service.py`) plus CLI (`sysadmin/scripts/findsys.py`). Standardmäßig lauscht der Listener nur auf UDP-Multicast (`239.42.0.1:42042`); ein optionales `--devices-dir` erlaubt weiterhin das lokale Scannen von Sandboxes.
- `sysadmin/state/findsys_devices.toml` dient als Shared-State-Datei (SysAdmin, SysInspect, CLI). Jeder Eintrag enthält Alias, Device-ID, IP, Host-IP, Port, Receiver-Status, `last_seen` sowie `status`/`is_active`. FindSys behält Einträge sichtbar, auch wenn der Discovery-Sender stoppt, und markiert sie nach fünf verpassten Paketen als „offline“ (CLI-Ausgabe färbt ACTIVE grün, OFFLINE rot).
- SysAdmin- und SysInspector-Menüs starten die FindSys-Konsole nur, wenn im Registry-File keine frische Aktualisierung (unter ~2 s) erkannt wird. Dadurch bleibt in der Praxis ein einziges Monitor-Fenster aktiv, unabhängig davon, welches Tool gestartet wird.
- SysAdmin-Menü und SysInspector-Tools starten die FindSys-Konsole automatisch beim Programmstart (einmal pro Terminal-Session). Damit ist die Registry-Datei stets aktuell, auch wenn man direkt `list_laps.py` oder `download_logs.py` aufruft.
- `projects/<project>/firmware/runtime/discovery_sender.py` sendet die Discovery-Payload. `power_on.py` startet den Sender automatisch; falls nötig, lässt er sich auch separat ausführen.
- `push_via_network.py --device <alias>` nutzt die Registry, um Host/Port zu ermitteln; fallback ist weiterhin `--host/--port`.

## Projektmanagement
- Projekte bündeln Firmware + Artefakte + Metadaten unter `projects/<Name>/`. Das erste produktive Projekt heißt `PICU_A100` (Projektbeschreibung + Default-Artefakte in `project.toml`, `artefacts/configs/default.toml`, `artefacts/log_layouts/default.toml`).
- `sysadmin/scripts/new_project.py` erzeugt neue Workspaces und kopiert auf Wunsch den aktuellen Runtime-Stand sowie Config-/Loglayout-Dateien. Flags:
  - `--use-default-configs`: kopiert `sysadmin/build/config.toml` und `log_layout.toml` in das Projekt.
  - `--include-user-modules`: kopiert auch User-Module beim Klonen der Firmware.
- Das SysAdmin-Menü übernimmt die Projektwahl: ohne Flags erscheint beim Start ein Picker, Option "Change project" wechselt später, Option 8 erzeugt neue Workspaces (gleicher Flow wie `new_project.py`). Geräte werden jetzt direkt im Connection-Menü (Option 10) gewählt; solange kein Gerät gebunden ist, zeigt das Hauptmenü `[none]` und sperrt geräteabhängige Aktionen. Power-On und FindSys startet das Menü in separaten Konsolen, sodass du sofort zur nächsten Aktion zurückspringen kannst. Option 9 bündelt File-Copy-Debugtools, Option 10 öffnet das Connection-Menü (inkl. Device-Picker, Status, Connect/Disconnect, Power-Off/Reboot) und Option 11 steuert die Runtime (`device_control.py`).
- Beim Beenden gibt das Menü automatisch den reservierten Slot frei, damit FindSys sofort wieder den Status „frei“ meldet.
- Mehrere Artefakt-Sets (Configs, Loglayouts) liegen als TOMLs im Projektordner und lassen sich gezielt via `push_via_network.py --file` bzw. Menüoptionen auf das Gerät bringen.

## Live-Streaming-Raten
- Live-Layouts behalten 5 Hz als Default. Pro Parameter (oder Slot) kann jedoch eine höhere Rate angefordert werden, solange die Producer-Loop die Frequenz erlaubt. Obergrenze für Live-JSON liegt bei 100 Hz, um gezielte Diagnosen zu ermöglichen.
- Das zukünftige `live_layout_slotX.toml` erhält dafür zusätzliche Felder (`override_rate_hz`). Der Logger-Scheduler liefert weiterhin Vollrate an den `.dlg`-Writer; der Live-Pfad downsamplet entsprechend der angeforderten Rate.
- Die geplante Kommunikationsschicht sendet die Live-Daten zunächst als JSON-Lines (alle 200 ms für schnelle Signale). Im Simulator wird dieses Verhalten nachgebildet, sobald der Distributor modularisiert ist.

## Teststrategie (Erweiterung)
- Aktuell existiert nur `sysadmin/tests/verify_counter.py`. Ziel ist eine klare Trennung zwischen lauffähigem Code und Tests (z. B. `tests/projects/<project>/firmware/`, `tests/sysadmin/`) mit schneller Ausführung via `python -m pytest`.
- Priorität: Scheduler-Unit-Tests (`prepare_schedule`), Log-Encoder/Decoder, CRC/Hash-Validatoren für den Netzwerkpfad sowie Parser (TOML/JSON) für neue Artefakte. Integrationstests nutzen den bestehenden Simulator (`simulate_logging.py --metrics-source synthetic`) und prüfen Log-Ausgabe, Live-Downsampling und Laplist-Updates.
- Testläufe dürfen den Device-Ordner nicht verändern, außer sie arbeiten in einem temporären Sandbox-Gerät (`devices/test-sim/`). Damit bleiben Entwicklungsartefakte stabil, während Tests reproduzierbar bleiben.

## Example User Module
- `sysadmin/modules/windows_system.py` declares system metrics plus a diagnostic `testCounter` parameter and exposes `collect_metrics()` (uses `psutil` when available).
- Export workflow:
  1. `python sysadmin/scripts/export_module_params.py --module modules.windows_system --output params/pi_params.toml`
  2. Run `python sysadmin/scripts/run_example.py` to regenerate merged parameters/logs.
- The simulator now recognizes these parameter names and synthesizes plausible traces (sin/cos/random noise, incremental counter). Later, the runtime can call `collect_metrics()` to push real measurements when `psutil` is installed on Windows.
- Because each `.dlg` embeds the metadata JSON, the log remains self-describing even without `parameters.toml`.
- Steuer-Parameter `bLogManual` (manuelles Logging-Request) und `logState` (State-Machine) leben ebenfalls in `params/pi_params.toml`. `RuntimeManager` überschreibt deren Werte zur Laufzeit, sodass sie automatisch im `.dlg` und in Live-Streams erscheinen.
