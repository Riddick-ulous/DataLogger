# MANUAL – Day-To-Day Workflows

Use this guide as the quick reference for operating the DataLogger prototype. All commands assume the repo root (`SoftwareV2/`) as the working directory and Python 3.9 on `PATH`.

## 1. SysAdmin Menu & Device Prep

### Quickstart Menu

The SysAdmin helper wraps all common actions (builds, discovery, runtime pushes, simulator, runtime control). It only needs the device alias plus the project you want to work on:

```powershell
python sysadmin/scripts/sysadmin_menu.py --device-alias local-sim
```

### Terminal UI (BIOS-style)

For the BIOS-style navigation UI (menu left, content center, help right, mouse + keyboard support):

```powershell
python sysadmin/scripts/sysadmin_bios.py --device-alias local-sim
```

- At startup the menu lists projects under `projects/...` (unless `--project-root`/`--project-name` is pre-set). Option **13** switches projects later, option **8** creates a new workspace.
- When no device is provided, the header shows `[none]`. Use option **10** → “Connection / power options” to pick a device once FindSys is running, and option **13** to bind a project. Commands stay locked until the required context is available.
- Option **1** runs the artefact build (Export -> Merge -> Config -> Layout) without copying anything to devices. Afterwards you can push the generated files via the network menu items.
- Long-running jobs (power_on.py, findsys.py) automatically open in new terminal windows so the monitor keeps running while the main menu stays interactive.
- The menu auto-spawns **FindSys** on launch (only if no monitor updated the registry within the last ~2 seconds) and the header line shows the live device status pulled from the registry (boot flag, log state, slot usage). Option **3** is still available if you want to relaunch the monitor manually.
- All actions pull runtime + artefacts from the selected project. You no longer have to type the project paths for each command.
- Option **9** -> "Debug: Direct File Copy" provides direct file-copy helpers (deploy, runtime sync, bootloader sync) for local tests. Keep them for manual interventions; the normal workflow should use the network receiver.
- Live streaming / dynamic-table pushes are **enabled by default**. Use `--disable-live` (or set `live_enabled = false` in either `sysadmin/state/sysadmin_config.toml` or your `project.toml`) to turn them off for a session.
- Option **10** -> "Connection / power options" handles the network handshake:
  - Sessions remember host/port from the successful connect so heartbeats can keep the slot alive even if FindSys is not updating.
  1. Pick a device from the FindSys registry (option 1 inside the sub-menu). If the registry entry exposes `device_root`, the SysAdmin menu switches the sandbox path automatically; otherwise it keeps the current local device-root.
  2. `connect` reserves a slot using the credentials in `sysadmin/state/device_keys.toml`. The resulting session token is stored in `sysadmin/state/device_sessions.toml`.
  3. `disconnect` releases the slot when you are done.
  4. `power off`/`reboot` ask the device to shut down or restart.
