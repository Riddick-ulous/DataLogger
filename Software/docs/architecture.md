# Architektur- und Workflow-Übersicht

## Gesamtarchitektur

```mermaid
graph TD
    subgraph Host-PC
        SC[System Commander GUI]
        CLI[CLI Tools]
        Merge[metadata_merge]
        Listener[device_listener]
    end

    subgraph Raspberry Pi
        Session[LoggingSession]
        Runtime["RuntimeRegistry & LoggingRuntime"]
        Exporter[pi_metadata_export]
        DiscoveryPi[Discovery Broadcast]
    end

    subgraph STM32
        Firmware[Datalogger Firmware]
        MetadataSTM["STM Metadata Export (TODO)"]
    end

    SC -->|Start/Stop, Logconfig Upload, Realtime Commands| Session
    CLI -->|python -m datalogger ...| Session
    Exporter -.->|pi_metadata.json / logconfig.csv| CLI
    Exporter -->|pi_metadata.json| Merge
    MetadataSTM -.->|stm_metadata.json| Merge
    Merge -->|merged.json + logconfig.csv| SC
    Listener -->|Discovery Packets| DiscoveryPi
    Session -->|requires| Runtime
    Runtime -->|exports| Exporter
    Session -->|BinaryLogWriter| Logfile[(.dlg Files)]
    Firmware -->|Streams frames| Session
```

## Metadaten-Pipeline

```mermaid
flowchart LR
    PiRegistry[Pi Runtime Registry] --> PiExport["pi_metadata_export CLI"]
    PiExport --> PiJSON["pi_metadata.json"]
    STMExport["STM Metadata Export"] --> STMJSON["stm_metadata.json"]
    PiJSON --> Merge["metadata_merge CLI"]
    STMJSON --> Merge
    Merge --> MergedJSON["merged.json"]
    Merge --> MergedCSV["merged_logconfig.csv"]
    MergedJSON --> GUI["System Commander GUI"]
    MergedCSV --> GUI
```

## Logging-Laufzeit (Sequenz)

```mermaid
sequenceDiagram
    participant Host
    participant PiSession as LoggingSession
    participant Runtime as LoggingRuntime
    participant Registry as RuntimeRegistry
    participant Writer as BinaryLogWriter

    Host->>PiSession: Upload logconfig.csv
    PiSession->>Runtime: build(config)
    Runtime->>Registry: resolve(channel)
    Registry-->>Runtime: RuntimeVariable
    loop scheduler tick
        PiSession->>Runtime: tick(delta ms)
        Runtime->>Runtime: sample group values
        Runtime-->>PiSession: Frames
        PiSession->>Writer: write_frame
    end
    PiSession->>Writer: close()
```

## Realtime-Workflow

```mermaid
sequenceDiagram
    participant Host
    participant PiSession as LoggingSession
    participant RT as RealtimeRuntime
    participant Registry as RuntimeRegistry

    Host->>PiSession: Realtime-Request (TCP)
    PiSession->>RT: snapshot()
    RT->>Registry: resolve(variable)
    Registry-->>RT: RuntimeVariable (read)
    RT-->>PiSession: {identifier: value, ...}
    PiSession-->>Host: JSON/Packet mit Live-Werten
    Host->>PiSession: optional set-variable
    PiSession->>Registry: resolve(identifier)
    Registry->>RuntimeVariable: write(new_value)
```

## CLI-Landschaft

```mermaid
flowchart TB
    dataloggerCLI["python -m datalogger (start/status/stop)"]
    metadataExport["python -m datalogger.tools.pi_metadata_export"]
    metadataMerge["python -m datalogger.tools.metadata_merge"]
    deviceListener["python -m datalogger.tools.device_listener"]
    piRuntime["Pi Runtime (registry/runtime)"]
    stmFirmware["STM Firmware (app_* Module)"]

    dataloggerCLI -->|nutzt| piRuntime
    metadataExport -->|liest| piRuntime
    metadataMerge -->|input: pi/stm JSON| dataloggerCLI
    deviceListener -->|Discovery| dataloggerCLI
    stmFirmware -->|liefert Frames| dataloggerCLI
```

## STM ↔ Pi SPI-Protokoll (Entwurf)

| Command                  | ID    | Payload                              | Wirkung |
|--------------------------|-------|--------------------------------------|---------|
| `HELLO`                  | 0x01  | optional FW-Version (UTF-8)          | Setzt Verbindung in den Zustand *Connected*, Heartbeat wird zurückgesetzt. |
| `UPLOAD_CONFIG`          | 0x10  | CRC32 (4 B) + Kanalanzahl (2 B) [+ Revision (2 B)] | Hinterlegt die konfigurierte Log-Tabelle auf dem STM und markiert sie als *pending*. |
| `START_STREAM`           | 0x02  | –                                    | Wechselt in Zustand *Streaming*, quittiert aktuelle Log-Tabelle. |
| `STOP_STREAM`            | 0x03  | –                                    | Stoppt Datenstrom, Zustand zurück zu *Connected*. |
| `HEARTBEAT`              | 0x7E  | optional Feature-Bitmap (4 B)        | Aktualisiert letzte Aktivität; ausbleibende Heartbeats führen zu Timeout (*Error*). |
| *unbekannt*              | sonst | –                                    | Führt zu Zustand *Error* mit Fehlercode `APP_TRANSPORT_ERROR_UNSUPPORTED`. |

Der STM führt intern Status- und Konfigurations-CRC (`AppTransport_GetStatus`, `AppTransport_GetLogConfig`). Heartbeat-Timeout beträgt 1.5 s; bleibt er aus, schaltet der Transport automatisch in den Error-Zustand (`APP_TRANSPORT_ERROR_TIMEOUT`).

## Tooling & Befehle

### Raspberry-Pi Runtime / Python
- CLI-Start: `python -m datalogger start --config <logconfig.csv> --output logs --duration 5 --mock-spi`
- Logs stoppen: `python -m datalogger stop`
- Status prüfen: `python -m datalogger status`
- Binary-Log nach CSV: `python -m datalogger.tools.dlg_to_csv logs/<file>.dlg --include-header-info`
- Registry/Metadata-Export (Pi): `python -m datalogger.tools.pi_metadata_export --output pi_metadata.json`
- Tests (Python, virtuelles Env): `python -m pytest raspi/tests`

### Firmware (Host-Build)
- Tests konfigurieren: `cmake -S firmware/tests -B firmware/build-tests -G <Generator>`
- Tests bauen: `cmake --build firmware/build-tests`
- Tests ausführen: `ctest --test-dir firmware/build-tests`
- Metadata-Exporter bauen: `cmake -S firmware/tools -B firmware/build-tools -G <Generator>`
- Exporter kompilieren: `cmake --build firmware/build-tools`
- Metadaten erzeugen: `./firmware/build-tools/stm_metadata_export [output.json]`

> Hinweis: Für die Firmware-Builds ist ein C-Compiler (MSVC, clang oder GCC) inkl. passendem CMake-Generator erforderlich. Unter Windows empfiehlt sich die *Visual Studio Build Tools* + `-G "Ninja"` bzw. `-G "NMake Makefiles"` (nach Aktivierung der entsprechenden Developer-Konsole).

### Allgemeine Hilfen
- Virtuelles Python-Env erzeugen: `py -3.12 -m venv .venv && .\.venv\Scripts\activate`
- Abhängigkeiten installieren: `pip install -e raspi[dev]`
- Firmware-Artefakte bereinigen: `cmake --build <dir> --target clean` oder Build-Ordner löschen.
