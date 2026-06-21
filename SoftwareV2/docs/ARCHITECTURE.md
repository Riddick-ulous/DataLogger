# Prerequisites & Quickstart
- Python 3.9+ (no external deps yet; scripts use built-in modules plus the local `simple_toml.py` helper).
- Run `python sysadmin/scripts/run_example.py` from the repo root to execute the full workflow: export module params, merge, build config + log layout, run the firmware simulator, inspect/convert the latest `.dlg`.
- For a new AI session, share this prompt:
  ```
  You are joining the DataLogger SoftwareV2 project mid-stream. Key docs in the repo:
  - docs/ARCHITECTURE.md – overall system design (multi-loop logging, SysAdmin/SysInspector roles, streaming formats).
  - docs/IMPLEMENTATION_STATUS.md – current simulation prototype workflow (params merge, config/log layout generation, logging simulator, how to run `python sysadmin/scripts/run_example.py`).
  - docs/FUNCTION_LIBRARY.md – catalog of existing scripts/functions.
  - docs/DEPENDENCIES.md – environment steps (base + full debug).
  Assume Python 3.9 environment. Continue implementation using these files and keep artifacts under SoftwareV2/.
  ```

# Datenlogger Software - Architektur-Entwurf

## Ziel & Scope
- Echtzeitfaehiger Datenlogger auf RasPi/Linux mit drei Tasks: RT-Loop (Steuerung), Logging (Persistenz/Streaming), Kommunikation (PC <-> Board).
- Logging ist nur ein Teil: die Architektur umfasst auch ein PC-Tool fuer Konfiguration/Discovery/Live-Visualisierung sowie SPI-Anbindungen zu STM32-Boards fuer analoge Kanaele und CAN-Features.
- Feste Lograten: 1000 Hz, 500 Hz, 200 Hz, 100 Hz, 50 Hz, 10 Hz, 1 Hz. Jede Rate ist einer Logliste zugeordnet und besitzt eine feste Modulo-Bedingung bezogen auf `loop_counter`.

## Repository- & Artefakt-Trennung
- Top-Level-Struktur:
  - `docs/`: zentrale Architektur-/Implementierungs-/Dependency-Dokumente (diese Datei, Funktionskatalog, Statusberichte).
  - `sysadmin/`: PC-Tool + Build-Host. Beinhaltet Module (`sysadmin/modules`), Parameterquellen (`sysadmin/params`), Skripte (`sysadmin/scripts`), Tests (`sysadmin/tests`) und den Build-Output (`sysadmin/build`). Hier laufen Param-Makros, Config-/Loglayout-Generatoren, Deployment-/Flash-Skripte und spaeter die GUI (SysAdmin).
  - `projects/<Name>/firmware/`: RasPi-Projektordner je Projekt (Usercode, Runtime). `firmware/runtime` enthaelt aktuell den Python-Simulator; reale Builds landen hier ebenfalls.
  - `devices/`: Deploy-Ziele (z. B. `devices/local-sim/` als Mock-Geraet) mit Unterordnern `artefacts/active`, `logs/`, `state/`.
  - `sysinspect/`: Analyse-/Diagnose-Tools (SysInspector). `sysinspect/tools` hostet CLI/GUI-Komponenten wie `inspect_log`, `dlg_to_json`, `view_log`, kuenftig Realtime-Stream-Listener, Plotter und Downloader.
- Artefakt-Typen:
  1. **SW-Projekt (ProjectPackage)** – kompletter RasPi-Code inkl. generierter `parameters.toml`. Kann als Ordner archiviert werden; SysAdmin oeffnet/schliesst Projekte direkt aus diesem Verzeichnis und triggert Builds/Flash.
  2. **ConfigSet** – eine oder mehrere `config_*.toml`, die nur beschreibbare Parameter enthalten (Teilmenge von `parameters.toml`). SysAdmin erzeugt/verwalten sie, pusht/pullt sie zum/vom Logger, RasPi liest die aktive Datei beim Boot.
3. **LogLayoutSet** – `log_layout.toml`, `realtime_layout.toml`, `dynamic_table_<page>.toml`. Jede Datei beschreibt ein Subset loggbarer Parameter nebst Rate; SysAdmin liefert diese Dateien gemeinsam mit dem Projekt, Logger wendet sie direkt an.
- Ownership & Workflow:
  - SysAdmin haelt das komplette Projekt (Code + Generatoren) lokal, startet Builds, erstellt `parameters.toml` aus dem Code (Makro-Lauf), generiert Config/Log-Tabellen und uebertraegt anschliessend **nur** die fertigen Artefakte (inkl. Firmware-Binary) ins Zielgeraet (`devices/<Name>/…`).
  - Der RasPi konsumiert ausschliesslich diese gelieferten Dateien; auf dem Ziel laufen keine Code-Generatoren. Ein Projektwechsel ist ein Ordnerwechsel: im SysAdmin-Tool Projekt auswaehlen -> Deploy -> Device erhaelt neue Firmware + TOMLs.
  - SysInspector besitzt keinen Zugriff auf Build-Systeme; stattdessen liest er `<device>/logs/laplist.toml`, laedt selektiv `.dlg`-Dateien, konvertiert sie (`dlg_to_json`), visualisiert sie (`view_log`/Plots) und verbindet sich auf Wunsch mit dem Realtime-Stream (UDP/TLV) oder Live-JSON (Read-Only Slots 1-7). Ein Modul fuer die Laplist-API sowie Realtime-Stream-Anbindung lebt deshalb im `sysinspect/`-Bereich.
- CLI-Workflows (Simulation):
  - `python sysadmin/scripts/deploy_project.py --project demo_project --device-root devices/local-sim` – Build (Export/Merge/Config/Loglayout) + Kopie nach `<device-root>/artefacts/active`, Update von `<device-root>/state/device_info.json`.
  - `python sysadmin/scripts/discover_devices.py` – Discovery-Mock, zeigt Device-ID, Slots, Parameterhash.
  - `python projects/PICU_A100/firmware/runtime/simulate_logging.py --cycles 50` – erzeugt `.dlg` + `.json` in `<device>/logs/`, pflegt `laplist.toml`.
  - `python sysinspect/tools/list_laps.py` – Lapliste anzeigen; `python sysinspect/tools/download_logs.py --mode latest` – Download nach `sysinspect/logs/<device>/`.
  - Nach Download stehen `sysinspect/tools/inspect_log.py`, `dlg_to_json.py`, `view_log.py` und `sysadmin/tests/verify_counter.py` auf die lokalen Dateien zur Verfuegung.

## Systemuebersicht
- Prozesse/Threads
  - Mehrere RT-Loops: `rt_loop_fast`, `rt_loop_medium`, `rt_loop_slow`, ... je nach Rate; alle folgen init/main/end, laufen aber mit eigener Frequenz und schreiben in ihre Ringbuffer.
  - `logging_task`: Entleert Log-Ringbuffer aller Loops (priorisierte Sammel-API), schreibt Datei oder streamt.
  - `comm_task`: Netzwerk I/O, parst Protokoll, fuellt Queues fuer Parameter- und Log-Updates.
  - `discovery_task`: Dedizierter Thread fuer mDNS/UDP-Broadcast, Antwort auf Discovery-Requests.
  - Optional weitere Threads: SPI-Gateways zu STM32-Applikationen oder CAN-Forwarder.