- Slotkonflikte: bevor `connect` ausgelöst wird, vergleicht das Menü die FindSys-Snapshot-Daten. Wenn der gewünschte Slot laut Discovery bereits von einem anderen Tool (z. B. SysInspect) belegt ist, wird der Versuch blockiert und du bekommst den Besitzer angezeigt.
- Option **11** -> "Runtime control" issues the logging/bootloader commands (start/stop logging, clear logs, enter/leave boot mode). These calls go through `sysadmin/scripts/device_control.py` and require an active session unless you request `status`.
- When the menu exits (or is interrupted) it automatically disconnects the reserved slot so FindSys shows the slot as free again. Idle sessions on the receiver time out automatically after ~10 s of silence, so stale reservations disappear even if a client crashes.
- Global network defaults live in `sysadmin/state/sysadmin_config.toml`; per-project overrides (device root, preferred host/port and discovery address) live in `projects/<name>/project.toml`. Set the `[project]` section in `sysadmin_config.toml` to control which workspace is treated as the default (the CLIs now derive their fallback project path + device root from this file). Adjust those files instead of editing scripts when the topology changes.
- SysAdmin’s live dashboard definitions live under `sysadmin/layouts/<layout_id>/`. `layout.toml` holds metadata/bindings, the individual pages live under `pages/<page>.toml`, templates under `sysadmin/layouts/templates/*.toml`. Each page describes its widgets declaratively and the loader automatically generates the `dynamic_table` subset. `sysadmin/layouts/layout_manager.toml` is the manifest (multiple layouts + per-layout page list). Preview a page anytime via `python sysadmin/scripts/layout_preview.py --layout-id sysadmin_default --page overview --dynamic-table sysadmin/state/dynamic_table_preview_overview.toml`.
- Option **12** -> "Live layout (dynamic table)" keeps the dynamic table in sync with the connected device. When SysAdmin runs with `--disable-live` (or `live_enabled = false`) the sub-menu stays read-only and reminds you to enable live streaming before attempting GUI work.
  - Whenever you connect to a slot or switch the active page, the menu regenerates the `dynamic_table_<page>.toml` artifact under `sysadmin/state/` and, if live streaming is enabled, pushes it to the receiver via the `update_live_layout` control command. The receiver stores the file under `devices/<alias>/state/live_layouts/` so the runtime/streamer can react immediately.
  - The sub-menu lists all registered pages (from `layout_manager.toml`), lets you change the active page, regenerates the currently selected table on demand, and prints a textual description of the widgets/bindings.
- Option **4** launches the PySide6 preview (`sysadmin/live/live_gui.py`) in a new console. The entry stays hidden until live streaming is enabled. If a slot is connected the menu passes host/port/session credentials so the viewer immediately subscribes to the device's JSON-line stream; if no session is active you'll get the dummy view instead (or force it via `--dummy-stream`). The GUI now auto-launches after a successful `Connect` unless you start SysAdmin with `--no-gui`. You can still run it manually, e.g. `python sysadmin/live/live_gui.py --device local-sim --registry sysadmin/state/findsys_devices.toml --sessions-file sysadmin/state/device_sessions.toml --dynamic_table sysadmin/state/dynamic_table_overview.toml`.
  - When running the GUI manually, remember to push the live layout first (either via the menu or `python sysadmin/scripts/device_control.py update_live_layout --device local-sim --dynamic-table sysadmin/state/dynamic_table_overview.toml --layout-id sysadmin_default --page-id overview`). Without a device-side layout the stream returns "no parameters in live layout".
  - The GUI sends its own heartbeat keepalive by default (every 2s). Use --no-heartbeat to disable or --heartbeat-interval to tune it.
  - The dummy data source remains available separately (`python sysadmin/live/dummy_stream.py --dynamic_table sysadmin/state/dynamic_table_overview.toml --interval 0.5`); it emits JSON lines with `{parameter, value, timestamp}` tuples so you can plug other consumers into the same test feed or keep previewing layouts without a device.
  - Live GUI stats are written to sysadmin/state/live_stream_stats.json by default so you can monitor frame rate, queue depth, and last-received timestamps.

Separate terminals are required for **power on** and **FindSys** so that both stay active. Launch them once via the menu and leave them running while you perform pushes or runtime control from the main window.

## 2. Projects & Artefact Sets

- Current reference project: `projects/PICU_A100/` with:
  - `firmware/runtime/` – complete runtime/bootloader stack (source of truth; the legacy `firmware/` root was removed).
  - `artefacts/configs/*.toml`, `artefacts/log_layouts/*.toml` – template sets ready to push.
  - `artefacts/synthetic_signals.toml` - definitions for deterministic local fallback metrics.
  - `artefacts/stm_io_config.toml` - STM telemetry channel mapping plus virtual CAN/CAN-FD settings, queues, overflow policies, loopback, and simulated CAN nodes.
  - `project.toml` – metadata (description, default artefacts, device root, network hints).
  - The `[network]` section now also exposes `live_port` (default `9041`), `live_enabled`, and session timing knobs. `session_timeout_s` controls how long the device keeps a slot alive without a heartbeat, and `session_check_interval_s` controls how often the receiver checks for expired slots. Keep `sysadmin/state/sysadmin_config.toml` in sync if you change the network defaults so the PC tools know what to expect.
