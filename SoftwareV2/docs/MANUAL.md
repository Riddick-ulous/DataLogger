# MANUAL – Prototype Workflows

Use this guide as the living quick reference for day-to-day tasks. All commands assume the repo root (`SoftwareV2/`) as the working directory unless noted otherwise, and Python 3.9 is on `PATH`.

## 1. SysAdmin-Menü & Device Prep (Discovery + Netzwerk)

### Schnellstart-Menü

Der SysAdmin-Helper kapselt alle typischen Aufgaben (Bootloader-Sync, Power-On, FindSys, Netzwerk-Push, Simulator). Gib nur noch Device-Angaben an – das Projekt wird interaktiv gewählt:

```powershell
python sysadmin/scripts/sysadmin_menu.py --device-root devices/local-sim --device-alias local-sim
```

- Beim Start fragt das Menü nach einem Projekt aus `projects/...`, sofern `--project-root` oder `--project-name` nicht gesetzt sind. Option „Change project“ erlaubt später den Wechsel, Option 8 legt neue Workspaces an.
- Option 1 baut nur die Artefakte (Export → Merge → Config → Layout), ohne Dateien ins Device zu kopieren. Danach kannst du die Ergebnisse per Netzwerk oder Debug-Menu weiterverteilen.
- Lang laufende Jobs (Power-On, FindSys) öffnen automatisch ein neues Terminalfenster. Dadurch bleiben Monitor und „Power-Up“ parallel sichtbar, während du im Hauptmenü weiterarbeitest.
- Alle Aktionen ziehen Runtime + Artefakte aus dem gewählten Projekt. Pfadangaben dienen nur noch zur Referenz – du musst sie nicht mehr bei jedem Befehl eintippen.
- Option 9 öffnet ein Debug-Submenü mit allen direkten File-Copy-Helfern (Deploy, Runtime-Sync, Bootloader-Sync). Diese Aktionen sind bewusst ausgelagert, um versehentliche Kopien an der Sandbox zu vermeiden.

### Projekte & Artefakt-Sets

- Aktuelles Projekt: `PICU_A100` (unter `projects/PICU_A100/` mit `project.json`, `artefacts/configs/default.toml`, `artefacts/log_layouts/default.toml`, `firmware/runtime/`). Hier liegt der komplette Firmware-Stand, der auf das Gerät geschrieben wird.
- Neues Projekt anlegen:

  ```powershell
  python sysadmin/scripts/new_project.py PICU_A101 --description "Next iteration" --use-default-configs --include-user-modules
  ```

  Ohne `--include-user-modules` wird nur der Firmware-Kern kopiert – hilfreich, wenn du reine Core-Änderungen vorbereitest. Das SysAdmin-Menü ruft denselben Flow über „Create new project workspace“ (Option 9) auf.

- Mehrere Artefakt-Sets (Configs, Loglayouts usw.) verwaltest du direkt im Projektordner. Dateien kannst du gezielt mit `push_via_network.py --file … --target artefact` oder per Menüpunkt austauschen.

### Netzwerk-Pipeline (Fallback ohne Menü)

1. Bootloader/Receiver/Discovery in die Device-Sandbox kopieren:

   ```powershell
   python sysadmin/scripts/sync_bootloader.py --device-root devices/local-sim --source-runtime projects/PICU_A100/firmware/runtime
   ```

2. Simuliertes Gerät einschalten (Receiver + Discovery laufen aus dem kopierten Runtime-Verzeichnis):

   ```powershell
   python devices/local-sim/runtime/power_on.py --device-root devices/local-sim --host 127.0.0.1 --port 9030 --discovery-address 239.42.0.1
   ```

   - Der Receiver validiert jede Datei via SHA-256 und verschiebt sie nach `artefacts/active`, `runtime/`, `logs/`, `state/`.
   - `state/network.toml` spiegelt Host/IP/Port wider und setzt `receiver_status` beim Start auf „online“ – `Ctrl+C` bringt ihn sauber zurück auf „offline“.

