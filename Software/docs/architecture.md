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