- Datenpfade
  - PC -> `comm_task` -> `ParamUpdateQueue`/`LogConfigQueue` -> jeweilige `loop_init_phase` -> `params_set_value` / `log_config_apply`.
  - Jede Loop-Endphase -> `log_collect_cycle(rate_id)` -> Rate-spezifischer Ringbuffer -> `logging_task` -> Datei/Stream.
  - `logging_task` verteilt Batches optional an `comm_task` fuer Live-Stream (lockfreie SPSC-Puffer).
  - SPI-Bridges (STM32) -> `hw_*` -> Parameter/Sensorwerte -> Logging/PC.
- RT-Loop-Initialisierung
  - Zentraler Aufruf `rt_loop_init(loop_id, rate_hz)` setzt Zyklustimer, Buffer und Loop-spezifische Hook-Tabelle auf. Unterstuetzte Frequenzen entsprechen exakt den Lograten: {1000, 500, 200, 100, 50, 10, 1} Hz. Andere Frequenzen werden abgewiesen, damit Logik/Rate-Divider konsistent bleiben.
  - `rt_loop_schedule()` startet fuer jede aktivierte Frequenz einen eigenen Thread (prioritaetssortiert); aus Sicht des User-Codes bleibt das API gleich (`loop_init/main/end`).

## Moduluebersicht
### Firmware (RasPi-Projekt)
- `main.c`: `main()`, `system_init()`, Start der Threads (`rt_loop_init()` mit Ratevorgabe), Start Discovery-Service.
- `loop.c/h`: `rt_loop_task(loop_id)`, `loop_init_phase(loop_id)`, `loop_main_phase(loop_id)`, `loop_end_phase(loop_id)`, `loop_counter[loop_id]` + Divider.
- `params.c/h`: Parameter-Registry (ID <-> Name <-> Typ <-> Adresse); API: `params_init_from_config()`, `params_get/set_value()`, `params_get_desc()`, `params_export_for_pc()`.
- `config.c/h`: Laden von Defaults aus TOML (`config.toml`), Anwenden auf Registry, Persistieren und Versionieren der PC-Tool-Konfiguration.
- `comm.c/h`: Netzwerk (TCP/UDP), Discovery (mDNS/UDP-Broadcast), Parser, `ParamUpdateQueue`, `LogConfigUpdateQueue`, `comm_send_param_list()`, `comm_send_live_data()`, CAN-/SPI-kommandos an STM32.
- `logging.c/h`: Loglisten fuer jede feste Rate, `log_collect_cycle()`, `log_buffer_push/pop()`, `logging_task()`, Weiterleitung an `comm_task`.
- `hw.c/h`: Hardwareabstraktion (Sensor/Aktor, Timestamps, Sleep, SPI-Bridges, CAN/SPI Konnektoren, Weitergabe von Param-Updates an STM32).
### PC-Tool (Host-Projekt)
- `sysadmin/pc_tool`: GUI/CLI fuer Discovery, Config-Editor, LogConfig-Manager, Live-View, DBC-Importer, Parameter-Mapping zu STM32/CAN, Deployment von `config.toml`, `parameters.toml`, `log_layout_*.toml` sowie Flash/Projektwechsel.
- Module: `discovery_client`, `config_editor`, `log_layout_designer`, `dbc_manager`, `live_viewer`, `firmware_bridge`.

## Datenmodelle & Strukturen
- Parameter
  - `ParamType` (u8/u16/u32/i32/f32/bool).
  - `ParamValue` union.
  - `ParamDesc { uint16_t id; const char *name; ParamType type; void *addr; uint8_t producer_loop; uint8_t producer_source; }` (id == Index fuer O(1)-Zugriff, `producer_source` unterscheidet RasPi-Variablen, STM32-Spiegel, Virtuelle Signale).
  - `ParamDesc g_params[]; uint16_t g_num_params`.
- Queues
  - `ParamUpdate { uint16_t id; ParamValue v; uint8_t target_loop; }` in `ParamUpdateQueue` (Ringbuffer). Jede `loop_init_phase()` zieht nur Updates, die fuer ihre Loop relevant sind.
  - `LogConfigUpdate { uint16_t id; LogRate rate; uint8_t producer_loop; }` in `LogConfigUpdateQueue`.
- Logging
  - Loglisten: `log_1000_ids[]`, `log_500_ids[]`, `log_200_ids[]`, `log_100_ids[]`, `log_50_ids[]`, `log_10_ids[]`, `log_1_ids[]`; je `num_log_*` und Modulo-Divider; Zuordnung enthaelt auch Producer-Loop-ID.
  - `LogRate` enum spiegelt die sieben Raten.
  - `LogEntry { uint32_t ts_us; uint16_t id; ParamValue v; uint8_t rate_id; uint8_t producer_loop; }`.
  - `LogEntryRingBuffer`: SPSC pro Loop/Rate oder gemeinsamer Multi-Producer-Buffer mit lockfreier Mehrfachproduktion; `logging_task` konsumiert zyklisch, liefert Batches an Datei und optional `comm_task`.
- HW & Bridges
  - `hw_get_timestamp_us()`, `hw_sleep_until_next_cycle()`.
  - `hw_spi_bridge_read(struct stm32_frame *out)`, `hw_can_forward(...)`, `hw_read_sensor_x()`, `hw_write_actuator_y()`.

## Ablauf (Sequenzen)
- Startup
  1. `system_init()`: `hw_init()`, `params_init_from_config()`, `log_config_init()`, `log_buffer_init()`, Start Discovery-Announce.
  2. Threads starten: `logging_task`, `comm_task`, `discovery_task`, mehrere `rt_loop_task`s, optional SPI-Gateway.
  3. PC-Tool findet das Geraet via Discovery, laedt Parametertabelle (`comm_send_param_list()`), laedt/erstellt Config.
- RT-Zyklus (`rt_loop_task`)
  1. `loop_init_phase()`: `apply_param_updates()` (Queue leerraeumen -> `params_set_value()`), `log_config_apply_queued_updates()`.
  2. `loop_main_phase()`: Sensoren lesen (lokal und via SPI), Regelung/Applikationslogik, Aktoren schreiben.
  3. `loop_end_phase()`: `loop_counter++`, `ts = hw_get_timestamp_us()`, `log_collect_cycle(ts)`, `hw_sleep_until_next_cycle()`.
- PC Param-Update
  - PC sendet `SetParam(id, value)` -> `comm_on_rx_packet()` -> `ParamUpdateQueue.push` -> `loop_init_phase` -> `params_set_value` -> wirksam ab naechster `loop_main_phase`.
- PC Log-Konfig / dynamische Tabellen
  - PC sendet `SetLogRate(id, rate)` -> `LogConfigUpdateQueue.push` -> `log_config_apply_queued_updates` -> Parameter springt in neue Logliste und erhaelt Producer-Loop-Info.
  - Fuer Live-Tabellen erstellt das PC-Tool dynamische Sichten (Subset IDs + Rate). Board aktualisiert Loglisten entsprechend; PC tauscht Layouts im Betrieb aus; Rate darf Loop-Frequenz nicht ueberschreiten (Metadaten check).
- Discovery & Session
  - Board broadcastet Name/Capabilities zyklisch (UDP/mDNS). PC scannt Netzwerk, zeigt Boards an, baut TCP/UDP-Session mit Authentifizierung auf.