- Create a new workspace (option **8** in the menu or CLI below). By default it clones the runtime from `PICU_A100` so you can branch off a PICU_A101-type project:

```powershell
python sysadmin/scripts/new_project.py PICU_A101 --description "Next iteration" --use-default-configs --include-user-modules
```

`--include-user-modules` copies user code in addition to the core runtime. Without the flag you get a clean-core project for feature work.

- Multiple artefact sets (Configs, Log layouts, future live-layouts) live inside each project. Push them individually via menu options 4–6 or `sysadmin/scripts/push_via_network.py --file ... --target artefact`.

## 3. Network Pipeline (Fallback without Menu)

The menu wraps these commands; run them manually if you need more control.

1. Copy bootloader/receiver/discovery into the device sandbox:

   ```powershell
   python sysadmin/scripts/sync_bootloader.py --device-root devices/local-sim --source-runtime projects/PICU_A100/firmware/runtime
   ```

2. Power up the simulated device (Receiver + Discovery run from the project runtime):

   ```powershell
   python projects/PICU_A100/firmware/runtime/power_on.py
   ```

   - The receiver validates every file (SHA-256) and drops it into `artefacts/active`, `runtime/`, `logs/`, or `state/`.
   - `devices/<name>/state/network.toml` records host/IP/port and marks the receiver as `online`. When you stop the process (Ctrl+C) it flips back to `offline`.
   - Host/port/discovery defaults are pulled from project.toml (per project) and sysadmin/state/sysadmin_config.toml (global fallback). Override them via CLI flags only when you need multiple sandboxes at once.
   - Use `--no-live` to disable the JSON-line stream even if the config enables it. If you set `live_enabled = false` in the config, `--live-enabled` overrides that and forces the stream to start. The CLI defaults to the `live_enabled` flag from `project.toml`.
   - Device-side system logs now live under <device-root>/state/system_logs/ (control.log, network_receiver.log, live_stream_stats.json, live_stream.log).

3. Start the FindSys monitor (if not already running from the menu):

   ```powershell
   python sysadmin/scripts/findsys.py --output sysadmin/state/findsys_devices.toml
   ```

   The UI clears/redraws once per second. Entries remain visible even when the device stops sending discovery (they switch to `OFFLINE` after five missed intervals). Active devices show up in green. Slot usage is reported as `7/8 free (in use: SysAdmin->SysAdmin)`.
   Closing the monitor (Ctrl+C) removes the registry file so stale entries never linger between sessions. Start the monitor again whenever you need fresh discovery data. If FindSys is not running (or the registry is stale), the watchdog only relies on heartbeats and skips slot-takeover checks until the registry updates again.
   Discovery payloads now include the live-stream port (`live_port`, default 9041, advertised as `0` whenever live streaming is disabled). SysAdmin/SysInspector use this field to subscribe to the live JSON feed automatically once a slot is connected **and** live streaming is enabled.

4. Transfer files through the receiver:

   ```powershell
   # Push config into artefacts/active
   python sysadmin/scripts/push_via_network.py --device local-sim --file projects/PICU_A100/artefacts/configs/default.toml --remote-name config.toml --target artefact

   # Push runtime (zipped) – requires boot mode
   python sysadmin/scripts/push_via_network.py --device local-sim --zip-dir projects/PICU_A100/firmware/runtime --target runtime --remote-name PICU_A100_runtime.zip
   ```

   `--device <alias>` resolves host/port via `sysadmin/state/findsys_devices.toml` and automatically attaches the session token from `sysadmin/state/device_sessions.toml`. Without an active session the receiver rejects the request, so always connect first.

## 4. SysAdmin Build & Deploy Pipeline