3. FindSys-Monitor starten (falls er nicht bereits aus dem Menü läuft):

   ```powershell
   python sysadmin/scripts/findsys.py --output sysadmin/state/findsys_devices.toml
   ```

   - Die Konsole bleibt statisch (ANSI-Clear) und zeigt jede Sekunde eine aktualisierte Tabelle.
- `sysadmin/state/findsys_devices.toml` dient als gemeinsame Registry für SysAdmin, SysInspect und CLIs. FindSys ergänzt pro Gerät `status` (active/offline) und `is_active`. Einträge bleiben sichtbar, auch wenn das Gerät ausgeschaltet wird – nach fünf verpassten Discovery-Zyklen färbt der Monitor den Status rot („OFFLINE“), aktive Geräte sind grün markiert.

4. Dateien per Netzwerk übertragen:

   ```powershell
   # Artefakt (z. B. Config) pushen
   python sysadmin/scripts/push_via_network.py --device local-sim --file projects/PICU_A100/artefacts/configs/default.toml --remote-name PICU_A100_config.toml --target artefact

   # Runtime als Zip-Paket aktualisieren
   python sysadmin/scripts/push_via_network.py --device local-sim --zip-dir projects/PICU_A100/firmware/runtime --target runtime --remote-name PICU_A100_runtime.zip
   ```

   - `--device <alias>` liest Host/Port aus `sysadmin/state/findsys_devices.toml`. Alternativ kannst du `--host` und `--port` manuell setzen.
   - Bei `--target runtime` entpackt der Bootloader das Zip und ersetzt den kompletten `runtime/`-Ordner.
   - Für lokale Tests darfst du weiterhin direkt Dateien im Device-Ordner überschreiben – Netzwerkpfad und manueller Kopierpfad landen im selben Sandbox-Verzeichnis.

### Debug: Direkte File-Copy-Optionen

Im SysAdmin-Menü findest du unter Option 9 die klassischen Kopierbefehle:

1. Deploy project (build + Kopie aller Artefakte) – identisch zu `deploy_project.py`.
2. Sync runtime aus dem Projekt in die Device-Sandbox.
3. Sync bootloader/receiver/discovery (ruft `sync_bootloader.py`).

Nutze diese Tools nur für lokale Tests; der Standardworkflow läuft über Netzwerk-Receiver und Bootloader.

## 2. SysAdmin – Build & Deploy

1. (Optional) Module oder Parameterquellen unter `sysadmin/modules/` und `sysadmin/params/` bearbeiten.
2. Artefakte in eine Device-Sandbox bauen und deployen (default `devices/local-sim/`):

   ```powershell
   python sysadmin/scripts/deploy_project.py --project demo_project --device-root devices/local-sim
   ```

   - Führt export -> merge -> config -> log-layout aus.
   - Kopiert `parameters.toml`, `config.toml`, `log_layout.toml` nach `<device-root>/artefacts/active/`.
   - Aktualisiert `<device-root>/state/device_info.json` (Hash, Slots, Projektname). Mit `--skip-build` nutzt du vorhandene Artefakte.

3. Discovery-Mock prüfen:

   ```powershell
   python sysadmin/scripts/discover_devices.py --device-root devices/local-sim
   ```

   `--json` liefert Rohdaten.

4. Runtime nach Deploy:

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

   Du kannst beide Flags kombinieren; Quellen sind `sysadmin/build/config.toml` bzw. `log_layout.toml`.

## 3. Firmware Simulation (Logger Runtime)

Den Logger-Simulator ausführen (liest deployte Artefakte, schreibt Logs und Laplist unter dem Device-Root):

```powershell
python devices/local-sim/runtime/simulate_logging.py --device-root devices/local-sim --cycles 50
```