- SPI/STM32 Pfad
  - STM32 liefert Rohdaten (Analog/CAN) via SPI Frames. `hw_spi_bridge_read()` entpackt Frames -> Parameterarray -> Logging/PC.

## Kommunikationsprotokoll (Minimalvorschlag)
- Transport: UDP fuer Discovery (Broadcast), TCP als Basistransport fuer Steuerung + Live-Daten. Spaeter optional Umstieg auf QUIC/Rel-UDP falls Latenz/Packetloss-Bedarf steigt.
- Nachrichtenformat (little-endian):
  - Header: `uint8_t msg_type; uint8_t flags; uint16_t payload_len; uint32_t seq;`
  - Typen:
    - `0x01 SET_PARAM { uint16_t id; ParamValue }`
    - `0x02 SET_LOG_CFG { uint16_t id; uint8_t rate }`
    - `0x03 GET_PARAM_LIST {}` -> Antwort `0x83 PARAM_LIST` (Sequenz aller `ParamDesc`).
    - `0x04 GET_CONFIG {}` / `0x05 SET_CONFIG { blob }` fuer Persistenz.
  - `0x06 LIVE_LAYOUT { slot_id, count, [param_id, rate]... }` - Liste der vom PC-Tool berechneten Parameter (Dynamic-Table pro Page/Slot). Keine XML-Daten im Protokoll.
    - `0x10 LIVE_DATA { repeated LogEntry }` (nur TX vom Board, verschiedene Raten moeglich).
    - `0x11 SET_REALTIME_LAYOUT { stream_id, count, [param_id]... }` – SysAdmin sendet Realtime-Liste (z. B. für SysInspector). Logger bestätigt mit `0x91`.
- Backpressure: Wenn Queues voll sind -> Drop mit Countern (`comm_stats_dropped`, `log_stats_overflow`). PC-Tool liest Counters ueber Diagnose-Nachricht.
- Validierung: Parameter dürfen in einer Layout-Nachricht nicht doppelt vorkommen; Logger meldet `LIVE_LAYOUT_NACK` mit Fehlercode. Falls gleiche ID mit unterschiedlichen Raten angefordert wird, gilt die höhere Rate oder die Nachricht wird abgewiesen (konfigurierbar).
- Integritaet: Jede Nutzlast enthaelt einen CRC-32C (oder CAN-kompatibel) ueber Header+Payload. Bei Parametrierungen in Richtung ECU/STM32 erfolgt zusaetzlich eine End-to-End-Bestaetigung (STM sendet ack mit CRC), damit keine fehlerhaften Werte wirken.
- Auth/Access-Control: Discovery-Antworten enthalten nur Minimalinfos. Voller Zugriff (Config, Logging, Live-Daten) erfordert Session-Keys, die beim Pairing (per USB oder initialer Code-Eingabe) erzeugt und in `hardconfig.toml` auf dem Logger sowie verschluesselt im PC-Tool gespeichert werden. Es existieren 8 Slots (`session_slot[0..7]`): Slot 0 ist exklusiv fuer Parametrierung/Schreibzugriffe reserviert, Slots 1-7 sind Read-Only (Live-View, Logs). Parallelbetrieb: bis zu 8 Clients koennen gleichzeitig verbunden sein, pro Slot ein Client. Message-Header enthalten `session_id`, `slot_id` und `nonce`, um fremde Pakete frueh zu verwerfen; PC-Tool zeigt belegte Slots, erlaubt gezieltes Freigeben/Reservieren, warnt bei Schreib-Konflikten und setzt Heartbeats/Timeouts. Verbindungsablauf:
  1. User waehlt Slot im PC-Tool (Dropdown 0-7) und klickt „Verbinden“.
  2. Tool sendet `SESSION_REQUEST {slot_id}` (inkl. Key-ID); Logger antwortet `SESSION_ACCEPT` oder `SESSION_BUSY`.
  3. Nach `SESSION_ACCEPT` uebertraegt der Client sofort seine `LIVE_LAYOUT`; Logger bestaetigt und startet slotgebundenen Stream.
  4. Regelmaessige `SESSION_KEEPALIVE`; bei Abbruch/Fehler `SESSION_RELEASE` oder Timeout -> Slot frei. Heartbeat-Timeouts werden als Event geloggt; PC-Tool zeigt verlorene Slots an.

## Logging-Format & Metadaten
- Primarformat: `.dlg` Binärdateien (performanceoptimiert). Header enthaelt Version, Board-ID, `log_counter` (64-bit persistent Global-ID), Session-Metadaten (Fahrer, Strecke, Fahrzeug, Ort, Notizen) und optional gehashte `parameters.toml` Checksums.
- Datensatz: `[ts_us:u32][id:u16][rate:u8][type:u8][value:var][abs_counter:u64]`. `abs_counter` zaehlt global hoch (persistiert in `hardconfig.toml` und nur durch Komplett-Flash-Reset zurueckgesetzt).
- Debug/Analyse: Separater Converter (`dlgtool`) erzeugt JSON (oder CSV auf Wunsch) aus `.dlg`, fuegt Metadaten hinzu und erlaubt Filter. JSON-Export folgt Schema `{ "timestamp": ..., "param": "engine_speed", "value": ... }`.
- Feste Dateien pro Session (Timestamp + `log_counter` im Namen), Rotation nach Groesse/Zeit. Logging-Thread entleert Ringbuffer, optional streamt er identische Daten an PC.
- Puffer: separate Ringbuffer pro Rate oder ein globaler Buffer mit Prioritaetsregeln.
- Zusatz-Metadaten stammen aus `session_meta.toml` (Fahrer, Strecke, Auto, Ort) die das PC-Tool vor Logstart setzt; Logger schreibt Kopie in jede `.dlg`.
- Logverzeichnis: der Logger pflegt `laplist.toml` im Log-Ordner. Jede Zeile enthält `abs_counter`, Dateiname, Start-/Endzeit, Session-Meta-Hash und Dateigröße. SysInspector nutzt diese Liste, um gezielt `.dlg`-Dateien zum Download auszuwählen.

## Logging State & Trigger
- State-Machine: `IDLE` (bereit), `LOGGING` (aktiv), `DOWNLOADING` (Streams gestoppt, Dateien werden kopiert), `BOOT` (Runtime deaktiviert). `runtime_state.toml` hält die Flags (`log_state`, `logging_enabled`, `boot_mode_request`, `boot_mode_active`) fest und wird sowohl vom `RuntimeManager` als auch vom Control-Channel aktualisiert.
- Triggerquellen:
  - `bLogManual`: boolscher Parameter (Motionapplied-Prefix) den das PC-Tool setzt/cleart.
  - Zukunft: externe Trigger (GPIO, CAN-Event). Alle laufen ueber `log_trigger_request(source_id)`.