1. Update modules (`sysadmin/modules/...`) or parameter sources (`sysadmin/params/...`) as needed.
2. Deploy into a device sandbox (default `devices/local-sim/`):

   ```powershell
   python sysadmin/scripts/deploy_project.py --project PICU_A100 --device-root devices/local-sim
   ```

   - Runs export -> merge -> config -> log-layout unless `--skip-build` is set.
   - Copies `parameters.toml`, `config.toml`, `log_layout.toml` into `<device-root>/artefacts/active/`.
   - Updates `<device-root>/state/device_info.json` (hash, slots, project name).
   - Copies the runtime from the selected project unless `--skip-runtime` is used.

3. Mock discovery summary:

   ```powershell
   python sysadmin/scripts/discover_devices.py --device-root devices/local-sim
   ```

4. Simulator sync:

   ```powershell
   python sysadmin/scripts/sync_runtime.py --device-root devices/local-sim --project-root projects/PICU_A100
   ```

5. Manual partial artefact push (without deploy):

   ```powershell
   python sysadmin/scripts/push_artifacts.py --device-root devices/local-sim --config --log-layout
   ```

## 5. Firmware Simulation (Logger Runtime)

Run the simulator directly from the project runtime:

```powershell
python projects/PICU_A100/firmware/runtime/simulate_logging.py --device-root devices/local-sim --cycles 50
```

- Logs `.dlg` + `.json` into `<device-root>/logs/`.
- Updates `<device-root>/logs/laplist.toml` and `<device-root>/state/log_counter.txt`.
- `--cycles` controls the recording length (cycles = ticks at max log rate).
- Use `--metrics-source windows` (psutil + optional wmi) for real host data, or `--metrics-source synthetic` for deterministic signals.
- Synthetic fallback curves come from <device-root>/artefacts/active/synthetic_signals.toml. Edit the project template (projects/<name>/artefacts/synthetic_signals.toml) and redeploy/push artefacts to change those waveforms.
- STM-produced parameters do not use synthetic fallback. Their channel mapping and scaling come from <device-root>/artefacts/active/stm_io_config.toml, and live values are read from <device-root>/state/stm_telemetry.json.
- Gain/Offset adjustments live in `artefacts/active/config.toml`. Push new configs via the network path before rerunning.

### CAN/CAN-FD Monitor

Phase 4 adds a raw STM-edge CAN/CAN-FD event monitor. Start it after connecting
to a device/session:

```powershell
python sysadmin/scripts/can_monitor.py --device local-sim
python sysadmin/scripts/can_monitor.py --device local-sim --once
```

Debug frame helpers use the same device-control/session path:

```powershell
python sysadmin/scripts/device_control.py can_inject_rx --device local-sim --can-id 0x123 --data "01 02 03 04"
python sysadmin/scripts/device_control.py can_send_tx --device local-sim --can-id 0x700 --data "AA"
python sysadmin/scripts/device_control.py can_send_tx --device local-sim --can-id 0x121 --fd --brs --data "00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F"
```

The monitor reads `can0.log`/event-tap data and does not consume productive
`READ_CAN_RX_BATCH` frames.

### Textual DBC Manager

The primary DBC workflow is now inside the Textual SysAdmin UI. Open
`DBC / CAN` -> `Open DBC Manager`.

The DBC Manager only handles project DBC state:
- DBC registry list
- Import `.dbc`
- Enable / disable / remove
- Rebuild CAN artefacts
- Legacy registry warnings
- Import/rebuild result messages that remain visible

Import flow:
- Enter a `.dbc` path or use `Browse .dbc` to select one from the native file picker.
- Press `Load Nodes`.
- Select `local_node` from the dropdown, or enter a manual override.
- Optional: edit the generated DBC `id`.
- Press `Import`.

Node extraction reads all of:
- `BU_` declared nodes
- `BO_` message transmitters
- `SG_` signal receivers

This matters for DBCs such as `DIC.dbc`, where the file may contain `BU_: ECU`
while `Receiver` only appears as a signal receiver. The dropdown includes both
`ECU` and `Receiver`, so importing with `local_node=Receiver` is supported.

Duplicate signal names in different messages are valid. If `ADC0_InputRange`
appears in both `ADC_Config` and `ADC_ConfigStatus`, the import now scopes only
the duplicated parameter aliases and keeps the import successful:
- `DIC.ADC_Config.ADC0_InputRange`
- `DIC.ADC_ConfigStatus.ADC0_InputRange`

