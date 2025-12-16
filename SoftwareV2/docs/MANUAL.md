# MANUAL – Prototype Workflows

Use this guide as the living quick reference for day-to-day tasks. All commands assume the repo root (`SoftwareV2/`) as the working directory unless noted otherwise, and Python 3.9 is on `PATH`.

## 1. Device Prep & Discovery (Simulation + Netzwerk)
### Schnellstart-Menü
Für häufige SysAdmin-Aufgaben (Deploy, Bootloader-Sync, Power-On, FindSys, Netzwerk-Push, Simulator) gibt es ein interaktives Menü:
```powershell
python sysadmin/scripts/sysadmin_menu.py --device-root devices/local-sim --device-alias local-sim
```
Das Menü startet vorhandene Skripte im aktuellen Terminal (lange laufende Prozesse wie `power_on` oder `findsys` beendest du mit `Ctrl+C`, danach kehrst du zum Menü zurück).

### Einzelne Schritte (manuell)
1. Bootloader/Receiver/Discovery in eine Device-Sandbox kopieren:
   ```powershell
   python sysadmin/scripts/sync_bootloader.py --device-root devices/local-sim
   ```
2. Simuliertes Gerät einschalten (startet Netzwerk-Receiver + Discovery-Sender und aktualisiert `state/network.toml`):
   ```powershell
   python firmware/runtime/power_on.py --device-root devices/local-sim --host 127.0.0.1 --port 9030 --discovery-address 239.42.0.1
   ```
   - Der Receiver nimmt Dateien an, validiert SHA-256 und verschiebt sie in `artefacts/active`, `runtime/`, `logs/`, `state/`.
   - `receiver_status` wird automatisch auf „online“ gesetzt und bei `Ctrl+C` wieder auf „offline“.
3. FindSys-Monitor starten (lauscht auf Discovery-Broadcasts und erstellt die Registry):
   ```powershell
   python sysadmin/scripts/findsys.py --output sysadmin/state/findsys_devices.toml
   ```
   - Tabelle aktualisiert sich ohne Scroll (ANSI-Clear).
   - `sysadmin/state/findsys_devices.toml` dient als Shared State (SysAdmin/SysInspect/CLIs). `--devices-dir devices` kann optional gesetzt werden, wenn du zusätzlich lokale Sandboxes scannen möchtest; standardmäßig verlässt sich FindSys ausschließlich auf die Discovery-Pakete.
4. Dateien per Netzwerk übertragen (Receiver + Bootloader als Gegenstelle):
   ```powershell
   # Artefakte/Config pushen
  python sysadmin/scripts/push_via_network.py --device local-sim --file sysadmin/build/config.toml --remote-name config.toml --target artefact

  # Runtime als Zip-Paket aktualisieren
   python sysadmin/scripts/push_via_network.py --device local-sim --zip-dir firmware/runtime --target runtime --remote-name runtime_package.zip
   ```
   - `--device <alias>` liest Host/Port aus `sysadmin/state/findsys_devices.toml`. Alternativ kannst du `--host/--port` setzen.
   - Bei `--target runtime` entpackt der Bootloader das Zip und ersetzt den kompletten `runtime/`-Ordner. SHA-256 wird vor jedem Move überprüft.
   - Solange du lokal testest, darfst du weiterhin direkt Dateien im Device-Ordner überschreiben – beide Pfade bleiben kompatibel.

## 2. SysAdmin – Build & Deploy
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

## 3. Firmware Simulation (Logger Runtime)
Run the logger simulator (consumes deployed artefacts, writes logs & laplist under the device root):
```powershell
python firmware/runtime/simulate_logging.py --device-root devices/local-sim --cycles 50
```
- Outputs `.dlg` + `.json` under `<device-root>/logs/`.
- Updates `<device-root>/logs/laplist.toml` and `<device-root>/state/log_counter.txt`.
- Adjust `--cycles` to control recording length (cycles = ticks at max log rate).
- Real Systemdaten verwenden? Installiere `psutil` (und optional `wmi` für Temperatur-Fallback) und füge `--metrics-source windows` (oder `auto`, Default) hinzu. Für reines Demo-Verhalten `--metrics-source synthetic` nutzen.
- Kalibrierung via `config.toml`: Passe z. B. `cpuLoadPercentGain`/`Offset` an und pushe die Datei mit `push_artifacts.py --config`.

## 4. SysInspector – Listing & Downloading Logs
1. List (and optionally clean) runs from the device laplist:
   ```powershell
   python sysinspect/tools/list_laps.py --laplist devices/local-sim/logs/laplist.toml --clean-missing
   ```
2. Download logs into `sysinspect/logs/<device>/`:
   ```powershell
   python sysinspect/tools/download_logs.py --laplist devices/local-sim/logs/laplist.toml --mode latest
   ```
   Modes: `latest`, `all`, or `prompt` (interactive selection). Downloads include the optional `.json` sibling if it exists.

## 5. Inspecting / Converting / Testing Logs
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

## 6. Full Example Workflow
For an end-to-end smoke test (build → deploy → simulate → inspect → verify):
```powershell
python sysadmin/scripts/run_example.py
```
This runs `deploy_project.py`, launches the simulator (50 cycles), prints/exports the newest log, and runs the counter test.

## 7. Troubleshooting Tips
- Missing artefacts? Re-run `deploy_project.py` without `--skip-build`.
- No logs found? Confirm `simulate_logging.py --device-root …` completed and `<device-root>/logs/laplist.toml` exists.
- Different project/device? Pass `--project`, `--device-name`, `--device-id`, `--device-root` to the deploy script – the discovery output and download folder names will reflect it.

## 8. Live-Streaming-Raten
- Live-Layouts (Slots 0-7) behalten standardmäßig 5 Hz pro Parameter, damit Dashboards auch bei vielen Signalen flüssig laufen.
- Für einzelne Debug-Signale dürfen höhere Raten (bis zu 100 Hz) angefordert werden. Diese Rate wird später direkt im jeweiligen `live_layout_slotX.toml` gepflegt, sodass z. B. ein einzelner Parameter im Live-Window mit 100 Hz aktualisiert werden kann, während der Rest bei 5 Hz bleibt.
- Der Firmware-Verteiler muss dafür zwei Pfade bedienen: lokales Vollraten-Logging (`.dlg`) bleibt unverändert, Live-Signale werden entsprechend der angeforderten Rate downsampled. Die Simulator-Skripte bilden dieses Verhalten schrittweise nach, sobald der Live-Pfad implementiert ist.

Keep this file in sync whenever a CLI flag or workflow changes.