- Start/Stop: `bLogManual` wird aktuell vom `RuntimeManager` überschrieben; `device_control.py start_logging/stop_logging` toggelt das Flag und setzt das State-Feld `logState`. Stop während `DOWNLOADING` wird automatisch ausgelöst, wenn `pause_for_download` angefordert wird. Nach `resume_after_download` wird ein neues `.dlg` erzeugt und der absolute Counter hochgezählt.
- Boot-Mode: Der Bootloader liest `runtime_state.toml`. `enter_boot_mode` setzt `boot_mode_request=true`, beim nächsten Power-On läuft nur der Bootloader (Runtime bleibt gestoppt). `start_runtime` löscht `boot_mode_active` wieder oder ein Reboot ohne gesetztes Flag startet die Runtime automatisch.
- PC-Tool zeigt Status (Ampel) und erlaubt manuelles Start/Stop nur wenn Session-Key aktiv ist.
- Hardconfig enthaelt `log_counter` sowie Flags (z. B. `auto_start_on_power`), die definieren ob nach Boot automatisch geloggt wird.

## Datenpfade: Logging vs. Realtime vs. Live
- **Onboard Logging (`.dlg`)**: Hochfrequent, lokal auf SD/Flash. Steuerung via `log_layout_*.toml`. Streams nur an PC bei Bedarf (Datei-Transfer).
- **Realtime Stream**: Separate Liste `realtime_layout.toml` (Parameter + Rate). Logger verschickt kontinuierlichen Multicast/UDP-Stream mit hohem Durchsatz (bis 20k-30k Werte/s). Format: Binäres TLV (kompakt, feste Header). Kein lokales Speichern; Host entscheidet ueber Recording. Enthält Session-Metadaten + `abs_counter`.
- **Live Tabs (Slot-basiert)**:
  - Auf PC-Seite beschreibt SysAdmin die Widgets deklarativ und erzeugt daraus `dynamic_table_<page>.toml` (Parameterliste + Rate).
  - Das Dynamic-Table-File geht per `LIVE_LAYOUT` an den Logger, der – falls `network.live_enabled = true` ist – einen eigenen Live-Thread (`runtime/live_stream.py`, TCP-Port `network.live_port`, Default 9041) startet und die IDs als JSON Lines (1-5 Hz, 100-200 Parameter) über die Slot-Verbindung streamt. Ist das Flag deaktiviert, bleibt der Thread aus und der Discovery-Eintrag veröffentlicht `live_port = 0`.
  - Der Live-Stream laeuft im Simulator als separater Prozess (power_on startet live_stream.py), damit der Control-Receiver nicht blockiert. Der Stream schreibt Metriken in state/system_logs/live_stream_stats.json.
  - PC-Tools (SysAdmin/SysInspector) starten die Live-spezifische Pipeline erst, wenn sie selbst mit `--enable-live` laufen und der Discovery-Eintrag einen gültigen `live_port` meldet. Ohne diese Voraussetzungen bleiben Dynamic-Table-Pushes und GUI-Aufrufe No-Ops, damit der restliche Workflow unbeeinflusst bleibt.
  - Das PC-Tool aktualisiert seine Widgets auf Basis derselben Layout-Definitionen. Beim Tab-Wechsel schickt es sofort das neue Dynamic-Table-Set; der Logger best?tigt und verwendet es f?r den Slot.
  - Priorit?t bleibt `.dlg` > Realtime > Live, damit der Live-Stream immer nachrangig zu Recording und Realtime-Verbindung ist.
- **Rollen**: Live-Layouts/Config liegen beim SysAdmin (PC-Tool). Der Realtime-Stream kann zusätzlich von einem SysInspector-Tool konsumiert werden (reine Datenanalyse, read-only). Nur der Live-Stream ist bidirektional (PC sendet Layout, Logger sendet Daten). Realtime und `.dlg` sind unidirektional (Logger -> PC).

Gemeinsame Pufferstrategie:
- RT-Loops schreiben alle Messwerte nur einmal pro Zyklus in ihre `log_sink[loop_id]` Ringbuffer (neutrale `LogEntry`).
- `logging_task` ist der zentrale Konsument und verteilt jede Charge an drei Sinks:
  1. `.dlg`-Writer,
  2. Realtime-TLV-Streamer,
  3. Slotbasierte Live-JSON-Dispatcher.
- Sinks führen eigene Downsampler aus:
  - `.dlg`: exakt den Loglisten folgend (keine zusätzliche Rate-Anpassung).
  - Realtime: Filter aus `realtime_layout`, kurzer Zwischenspeicher, bündelt TLVs.
  - Live: pro Slot Filter (IDs aus `dynamic_table_<page>.toml`), Timer 1–5 Hz.
- Drop-Policy & Priorität:
  - `.dlg`: darf nicht droppen; bei Überlast → kritischer Fehler, optional Notfall-Drop mit Statusmeldung (z. B. `LOG_STATUS`, diag-Parameter, loggable `pLogErrors`).
  - Realtime: kleiner Buffer bündelt TLVs; bei Überlauf droppen, Counter `realtime_drops` erhöhen (als Parameter exportiert).
  - Live: JSON Lines können verworfen werden; pro Slot gibt es einen Drop-Counter (`live_drops[slot_id]`), den das Tool ausliest und in der UI anzeigt (z. B. Ampel im Slot-Panel).
- Vorteil: RT-Loops bleiben minimal; `logging_task` entkoppelt Backpressure, verwaltet Stats und beliefert alle Streams über MPMC-Queues/Batches.

### Streaming-Formate
- **TLV (Realtime)**: Ein UDP-Paket enthält einen gemeinsamen Header (`magic`, `version`, `stream_id`, `timestamp_us`, `seq`). Danach folgen mehrere TLVs: `[param_id:u16][type:u8][len:u8/16][value:bytes]`. Alle Werte im Paket beziehen sich auf denselben Timestamp; der Empfänger muss nicht für jedes Sample eine Zeit senden. Datentyp-Codierung entspricht `ParamType`. TLVs können optional eine `rate_flags`-Bitmaske enthalten, um Ratewechsel anzuzeigen.
- **JSON Lines (Live)**: Jede TCP-Nachricht ist ein JSON-Objekt `{ "slot": 0, "ts_us": 123456, "entries": [ { "id": 12, "value": 1.23 }, ... ] }`. Timestamp pro Paket, nicht pro Parameter. Layoutwechsel signalisiert das PC-Tool implizit durch das Senden eines neuen `dynamic_table_<page>.toml`; Logger bestätigt mit `LIVE_LAYOUT_ACK`.

## Ringbuffer-Interaktion & Datenpfad
- Jeder RT-Loop besitzt einen eigenen Produzenten-Handle (`log_sink[loop_id]`) mit vorkonfigurierten Ringbuffern je Rate. `log_collect_cycle()` schreibt nur in diesen Puffer (SPSC).
- `logging_task` pollt alle Sinks (round-robin, priorisiert), schreibt `.dlg` und stellt Batches über MPMC-Queues den Realtime- und Live-Threads zur Verfügung. Diese Threads kümmern sich anschließend um Netzwerk (UDP-TLV bzw. JSON Lines).
- `comm_task` bedient TCP (Session/Live), setzt ACKs/Keepsalive und liest Stats von `logging_task`. Realtime-Streamer arbeitet eigenständig (UDP) und benötigt `comm_task` nur für Konfiguration (`realtime_layout`).
- Discovery-Events (z. B. Statusanfragen) laufen über `discovery_task`, das Statistiken vom `logging_task`/`comm_task` einsammelt und broadcastet.