- Schreibt `.dlg` + `.json` nach `<device-root>/logs/`.
- Aktualisiert `<device-root>/logs/laplist.toml` und `<device-root>/state/log_counter.txt`.
- `--cycles` steuert die Aufnahmelänge (Zyklen = Ticks bei maximaler Log-Rate).
- Reale Systemdaten? `psutil` (und optional `wmi`) installieren und `--metrics-source windows` setzen (`auto` ist Default). Für reine Demo-Werte `--metrics-source synthetic` verwenden.
- Kalibrierung via `config.toml`: z. B. `cpuLoadPercentGain`/`Offset` anpassen und mit `push_artifacts.py --config` auf das Gerät bringen.

## 4. SysInspector – Listing & Downloading Logs

1. Läufe aus der Device-Laplist anzeigen (und optional verwaiste Einträge entfernen):

   ```powershell
   python sysinspect/tools/list_laps.py --laplist devices/local-sim/logs/laplist.toml --clean-missing
   ```

2. Logs nach `sysinspect/logs/<device>/` kopieren:

   ```powershell
   python sysinspect/tools/download_logs.py --laplist devices/local-sim/logs/laplist.toml --mode latest
   ```

   Modi: `latest`, `all` oder `prompt`. Optional vorhandene `.json`-Dateien werden mitkopiert.

## 5. Inspecting / Converting / Testing Logs

Mit Logs direkt aus `<device-root>/logs/` oder nach dem Download:

```powershell
# Header + erste Samples
python sysinspect/tools/inspect_log.py devices/local-sim/logs/log_*.dlg

# Konvertierung nach JSON
python sysinspect/tools/dlg_to_json.py sysinspect/logs/local-sim/log_*.dlg

# Parameter-Serie anzeigen
python sysinspect/tools/view_log.py sysinspect/logs/local-sim/log_*.dlg --param cpuLoadPercent --limit 20

# Counter prüfen
python sysadmin/tests/verify_counter.py --log sysinspect/logs/local-sim/log_*.dlg --param-name testCounter
```

Schneller Log-Picker (inkl. optionaler Zeitreihen-Ausgabe):

```powershell
python sysinspect/tools/inspect_local.py --logs-dir sysinspect/logs/local-sim
```

`--auto-latest` springt direkt zur neuesten `.dlg`, `--no-series` unterdrückt den Zeitreihen-Dialog.

## 6. Full Example Workflow

End-to-End-Smoke-Test (build -> deploy -> simulate -> inspect -> verify):

```powershell
python sysadmin/scripts/run_example.py
```

Der Ablauf führt `deploy_project.py` aus, startet den Simulator (50 Zyklen), druckt/exportiert das neueste Log und ruft den Counter-Test auf.

## 7. Troubleshooting Tips

- Artefakte fehlen? `deploy_project.py` ohne `--skip-build` neu ausführen.
- Keine Logs? Sicherstellen, dass `simulate_logging.py --device-root …` lief und `<device-root>/logs/laplist.toml` existiert.
- Anderes Projekt/Gerät? `--project`, `--device-name`, `--device-id`, `--device-root` an den Deploy-Skripten setzen – Discovery-Ausgabe und Download-Ordner spiegeln das wider.

## 8. Live-Streaming-Raten

- Live-Layouts (Slots 0-7) nutzen standardmäßig 5 Hz pro Parameter, damit Dashboards auch bei vielen Signalen flüssig laufen.
- Für einzelne Debug-Signale dürfen höhere Raten (bis 100 Hz) angefordert werden. Die Rate landet später im jeweiligen `live_layout_slotX.toml`, sodass z. B. ein Parameter im Live-Window mit 100 Hz aktualisiert wird, während der Rest bei 5 Hz bleibt.
- Der Firmware-Verteiler muss zwei Pfade bedienen: lokales Vollraten-Logging (`.dlg`) bleibt unverändert, Live-Signale werden entsprechend der angeforderten Rate downsampled. Der Simulator bildet dieses Verhalten schrittweise nach, sobald der Live-Pfad implementiert ist.

Halte diese Datei aktuell, sobald sich Flags oder Workflows ändern.