Channel IDs already include message context:
- `can0.DIC.ADC_Config.ADC0_InputRange`
- `can0.DIC.ADC_ConfigStatus.ADC0_InputRange`

### Channel Browser

The Channel Browser is separate from DBC management. Open `DBC / CAN` ->
`Open Channel Browser` in the Textual UI.

It displays the normalized channel catalog for:
- CAN RX
- CAN TX
- STM Telemetry
- STM CAN
- Runtime
- Raspberry/System
- Simulation

CLI fallbacks remain available for automation and regression checks:

```powershell
python sysadmin/scripts/import_dbc.py --project-root projects/PICU_A100 --dbc path\to\your.dbc --local-node DataLogger
python sysadmin/scripts/import_dbc.py --project-root projects/PICU_A100 --list
python sysadmin/scripts/import_dbc.py --project-root projects/PICU_A100 --rebuild
python sysadmin/scripts/dbc_browser.py --project-root projects/PICU_A100 --list
python sysadmin/scripts/channel_browser.py --project-root projects/PICU_A100 --category CAN
```

`--rebuild` regenerates CAN artefacts from enabled registry entries only. If
legacy CAN artefacts exist without a registry, re-import the source DBC first so
the registry owns future rebuilds.

### Build & Push Project Artefacts

The normal deployment path is `Artefacts` -> `Build & Push Project Artefacts`
in the Textual UI. It:
- runs the project artefact build
- rebuilds CAN artefacts when `dbc_registry.toml` exists
- skips CAN rebuild with a visible warning for legacy CAN artefacts without a registry
- pushes config, DBC registry/files, CAN catalog/config/routing, live layout and log layout when present

Single-file pushes remain available only as `Advanced:` artefact actions.

### Live GUI Layout Editor

The PySide6 live GUI uses the project channel catalog and editable
`projects/<project>/artefacts/live_layout.toml`:

```powershell
python sysadmin/live/live_gui.py --device local-sim --registry sysadmin/state/findsys_devices.toml --project-root projects/PICU_A100
```

Structure:
- Left: Channel Browser with search/category and CAN/RX/TX/writable filters plus add-to-layout actions.
- Center: the active live layout grid. This is the real layout surface, not a separate preview.
- Right: Widget Properties with widget list, type, title, unit and x/y/w/h grid fields.
- Bottom: status/log bar only.

Workflow:
- Select/search a channel on the left.
- Add it as default, numeric, graph or control. Control is rejected for non-writable channels.
- Select a widget on the right.
- Change widget type/title/unit/x/y/w/h and press `Apply properties`.
- Press `Save layout` to persist `artefacts/live_layout.toml`.
- Writable CAN controls call the existing `can_set_signal` runtime path; the GUI does not duplicate TX encoding or routing logic.

Current GUI limits: no true drag-and-drop yet, no right-click context menu, no
polished graph renderer, and no multi-page editor.

### CAN and Live Artefact Push

Local debug push still supports direct CLI artefact copies:

```powershell
python sysadmin/scripts/push_artifacts.py --device-root devices/local-sim --project-root projects/PICU_A100 --can-all
python sysadmin/scripts/push_artifacts.py --device-root devices/local-sim --project-root projects/PICU_A100 --live-layout
python sysadmin/scripts/push_artifacts.py --device-root devices/local-sim --project-root projects/PICU_A100 --all-project-artifacts
```

For normal Textual UI use, prefer `Artefacts` -> `Build & Push Project Artefacts`.
The individual CLI pushes are debug/advanced fallbacks.

### Minimal Runtime Visibility for CAN Parameters

After Phase 5B1, decoded CAN RX signals are written into:

```text
devices/<device>/state/stm_can_parameters.json
```

The logger/runtime and live-stream process both read this state through the
runtime CAN provider (`producer_source = "stm32_can"`). This is the current
minimal integration path before the later signal-selection/live-viewer work.
The persisted state includes timeout policy metadata; live/log readers mark
stale CAN values invalid instead of silently replacing STM/CAN data with local
synthetic values.