## PC-Tools (SysAdmin & SysInspector)
- Rollenaufteilung:
  - **SysAdmin** (Slots 0-7, Slot 0 exklusiv für Writes) besitzt das komplette Projekt, generiert Artefakte, führt Discovery/Config/Loglayout/Live-Layout aus und bedient Flash/Deployment.
  - **SysInspector** ist read-only (Slots 1-7) und fokussiert sich auf Downloads (`laplist.toml` -> `.dlg`), Realtime-Stream-Empfang und Datenauswertung; es benötigt lediglich die gelieferten Artefakte plus Analyse-Tools (`dlg_to_json`, Viewer, Plotter).
- Discovery: Netzwerk-Scan via mDNS/UDP; zeigt Boards mit Name, Firmware, IP, Status.
- Konfigurationseditor: Parameterliste, Suchfilter, Einheiten; schreibt Config-Datei und uebertraegt sie (GET/SET_CONFIG).
- LogConfig-Designer: weisst Parameter den festen Raten zu, validiert Limits, synchronisiert mit Board.
- Tab-basiertes Live-GUI (SysAdmin-Tool):
  - Deklarative Layout-Verzeichnisse unter `sysadmin/layouts/<layout_id>/`, Manifest `sysadmin/layouts/layout_manager.toml`, Templates unter `sysadmin/layouts/templates/*.toml`. `layout.toml` beschreibt Metadaten/Bindings; jede Page liegt als eigene TOML unter `pages/<page_id>.toml` und kann Widgets/Container (inklusive `children`) verschachteln.
  - `sysadmin/layouts/layout_loader.py` validiert Templates/Binds und erzeugt automatisch das Binding-Subset (`dynamic_table_<page>.toml`). Diese Datei enthält exakt die Parameter/Raten, die der Live-Stream liefern muss.
  - Beim Seitenwechsel oder nach einem Connect sendet SysAdmin das Dynamic-Table-File über `device_control.py update_live_layout`. Der Receiver legt die Datei unter `devices/<alias>/state/live_layouts/` ab und aktiviert das Set für den Slot.
  - Für lokale Tests existieren `sysadmin/live/live_gui.py` (PySide6-Vorschau) und `sysadmin/live/dummy_stream.py` (JSON-Line-Generator). Beide lesen dieselben Layout-/Dynamic-Table-Artefakte, sodass Layout und Bindings ohne echtes Gerät validiert werden können.
  - Priorität: `.dlg` > Realtime > Live. Die Live-Widgets laufen bewusst mit niedrigen Hz (Standard 5 Hz, einzelne Widgets optional schneller), damit Netzwerk + GUI schlank bleiben.
- Live-Viewer: rendert die via XML definierten Seiten, wechselt ueber Tabs, aktualisiert Widgets mit Streamingdaten, unterstuetzt templating fuer wiederkehrende Layouts.
- DBC-Manager: importiert `.dbc`, mappt CAN-Signale auf Parameter-IDs, generiert `dbc_map.toml`, schiebt Frames/Kommandos an Board/STM32.
- Phase 5A konkretisiert diesen Pfad:
  - DBC ist die User-/Importquelle.
  - SysAdmin importiert die Datei und erzeugt normalisierte Artefakte unter `projects/<project>/artefacts/`.
  - Die Runtime liest bevorzugt `can_signal_catalog.toml`, `can_config.toml` und `can_routing_config.toml`.
  - Der STM bleibt ein technischer Raw-CAN-/CAN-FD-Router und bekommt keine DBC-Signalnamen, Units oder Skalierungen.
  - `local_node` bestimmt standardmäßig RX/TX-Rollen; `force_rx_messages`, `force_tx_messages`, `ignore_messages` und optionale `signal_overrides` korrigieren unvollständige DBCs.
  - Aus der Signalkonfiguration wird eine reduzierte Routing-Konfiguration für den STM abgeleitet, nicht die vollständige DBC selbst.
- Phase 5B1 ergänzt darüber den Runtime-Datenfluss:
  - `READ_CAN_RX_BATCH` liefert Raw-Frames vom STM.
  - Die Runtime lädt `can_signal_catalog.toml` und baut daraus einen Message-Lookup.
  - Raw-Frame -> Message Lookup -> Signaldecode -> CAN Parameter Store.
  - Logger und Live-Stream lesen CAN-Werte über den Runtime-Provider `stm32_can`, nicht über DBC und nicht direkt aus Simulatorobjekten.
  - Der STM bleibt weiterhin nur Raw-Router; er kennt keine Signale und keine Parameternamen.
- Phase 5B3/C1 erweitert den Pfad in beide Richtungen:
  - TX: `device_control.py can_set_signal` -> Receiver-Control-Action -> Runtime-TX-Control -> Signal-Encoding -> `SPI1_DATA / WRITE_CAN_TX_BATCH` -> STM-Routing -> VirtualCanBus.
  - RX-Simulation: normalisierte CAN-Artefakte -> DBC-basierter RX-Simulator -> Raw-Frame-Encoding -> VirtualCanBus -> STM -> `READ_CAN_RX_BATCH` -> Runtime-Decoder -> CAN Parameter Store.
  - CAN-Monitor/Eventlog bleibt bewusst Raw-Level und zeigt Richtung, ID, FD/Classic, DLC, Payload und Status (`tx_allowed`, `tx_rejected`), aber kein DBC-Decoding.
- Phase 5 GUI Foundation:
  - `sysadmin/core/channel_catalog.py` bildet projektbezogene Channels aus normalisierten Artefakten. GUI/CLI lesen keine DBC direkt.
  - Quellen sind CAN RX/TX, STM Telemetry, Runtime Control, Raspberry/Systemwerte und explizite Simulation.
  - `projects/<project>/artefacts/live_layout.toml` speichert GUI-Widgets per `channel_id`, Widgettyp und Grid-Position.
  - Die Textual SysAdmin UI ist der primaere Bedienpfad. `DBC / CAN -> Open DBC Manager` verwaltet nur DBC-Import, Registry, Enable/Disable/Remove und CAN-Rebuild.
  - `DBC / CAN -> Open Channel Browser` ist separat und zeigt den normalisierten Channel-Katalog; der Browser ist keine DBC-Importmaske.
  - DBC-Import extrahiert `local_node`-Kandidaten aus `BU_`, `BO_`-Transmittern und `SG_`-Receivern. Signalnamen-Duplikate in verschiedenen Messages bleiben gueltig und werden bei Parameter-/Channel-IDs message-spezifisch gescoped.
  - `Artefacts -> Build & Push Project Artefacts` baut Projektartefakte, fuehrt den CAN-Rebuild nur mit vorhandener DBC-Registry aus und pusht Config, DBC, CAN, Live-Layout und Log-Layout gebuendelt ueber den Netzwerkpfad.
  - `sysadmin/live/dbc_can_workspace.py` bleibt als experimentelle PySide6-Workspace fuer Debug/Inspiration erhalten, ist aber nicht der primaere Workflow.
  - `sysadmin/live/live_gui.py` bleibt PySide6-basiert. Mit `--project-root` ist links der Channel Browser, in der Mitte das aktive Live Layout und rechts das Properties Panel.
  - Das Live Layout in der Mitte ist die editierte Quelle (`live_layout.toml`), keine separate Preview.
  - Control Widgets senden ueber den bestehenden Netzwerkpfad `can_set_signal`; sie umgehen weder Runtime-TX-Control noch STM-Routing.
  - Echtes Drag-and-Drop, Kontextmenues und ein polierter Graph-Renderer bleiben UI-Ausbau, nicht Protokoll-/Runtime-Voraussetzung.