### TX Signal Control

Phase 5B3/C1 adds a signal-oriented TX path above raw CAN routing:

```powershell
python sysadmin/scripts/device_control.py can_set_signal --device local-sim --network can0 --message ECU_Control --signal ECU_Mode --value 2
```

The path is:
- SysAdmin / CLI session
- network control action
- runtime TX validation (`tx_capable`, `tx_enable`, min/max, choices, rate-limit)
- signal encoding from the normalized catalog
- `SPI1_DATA / WRITE_CAN_TX_BATCH`
- STM routing / VirtualCanBus

The CAN monitor shows both:
- `rpi_to_stm` with `tx_allowed`
- `stm_to_bus` when the STM accepted and emitted the frame

If routing or TX policy rejects the write, the CAN monitor/event log shows
`tx_rejected`.

### DBC-Based RX Simulation

RX simulation stays above the STM and uses the same normalized CAN artefacts.
It is disabled by default and can be configured in `projects/PICU_A100/artefacts/can_config.toml`:

```toml
[can.simulation]
enabled = true
profile = "dbc_rx_sim"
default_period_ms = 100
random_seed = 1234
```

Example workflow:
- enable the simulation block in `can_config.toml`
- push artefacts:

```powershell
python sysadmin/scripts/push_artifacts.py --device-root devices/local-sim --can-config --can-routing --can-catalog
```

- power on the device
- connect SysAdmin
- start the CAN monitor

The simulated RX frames are encoded from the normalized signal catalog, injected
toward the VirtualCanBus/STM path, read back over `READ_CAN_RX_BATCH`, decoded
by the runtime and then visible in:

```text
devices/<device>/state/stm_can_parameters.json
```

## 6. SysInspector - Listing & Downloading Logs

### Quick Menu

Use the helper to mirror the SysAdmin workflow:

```powershell
python sysinspect/tools/sysinspect_menu.py
```