- Firmware- und SPI-Monitor: Diagnose fuer STM32-Bridges (Frame Counter, Fehlerstatus), Status der CAN-Schnittstellen.
- Realtime-Streaming (SysInspector-Tool): Separates Tool (read-only) konsumiert den TLV-Multicast (Konfiguration `realtime_layout.toml`). Dient für Hochfrequenz-Analyse/LTE-Streaming, keine Gegenrichtung; Konfiguration erfolgt über SysAdmin (legt `realtime_layout` fest), Nutzung/Visualisierung im SysInspector.
- Logfile-Verwaltung (SysInspector): Logger pflegt `laplist.toml` (Liste aller vorhandenen `.dlg`-Dateien mit `abs_counter`, Zeitstempel, Meta). SysInspector kann diese Liste abfragen, Downloads anfordern (nach `log_counter`/Index) und Transferstatus überwachen sowie die Dateien strukturiert unter `sysinspect/logs/<device>/<abs_counter>.dlg` + `.json` ablegen.

### PC-Tool Architektur (Python-basiert)
- Stack: Python 3 + Qt (PySide6/PyQt) fuer GUI, asyncio/Twisted fuer Netzwerk, `tomllib` oder `tomli` fuer TOML, `lxml` fuer XML.
- Module:
  - `core/session.py`: Slotwahl, SESSION_REQUEST/ACCEPT/BUSY, Keepalive, Slot-Freigabe.
  - `net/transport.py`: TCP-Client (Config/Live), UDP-Multicast Listener (Realtime), `.dlg` Downloader.
  - `config/toml_manager.py`: Lesen/Schreiben von `config.toml`, `realtime_layout.toml`, `session_meta.toml`, `parameters.toml`.
  - `live/layout_loader.py`: Parser/Validator fuer Layout-TOMLs und Widget-Templates (bindet `sysadmin/layouts/layout_loader.py`).
  - `ui/main_window.py`: Hauptfenster mit Slot-Panel, Tab-Ansicht, Statusanzeige.
  - `ui/tab_editor.py`: visueller Editor/Wizard fuer Seiten, drag & drop.
  - `ui/widget_palette.py`: Palette definierter Widgets (Numeric Display, Balkendiagramm, Trend/Sparkline, Boolean-Lampe, Gauge, Text).
- Layout-/Template-Struktur:
  - `sysadmin/layouts/sysadmin_default/layout.toml`:
    ```toml
    layout_id = "sysadmin_default"
    [[pages]]
    id = "overview"

      [[pages.widgets]]
      id = "cpu_load"
      template = "numeric_large"
      binding = "cpu_load"
    ```
  - `sysadmin/layouts/sysadmin_default/pages/overview.toml` enth?lt die eigentliche Page/Bildschirmkonfiguration. Widget-Template `sysadmin/layouts/templates/numeric_large.toml` definiert Defaults (Min/Max, Farben, Einheiten). Container-Templates erlauben `children`, andere Widgets ber?cksichtigen z.?B. `display`, `style`, `position`.
- Workflow:
  1. User bearbeitet `sysadmin/layouts/<name>.toml` (oder kuenftig per Editor) und definiert Seiten, Widgets, Container sowie Bindings. Templates liefern Defaults; Override-Felder (`display`, `style`, `position`) bleiben problemlos editierbar im Klartext.
2. Beim Aktivieren einer Seite lädt das Tool das Layout-TOML, validiert es (Template-Versionen, Bindings) und erzeugt automatisch das Binding-Subset (`dynamic_table_<page>.toml`) für den verbundenen Slot.
  3. Renderer und Netzwerkpfad teilen sich dieselbe Layout-Struktur: Renderer zeigt Widgets lokal an, der Netzwerkpfad schickt das Binding-Subset als `LIVE_LAYOUT` an das Geraet und startet den JSON-Line-Stream fuer genau diese Parameter.
- Realtime-Stream Listener: Python-Modul (im Repo `sysinspect/tools/realtime_stream.py`, später GUI), das Multicast-UDP empfängt, optional aufzeichnet (JSON Lines) oder an LTE-Client weitergibt.
- Wizard: Editor selbst fungiert als Wizard; spaeter optional geführter Assistent, der Template-Sets (z. B. Standard-Motorseite) generiert.

## Wiederverwendung aus Vorgängerimplementierung
- **Metadaten-Pipeline**: Die bestehenden Python-CLIs `pi_metadata_export` und `metadata_merge` (siehe Altprojekt `Software/raspi`) bleiben erhalten. Sie erzeugen zunächst `pi_params.toml` (RasPi) und `stm_params.toml` (STM). Anschließend führt das Merge-Tool beide Dateien zu einem konsolidierten `parameters.toml` zusammen, welches wiederum als Basis für `config.toml`/`log_layout_*.toml` dient.
- **RasPi-Runtime & CLI**: Der frühere `LoggingSession` / `LoggingRuntime` Stack inkl. `python -m datalogger start/status/stop` wird in V2 weiterverwendet. Anpassungen: Einlesen der neuen TOML-Layouts, Slot-basierte Live-Konfiguration, Export der Drop-Counter/Status-Parameter.
- **Discovery/Device Listener**: Das alte UDP/mDNS `device_listener`-Modul bildet die Basis für `discovery_task` & die SysAdmin-Suche. Lediglich die Session-Slot-Infos und Hash/Version von `parameters.toml` wurden ergänzt.
- **Binary Log Tools**: Bestehende `dlg_to_csv`/`BinaryLogWriter`-Implementierungen aus `Software/raspi` wandern unverändert herüber; sie werden um die neuen Metadaten (`laplist.toml`, Session-Hash) erweitert.
- **STM↔Pi SPI-Protokoll**: Der definierte Befehls-Satz (`HELLO`, `UPLOAD_CONFIG`, `START_STREAM`, `STOP_STREAM`, `HEARTBEAT`) inkl. CRC-Checks wird als Grundlage übernommen. Zusätzlich kommt der neue Parameter-Merge (`params_stm.toml`) und Fehlerlogging (`producer_source = stm32_x`) hinzu.
- **CLI-Landschaft**: Tools wie `metadata_merge`, `device_listener`, `pi_metadata_export` bleiben eigenständige Module, werden aber direkt im SysAdmin-Tool eingebettet (z. B. „Param-Version prüfen“, „Discovery“). Damit nutzen wir die funktionierende Alt-Implementierung, vermeiden aber redundante Workflows.

## CAN/STM32/DBC Workflow
### Anforderungen an die Firmware (RasPi + STM32)
- `comm_task` akzeptiert `DBC_UPLOAD` (binär oder komprimiert) sowie `DBC_ACTIVATE` Kommandos; Parser schreibt Dateien als TOML (`dbc_map.toml`) auf lokales Storage und signalisiert STM32 uebr die SPI-Steuerverbindung.
- `hw_spi_bridge` erweitert um Nachrichtenklassen:
  - Parameter-Update vom PC -> RasPi -> STM32: SPSC-Queue `stm_param_queue`, 16-bit ID innerhalb STM-Namespace, ack via SPI.
  - Logging vom STM32 -> RasPi: STM32 liefert Messwerte/Status in Frames; RasPi mapped sie auf globale `ParamDesc` IDs mit `producer_source = STM32_x`.
  - CAN-Frame-Forward: RasPi schickt DBC-definierte Nachrichten an STM, dieses sendet sie auf den Bus; Empfangene CAN-Frames werden dekodiert und als Parameter aktualisiert.