- The header shows the current project, device alias and connection state. They stay at `[none]` until you elect to pick a project or device.
- SysInspect pflegt sein eigenes Session-Cache unter `sysinspect/state/device_sessions.toml`; die Datei enthält sowohl die eigene Verbindung als auch den zuletzt bekannten Slot-Status aus FindSys.
- Option **1** opens the connection sub-menu (select device via FindSys, show status, connect/disconnect slots). Device handling lives entirely inside this menu so the main view stays uncluttered.
- When connecting, the menu checks the FindSys snapshot and refuses to grab slots that are already marked as occupied (so you never steal SysAdmin's slot by accident).
- Options **2/3** (list/download) remain locked until an active session exists; they call the CLI tools with `--no-auto-connect`, so all safety checks apply.
- When you choose **Download logs**, the menu now pulls the current lap list, lets you pick individual entries (single numbers, comma/range syntax), writes the temporary selection, and then hands everything over to `download_logs.py`. That script still performs pause/resume and copies the `.dlg`/`.json` files, but you never have to retype the indices.
- Before listing or downloading laps the menu automatically sends a heartbeat. Expired sessions are detected immediately, so you never run a "lap download" without a real connection.
- Option **4** prints the default logs directory (`sysinspect/logs/<device>/`). When no device is selected yet, it offers a list of available log folders so you can pick one manually. The menu then lists the newest `.dlg` files and lets you either open a specific entry immediately (via `inspect_log.py`) or press Enter to launch the interactive picker (`inspect_local.py`). After opening a single log you can type parameter names (comma-separated) to stream those series through `view_log.py` without leaving the menu.
- Option **5** switches projects (handy when you are analysing different firmware sets).
- Both menus (SysAdmin + SysInspector) release their slots automatically when you close the program, so FindSys quickly reflects the free resources even after Ctrl+C.

### Standalone CLI

The underlying scripts still work independently if you need automation:

1. List laps and optionally remove missing entries:

   ```powershell
   python sysinspect/tools/list_laps.py --device local-sim --clean-missing
   ```

   The lap list path is derived from the FindSys entry (`<device_root>/logs/laplist.toml`). Pass `--laplist` only for manual sandbox tests. Missing files now raise `[error] can not access lap list ...` instead of silently falling back to stale data.

2. Download logs into `sysinspect/logs/<device>/`:

   ```powershell
   python sysinspect/tools/download_logs.py --device local-sim --mode latest
   ```

   - Default destination is `sysinspect/logs/<alias>/` (override with `--dest`).
   - Modes: `latest`, `all`, or `prompt`.
   - Unless `--no-control` is set the downloader pauses logging (`pause_for_download`), copies the selected `.dlg` (plus `.json` if present), resumes logging (`resume_after_download`), and increments the on-device log counter so the next capture starts in a fresh file.

## 7. Inspecting / Converting / Testing Logs

Once the logs reside under `sysinspect/logs/<device>/`:

```powershell
# Header + first samples
python sysinspect/tools/inspect_log.py sysinspect/logs/local-sim/log_*.dlg

# Convert to JSON
python sysinspect/tools/dlg_to_json.py sysinspect/logs/local-sim/log_*.dlg

# Display a parameter series
python sysinspect/tools/view_log.py sysinspect/logs/local-sim/log_*.dlg --param cpuLoadPercent --limit 20

# Verify the diagnostic counter
python sysadmin/tests/verify_counter.py --log sysinspect/logs/local-sim/log_*.dlg --param-name testCounter
```

Interactive picker (with optional time-series output):

```powershell
python sysinspect/tools/inspect_local.py --logs-dir sysinspect/logs/local-sim --auto-latest
```

## 8. Full Example Workflow

Smoke test (build -> deploy -> simulate -> inspect -> verify):

```powershell
python sysadmin/scripts/run_example.py
```

The script deploys `PICU_A100`, runs the simulator (50 cycles), inspects the newest `.dlg`, converts it to JSON, and verifies `testCounter`.

## 9. Troubleshooting

- Artefacts missing? Re-run `deploy_project.py` without `--skip-build`.
- No logs? Make sure the simulator ran (`simulate_logging.py --device-root ...`) and `<device-root>/logs/laplist.toml` exists.
- Session errors? Re-run `device_control.py connect --device <alias>`; `sysadmin/state/device_sessions.toml` must contain the current slot token before any network push.
- Runtime update rejected? Enter boot mode (`enter_boot_mode`), reboot/power-cycle, and push the runtime zip again.
- Downloader stuck? If the automatic pause/resume fails, check that the device is connected and the session token matches slot 0.
- Connection drops? Use the standalone heartbeat tester to watch the keep-alive channel: `python sysadmin/scripts/heartbeat_tester.py --device local-sim --interval 1`. The script prints the host/port and error reported by each heartbeat attempt so you can see whether the receiver or the client is refusing the TCP connection.

## 10. Live Streaming & GUI Roadmap

- Live layouts (slots 0–7) default to 5 Hz per parameter so dashboards stay responsive. Individual signals may request up to 100 Hz; these rates will later live in `live_layout_slotX.toml`.
- The runtime distributor must support two paths: full-rate `.dlg` logging and down-sampled live data. The simulator will model the live branch once the streaming channel is up.
- Planned next steps:
  1. Start a JSON-line live stream automatically after a successful handshake (every ~200 ms, down-sampled per parameter) once live streaming has been explicitly enabled. Slots 1–7 remain read-only.
  2. Build the SysAdmin/SysInspector GUI on top of TOML/XML descriptors. Widget templates (numeric displays, bars, lamps, trends, gauges, labels) stay editable without touching firmware; the GUI just reads the TOML + XML and subscribes to the live stream.
  3. “Power on simulated device” action inside the menu that boots the runtime and opens the FindSys monitor in new windows before returning control to the main menu.
  4. Optional: add a persistent control channel for heartbeat (keep-alive TCP) so the client does not open a new connection per heartbeat.

Keep this file up to date whenever workflows, CLI entry points, or authentication paths change.