- `hw_can_interface` (STM) interpretiert `dbc_map.toml` (konvertiert auf dem RasPi nach kompaktem Binärformat) und sorgt fuer zyklisches Senden/Empfangen laut Signaldefinition; Parameter-Werte fließen in Logging/PC via Registry.
### Anforderungen an das PC-Tool
- DBC-Import: Parsen von `.dbc`, Auswahl einzelner Nachrichten/Signale, Mapping auf existierende Parameter oder Erzeugung neuer Parameter-IDs (`producer_source = CAN`).
- Deployment: Tool packt `dbc_map.toml` + optional generierten Binärblob, sendet an RasPi (`SET_DBC_MAP`), triggert `DBC_ACTIVATE`.
- Live-Editor: Anwender kann Parameterwerte im UI ändern; Tool erkennt, ob Parameter `producer_source = STM32/CAN` ist, und sendet Updates mit Ziel `STM32`.
- Logging-Auswahl: UI filtert Parameter nach Quelle (RasPi, STM32, CAN) und Loop; verhindert, dass Parameter schneller geloggt werden als ihre Producer-Rate laut Meta.

## Parameter- & Logging-Instrumentierung
- Ziel: User-Code im RT-Loop minimal belasten. Macros wie `PARAM_F32(name, default, loop_id, writable_flag, loggable_flag)` generieren:
  - Speicher fuer den Wert (statisch),
  - Eintrag in `g_params[]` mit Meta (`producer_loop`, `producer_source`, `max_log_rate_hz`, `unit`, `category`),
  - Optionalen Hook fuer Logging (Flag `LOGGABLE`), ohne dass der Entwickler eigene Register-Calls schreiben muss.
- Aenderungen der Parameter erfolgen ausschliesslich ueber `params_set_value` (Queue -> Loop), so dass User-Code nur mit Plain-Variablen arbeitet.
- Logging eines Signals im Loop: Entwickler ruft `LOG_SIGNAL(loop_id, param_id)` oder markiert im Macro `auto_log=true`. Makro expandiert zu einem Eintrag in der passenden Logliste zur Compile-Zeit.
- STM32-Parameter: Eigener TOML (`params_stm.toml`) beschreibt alle STM-spezifischen Werte. Während des Build-Prozesses werden beide Listen gemerged; ID-Kollisionen sind nicht erlaubt. `producer_source` kennzeichnet die Herkunft (`raspi`, `stm32_x`, `can`). Das SPI-Protokoll wird später um Status-/Fehlerframes erweitert, damit der Logger STM-Probleme erkennen und loggen kann.

## Namenskonventionen (angelehnt an Motionapplied)
- Parameter erhalten Typ-Prefixe: `b` (bool), `i/j/k` (Integer), `u` (Unsigned), `f` (float), `p` (Druck), `t` (Temperatur), `n` (Drehzahl), etc. Beispiel: `pOil`, `fLambda`, `bLogManual`.
- Aktive Flags oder Trigger stets bool (`b...`), Parameter fuer Loops `loop_*` verwenden Konsistenz `nLoopFastCounter`.
- TOML/DBC/PC-Tool spiegeln dieselben Namen, so dass Mapping eindeutig ist; `PARAM_*` Makros erzwingen die Prefixe (Compile-Check).
- `parameters.toml` enthaelt Felder `display_name` falls UI lesbare Namen benoetigt, waehrend interne IDs dem Schema folgen.
- Prefix-Referenz: Eine Datei `naming_prefixes.toml` dokumentiert alle Praefixe, z. B.:
  ```toml
  [prefix.t]
  description = "time"

  [prefix.l]
  description = "length"

  [prefix.p]
  description = "pressure"
  ```
- Auszug der Standardliste:
  - `t` Zeit, `l` Laenge, `h` Hoehe, `x/y/z` Koordinaten/Displacement, `s` Strecke, `r` Radius/Lambda/Anteil, `C` Umfang/Kapazitaet/Induktivitaet, `v` Geschwindigkeit, `g` Beschleunigung, `a` Winkel, `n` Drehzahl, `f` Frequenz, `dn` Winkelbeschleunigung, `c` Krummung/Waermekapazitaet, `A` Flaeche, `V` Volumen/Spannung, `m` Masse, `D` Dichte, `I` Traegheit/ Strom, `W` Gewicht, `F` Kraft, `p` Druck, `E` Energie, `M` Moment, `P` Leistung, `T` Temperatur, `L` Waermeleitfaehigkeit/Induktivitaet, `G` Leitwert, `R` Widerstand, `Q` Ladung, `K` Steifigkeit, `e` Wirkungsgrad, `ma` mechanische Uebersetzung, `q` Volumenstrom, `dm` Massenstrom, `mu` Reibkoeffizient, `B` Boolean (On/Off), `N` Einheitloser Integer (Gang, Schalterposition).

## Automatische Parameter-/Loglisten-Generierung
- Build-Schritt (`param_codegen`) laeuft ueber den gesamten Projektbaum (z. B. Python/Clang LibTooling) und sammelt alle `PARAM_*` Makros, extrahiert Felder (Name, Einheit, Datentyp, Loop, Minimal-/Maximalrate, Default-Wert).
- Ergebnisformat: konsistent TOML fuer alle Artefakte (Parameterliste, Logging-Layouts, Programmconfig). Beispiel `parameters.toml`:
  ```toml
  [[parameters]]
  id = 12
  name = "engine_speed"
  type = "f32"
  unit = "rpm"
  producer_loop = "rt_loop_1000"
  max_log_rate_hz = 500
  writable = true
  loggable = true
  # category optional, default optional
  ```
- `parameters.toml` dient als Single-Source-of-Truth: Firmware generiert daraus `g_params[]`, PC-Tool importiert sie fuer UI/Validierung, Tests nutzen sie für Plausibilitaet. **Alle** erweiterten Felder (`writable`, `loggable`, `max_log_rate_hz`, `default`, `category`, `producer_*`) leben ausschließlich hier; andere TOML-Dateien referenzieren nur IDs/Listen. Felder:
  - `writable`: bestimmt, ob Parameter ins Config-Set aufgenommen wird.
  - `loggable`: bestimmt, ob Parameter in Loglisten erscheinen kann.
  - `default` optional (nur fuer writable) -> initialer Wert fuer generierte `config.toml`.
  - `category` optional (UI-Gruppierung).
- Logging-Listen (`log_layout_default.toml`) definieren fuer jede Rate welche Param-IDs initial aktiv sind; PC-Tool validiert via Meta, dass keine Rate die Producer-Loop-Frequenz ueberschreitet (Metadaten `producer_loop` / `max_log_rate_hz`).
- Programmkonfiguration (Default-Werte, Pfade, SPI-Bridges) ebenso als TOML (`config.toml`), um Parser zu vereinheitlichen.
- Datenfluss:
  1. `parameters.toml` (Macro-Resultat, alle Parameter).
  2. `config.toml` = Subset aller `writable` Parameter mit konkreten Default-Werten (entweder aus `default` oder manuell gepflegt). Beim Boot liest Firmware `config.toml` und setzt u. a. STM32-Defaults; Hardcoded Defaults dienen nur als Fallback fuer initiale Generierung, nicht fuer Laufzeit.
  3. `log_layout_*.toml` = Subset aller `loggable` Parameter, unterteilt nach Raten (fast/medium/...).
- Damit existieren drei Sichten:
  - **Parameterliste** (`parameters.toml`): alle Parameter + Metadaten.
  - **Config-Set** (`config.toml`): nur beschreibbare Parameter mit Werten.
  - **Logg-Set** (`log_layout_*.toml`, `realtime_layout.toml`, `LIVE_LAYOUT`): nur loggbare Parameter mit Rate/Layout.

### TOML-Artefakte (Uebersicht)
- `log_layout_default.toml`
  ```toml
  [layout.fast]
  rate_hz = 1000
  params = [12, 15, 42]

  [layout.medium]
  rate_hz = 100
  params = [7, 9]
  ```
- `realtime_layout.toml`
  ```toml
  stream_id = "lte_primary"
  transport = "udp_multicast"
  rate_hz = 10
  multicast_addr = "239.10.0.1"
  multicast_port = 5555
  params = [12, 33, 44]
  format = "tlv"
  ```
- `session_meta.toml`
  ```toml
  driver = "Max Mustermann"
  vehicle = "Car_01"
  track = "Hockenheim"
  location = "DE"
  notes = "Shakedown"
  ```
- `hardconfig.toml`
  ```toml
  log_counter = 18446744073709551616
  session_keys = ["hexkey_slot0", "hexkey_slot1", "...", "hexkey_slot7"]
  auto_start_on_power = false
  ```
- `naming_prefixes.toml` siehe Abschnitt Namenskonventionen.

## Config-Sync & Defaults
- Zwei Wahrheiten: PC-Tool haelt eine lokale Arbeitskopie (`config.toml`, `parameters.toml`), RasPi speichert den zuletzt aktivierten Stand im Flash (`/etc/datalogger/config.toml`). Beim Boot laedt das System ausschliesslich die lokale Kopie vom RasPi und initialisiert alle User-Tasks damit (Default-Bedatung).
- Handshake: Beim Verbindungsaufbau übermittelt der Logger Hash/Version seiner `parameters.toml`. SysAdmin vergleicht diesen Wert mit seiner lokalen Kopie; bei Abweichung warnt das Tool und verweigert optional Layout-Uploads, bis beide Versionen übereinstimmen (erneutes Param-Update erforderlich).
- Live-Paramupdates via PC wirken sofort im RasPi-RAM, aendern aber nicht automatisch die PC-Kopie. Das Tool bietet zwei Buttons: **Pull** (liest aktuellen RasPi-Stand, aktualisiert lokale Dateien) und **Push** (ueberschreibt RasPi-Stand mit PC-Version).
- Transaktionen: Fuer grosse Konfigurationsschreibvorgaenge nutzt die Firmware ein Double-Buffering:
  1. `SET_CONFIG_BEGIN` -> RasPi legt neuen Arbeitsbereich an, User-Code laeuft weiterhin mit altem Stand.
  2. PC sendet Chunks (`SET_CONFIG_DATA`), jede Nachricht CRC-geprueft.
  3. `SET_CONFIG_COMMIT` -> Firmware validiert Vollstaendigkeit, schreibt TOML auf Flash, swapped Pointer atomar; User-Code bekommt Change-Event und uebernimmt neue Defaults zur naechsten Loop-Init.
  4. Im Fehlerfall `SET_CONFIG_ABORT`, alter Stand bleibt aktiv.
- PC-Tool zeigt Sync-Status (gruen = identisch, gelb = Divergenz). User muss bewusst entscheiden, ob er Live-Changes in die PC-Dateien uebernehmen will, bevor spaeter neue Defaults generiert werden.
- STM32/CAN erhalten ihre Defaults analog: RasPi pusht nach Boot die relevanten Parameter (aus `config.toml`) ueber SPI/CAN, nachdem seine eigene Registry initialisiert ist.

## Teststrategie
- Unit-Tests (Host, kein HiL noetig): `params_get/set`, Parser fuer TOML/XML/DBC, Ringbuffer (inkl. Overflow), CRC/Kommunikationsparser, Logging-Encoder/Decoder, STM-SPI Mock (Loopback). Werden via CTest/Pytest auf Entwicklungsrechner ausgefuehrt.
- Integrationstests (Sim-Modus): RasPi-Software laeuft auf Linux-Host, PC-Tool verbindet sich lokal (Loopback TCP). Simulation injiziert Sensorwerte, prueft Logdaten und Parameter-Handshake.
- Optionaler HiL: spaeterer Schritt; Interfaces werden so abstrahiert, dass Tests zunaechst ohne reale Hardware moeglich sind (Mock `hw_*`, Fake SPI Kanäle). Ziel: schneller Feedback-Zyklus bevor Hardwareschleifen kommen.
- PC-Tool Tests: UI-loser Modus des Wizards/Live-View, Snapshot-Tests der XML/Wizard-Outputs, Parser-Regressionen fuer `.dlg`<->JSON.

## Qualitaets- und Echtzeitaspekte
- Keine dynamischen Allokationen im RT-Loop: kein `malloc`, `free`, `new`, `delete` oder Heap-basierte Container in `loop_*`. Alle Buffer/Liste/Queues werden zur Startup-Zeit statisch oder in Non-RT-Threads alloziert und nur noch per Index/Pointer benutzt.
- Echtzeit-Abschnitte (loop_main, log_collect, apply_param_updates) laufen ohne Locks; Ringbuffer per lock-free Mechanismus oder Interrupt-sicherem Schreib/Lesezeiger.
- SPI/CAN-Interrupts schreiben nur in vorinitialisierte Buffers, RT-Loop entkoppelt per Kopie.
- Fehlerpfade: Queue voll -> Drop + Counter; Parameter-ID ungueltig -> Counter + optionaler Event an PC.

## Erweiterbarkeit
- Neue Parameter: `g_params[]` ergaenzen, Adresse/Typ setzen; PC-Tool erhaelt sie automatisch ueber `PARAM_LIST`.
- Neue Lograte: `LogRate` erweitern, feste Frequenz definieren, neue Liste + Divider. PC-Tool aktualisiert Rate-Auswahl.
- Neue Kommandos: Parser in `comm.c` ergaenzen, PC-Tool UI anpassen.
- Weitere Sensoren/Aktoren: `hw.c` ergaenzen; SPI/STM32-Schema erweitern.

## Offene Punkte
- Session-Key-Provisionierung (Pairing-Flow, Backup/Reset) und detaillierte Mehrfach-Client-Policy.
- Feintuning Ringbuffer/MPMC-Größen, Burst-Handling und Drop-Counter-Spec.
- Genauigkeit Zeitbasis: Quelle fuer `hw_get_timestamp_us()` (CLOCK_MONOTONIC_RAW, PTP?).
- TOML-Parserauswahl (z. B. toml++/cpptoml) und Validierungsstrategie fuer `config.toml`/`parameters.toml`.
- PC-Tool Tech-Stack (z. B. Qt/PySide/Electron) und automatisierte Tests.
- Unit-/Integrationstests: `params_get/set`, Parser, Ringbuffer, Logging-Overflow, SPI-Mocking.
