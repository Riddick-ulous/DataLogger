<a id="source-page-01"></a>

<!-- MASTER IMPLEMENTATION PLAN  /  01 -->

# Master Implementation Plan

VCLP-MIP-001 · Rev. 1.1 · 06.12.2026 · Planungsbaseline

Geltung: ARCH-001 Rev. 1.6, ICD-001 Rev. 0.5, IRR-001 Rev. 1.1. 63 WPs, 18 PoCs, acht Milestones; AR49–56 und REG-01–24 ergänzt (S. 36–39). Alle WPs planned, keine Implementierung oder Nachweise. Keine neuen Performancegarantien.

### Entwicklungsgrundsätze

Greenfield, modulares Monorepo, gemeinsame Contracts und statische SDK-Referenzpfade; Hardware-PoCs parallel zu Core/SIL/Engineering. MDF4 nativ, alle CAL01–27, keine Legacy-Kompatibilität. CANView separat. Multi-ECU erst nach erfolgreichen Single-ECU-Tests (M07). Sicherheitsprovider NONE nur isoliert; optionaler Security-Layer später.

### Workstreams

| WS | Pakete | Verantwortung |
| --- | --- | --- |
| WS01 | 14 | Platform Core |
| WS02 | 15 | Hardware & BSP |
| WS03 | 13 | Data & Standards |
| WS04 | 10 | Engineering Toolchain |
| WS05 | 11 | Verification & Integration |

### Planungskonvention

M = Integrationsziel, G = technische Abnahme. Abhängigkeiten bezeichnen vollständige Integrationsvoraussetzungen; Foundation-/PoC-Teile dürfen mit frühen Teil-Contracts beginnen. Jede Teilfreigabe dokumentiert verbleibende Blocker. Aufwand und Termine erst nach PoCs/Detailzerlegung; keine Personal- oder Kalenderannahme.

MASTER IMPLEMENTATION PLAN

# Milestones und parallele Pfade

| Milestone | Exit Criterion |
| --- | --- |
| M00 · Development Foundation | Reproduzierbarer Host-Build, Catalog-/ABI-/Wire-Entwurf, Test Runner, Inventory. |
| M01 · Virtual Compute Platform | Drei virtuelle MPUs, vier logische User-Kerne, Scheduler/CAN/IPC, Referenzvektoren. |
| M02 · Virtual Engineering Platform | Virtuelles Deployment (früher Backend-Teil WP3.12), Measurement/Calibration/MDF4, zwei Engineers, SysInspect/Relay, Referenzfahrzeug. |
| M03 · Single RK3506 Runtime | Drei reale A7-Runtimes pro Modul, zwei User-Kerne, CAN/MAC/Shared Memory und statische Apps; Rust parallel. |
| M04 · Triple-MPU Integration | Zwei RK3506 + RK3576, vier User-Kerne, direkte RT-Verbindung, Bulk-Netz, Zeitbasis, Storage-Smoke-Test. |
| M05 · Full P1 Feature Integration | Alle initialen Single-ECU-Features inkl. ladbarer Apps, CAL01–27, Multimedia, Hybrid und Recovery integriert. |
| M06 · Performance & Fault Validation | G2–G8 für zugelassene Lastprofile und definierte Fehlerfälle; keine offenen kritischen Performanceannahmen. |
| M07 · P2 Vehicle Prototype | G9, P2-Carrier/Mainboard, Versorgung und dokumentierte Single-ECU-Fahrzeugabnahme. Multi-ECU erst danach. |

### Abhängigkeiten

M00 → M01 → M02 (Software); M00 → M03 (Hardware) parallel. M04 benötigt M01/M03 und relevante Linux-/IPC-/Zeit-Contracts; M05 integriert auch M02. M06 → M07. M02 nutzt virtuellen Deployment-Teil von WP3.12; reale Loader-/Update-Nachweise später. WP3.05 startet als synthetischer Hybrid-PoC vor vollständiger Capture-/Trigger-Integration.

MASTER IMPLEMENTATION PLAN

# Technische Freeze-Gates und Evidence

| Gate | Nachweis |
| --- | --- |
| G0 | Foundation, reproduzierbarer Build, Catalog/Schema/ABI/Golden Vectors, BoM, Lizenzinventar. |
| G1 | 3 A7-Runtimes je RK3506, exklusive User-Kerne, Pinmux/MAC, Cache/IRQ, statische/ladbare Apps und Rust. |
| G2 | 4 native CAN FD 1/4 Mbit/s, DLC8 100 %, 0 Drops, max. 500 µs lokal/remote; DLC-Mix und optional 8M separat. |
| G3 | Wire-Budgets, PTP/PPS/RTC, Holdover, Masterwechsel/Rejoin; keine rückwärts laufenden Zeiten. |
| G4 | User-Core-WCET/Jitter/DDR-Interferenz, Admission, bounded queues, Overrides und Fehlerbehandlung. |
| G5 | Logging-Grenzprofile + Systemreserve, Raw, 60 s Pre/Post, MDF4-Interop, paralleler Download. |
| G6 | CAL01–27, XCP/A2L/CDF, parallele Edits, Transaktionen, History, Replay und SIL. |
| G7 | Dual Video/Audio, Vision/Funk/Sensorfusion bei Logging, thermische Dauerlast. |
| G8 | 60 s Power-Off plus Flush, Reset/Partition, SSD full/cut, Rollback, Rejoin. |
| G9 | P2 elektrische/mechanische Freigabe, EMV/Thermik/Vibration, kontrollierte Fahrzeugtests. |

Gates entsprechen ARCH/ICD. P2-Hardware-Freeze erfordert G1–G4 plus Pinmux-/Rail-/SI-Review; G9 ist die spätere Fahrzeugabnahme. Ein Host-Pass ersetzt keinen Target-Pass.

MASTER IMPLEMENTATION PLAN

# WS01 · Platform Core

Work Package Register · 1–5 von 14

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP1.01 / Unified Data Model / M00 · G0 | UUID, Typen, Einheiten, Ownership, Timing, Schema / Pfad: contracts/catalog/ / Refs: AR05,24,28,48;ICD-01 | Deps: WP5.01 / Rename/Rebind behält UUID; doppelte ID/Writer, ungültige Typen und Einheiten werden abgelehnt |
| WP1.02 / Channel Catalog / M00 · G0 | Catalog laden, kanonisieren, validieren und hashen / Pfad: core/catalog/ / Refs: AR24,48;ICD-01 | Deps: WP1.01 / 65.536 Slots eindeutig; Index 65535 gültig; 65.537. Slot abgelehnt; reproduzierbarer Hash |
| WP1.03 / Configuration Compiler / M01 · G0, G4 | Generierte Handles, Bindings, Ownership, Routing und Manifest / Pfad: core/config_compiler/ / Refs: AR07,24,28;ICD-01,02,14 | Deps: WP1.02, WP1.05, WP1.10 / Gleicher Input erzeugt identische Artefakte; unbekannte Abhängigkeiten abgelehnt |
| WP1.04 / Signal Store / M01 · G1, G4 | Vorallokierte Hot Values, selektive Timing-/Override-/History-Regionen / Pfad: core/signal_store/ / Refs: AR05,39,48;IR01;ICD-01,03 | Deps: WP1.01, WP1.02, WP1.05 / 65.536 Slots; Typ/Owner geprüft; konsistente Value/Timing; kein Heap oder blockierender RPC im Fast Path |
| WP1.05 / Application SDK / ABI / M00 · G0, G1 | C-Header, C++ Wrapper, Rust-Binding, App Descriptor und Host ABI / Pfad: sdk/, contracts/abi/ / Refs: AR21,22,25;IR06;ICD-02 | Deps: WP1.01 / Layout/Alignment/Version/Status Tests; Referenz-App; ARM-Layout später WP2.09/11 |

MASTER IMPLEMENTATION PLAN

# WS01 · Platform Core

Work Package Register · 6–10 von 14

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP1.06 / Application Lifecycle / M01 · G4 | Lifecycle, App-Zustand, Stop/Reset, Fehlerbehandlung / Pfad: core/lifecycle/ / Refs: AR21,29,35;ICD-02,09,11 | Deps: WP1.05, WP1.07 / Illegal transition abgelehnt; kein Unload laufender Task; Fehler nur betroffene App nach Policy |
| WP1.07 / Task Scheduler / M01 · G4 | Fixed priority, Phase, Event und bounded Queue; Host-Semantik / Pfad: core/scheduler/ / Refs: AR06,23;ICD-02,14 | Deps: WP1.05, WP1.04 / Reproduzierbare Release-Reihenfolge; Overrun und Queue-Full markiert; keine versteckte Migration |
| WP1.08 / Signal Stimulation / M02 · G4, G6 | Source Selection, TTL, Replay, Override und Originalwert / Pfad: core/stimulation/ / Refs: AR39;ICD-01,07 | Deps: WP1.04, WP1.07 / Priorität/Konflikt/TTL/Reset getestet; Dataset unverändert; Historie vollständig |
| WP1.09 / Application State / M05 · G8 | State-Regionen, Checkpoint, Migration, async Persistenz / Pfad: core/app_state/ / Refs: AR41;ICD-02,11 | Deps: WP1.06, WP3.12 / Previous-good nach unterbrochenem Commit; incompatible schema coldstart/migrate; kein RT-Storage-Wait |
| WP1.10 / Resource Manager / M01 · G4 | CPU/Memory/Link/CAN/Logging Modell; explizite Profilgrenzen / Pfad: core/admission/ / Refs: AR07,38,48;IR01–05;ICD-14 | Deps: WP1.02, WP3.01 / Unschedulable Task/überlasteter Link abgelehnt; Pflichtsatz zusätzlich; keine unbelegten WCET als Release-Pass |

MASTER IMPLEMENTATION PLAN

# WS01 · Platform Core

Work Package Register · 11–14 von 14

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP1.11 / CAN Communication Engine / M01 · G2, G4 | DBC Codec, RX/TX-Scheduler, Counter/CRC, Gateway und Restbus; externe CAN-I/O-Geräteprofile, Capabilities, Timeout und Units; UDS/XCP-Client optional, nicht P1-Blocker / Pfad: core/can/ / Refs: AR03,40;ICD-05 | Deps: WP1.04, WP1.07, WP1.02 / DBC Golden Vectors inkl. Motorola/mux; bounded TX, Deadline-Miss, Loop-Check und Raw API |
| WP1.12 / Function Library / M05 · G4 | Optionale Math/Filter/Control/Fusion-Hilfen / Pfad: sdk/functions/ / Refs: AR25;ICD-02 | Deps: WP1.05 / Numerische Referenzvektoren, Grenzfälle und dokumentierte Laufzeit; kein Frameworkzwang |
| WP1.13 / Diagnostics / M02 · G4, G5 | Health, Pflichtkanäle, bounded Profiling/Trace / Pfad: core/diagnostics/ / Refs: AR35,45;ICD-11 | Deps: WP1.04, WP1.07 / Pflichtsatz auch bei leerer User-Tabelle; Overrun/Drops sichtbar; Profiling-Overhead ausgewiesen |
| WP1.14 / System State Machine / M04 · G8 | Lokale Zustände, orthogonale Status, Recovery-Policy / Pfad: core/system_state/ / Refs: AR35;ICD-11 | Deps: WP1.06, WP1.13 / Linux/GNSS/Peer-Ausfall simuliert; gesunde RT weiter; stale/invalid nach Manifest |

MASTER IMPLEMENTATION PLAN

# WS02 · Hardware & BSP

Work Package Register · 1–5 von 15

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP2.01 / P1 Hardware Inventory / M00 · G0 | Exakte Board-SKU, Schaltplan, Pinout, SDK, BoM, Beschaffungsstatus / Pfad: hardware/p1/ / Refs: AR01,18,19,36;IR10;ICD-13 | Deps: WP5.01 / Quellen/Revisionsstand je Board; Dual-MAC/CAN/Timer-Pins als Hypothese oder bestätigt markiert |
| WP2.02 / RK3506 Bring-up / M03 · G1 | Flash, Boot, UART/JTAG, reproducible BSP build / Pfad: platform/rk3506/bringup/ / Refs: AR06,15;ICD-13 | Deps: WP2.01 / Clean build, Flash/Recovery, Bootlog und Debugzugriff am echten Board |
| WP2.03 / AMP Boot / M03 · G1 | Drei A7-Runtimes, Boot-/Memory-/IRQ-Partitionierung / Pfad: firmware/amp/ / Refs: AR06;IR10;ICD-02,03 | Deps: WP2.02 / Drei unabhängige Heartbeats; zwei User-Kerne exklusiv; Resetgranularität nachweisen oder offen markieren |
| WP2.04 / Peripheral Matrix / M03 · G1 | Pinmux/Clock/IRQ/DMA-Konflikte und gleichzeitiger Betrieb / Pfad: hardware/p1/pinmux/ / Refs: AR02,03,18,36;IR10;ICD-13 | Deps: WP2.01, WP2.02 / 2 native CAN + 2 MAC je RK3506 gleichzeitig am realen Board; PPS/Timer/Debug prüfen |
| WP2.05 / Shared Memory / M03 · G1 | SPSC, Barrieren, Cache/DMA, Reset-Handshake / Pfad: firmware/ipc/ / Refs: AR06,26;IR01;ICD-03 | Deps: WP2.03, WP1.04 / Wrap/full, beidseitiger Reset, Stress mit CRC; keine stillen Korruptionen |

MASTER IMPLEMENTATION PLAN

# WS02 · Hardware & BSP

Work Package Register · 6–10 von 15

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP2.06 / Native CAN FD HAL / M03 · G2 | FIFO drain, BRS, Timestamp, IRQ, bounded TX / Pfad: firmware/hal/can/ / Refs: AR03,40;IR04;ICD-05 | Deps: WP2.03, WP2.04, WP2.05 / Zwei CAN je Modul 1/4 Mbit/s; vollständiger vier-Bus-Nachweis in WP5.07; 8M/SPI getrennt |
| WP2.07 / Ethernet HAL / M04 · G3 | Beide MACs, Priorität, DMA, Batching und Wire-Messung / Pfad: firmware/hal/ethernet/ / Refs: AR02,26;IR02,03;ICD-04 | Deps: WP2.03, WP2.04, WP2.05, WP3.01 / Direkter RT-Link und Bulk gleichzeitig; 35/70 % reguläre Budgets; Latenz unter Mischlast |
| WP2.08 / Timer / PPS / PTP / M04 · G3 | Counter/PHC/PPS-Korrelation und Hardware-Timestamps / Pfad: firmware/hal/time/ / Refs: AR04;ICD-06 | Deps: WP2.04, WP2.07 / Monotonie, PPS Capture und Offset/Unsicherheit messen; 10 µs relatives Ziel prüfen |
| WP2.09 / Static Application Runtime / M03 · G1, G4 | Statisch gelinkte C/C++-Apps auf beiden User-Kernen / Pfad: firmware/runtime/ / Refs: AR21,22,23;IR06;ICD-02 | Deps: WP2.03, WP2.05, WP1.05, WP1.07 / Host/ARM gleiche Referenzvektoren; Task-Jitter, Stack und FPU-Kontext |
| WP2.10 / Dynamic ELF Loader / M05 · G1, G4, G8 | ELF/PIC, Allowlist, Relocation, Lifecycle, Unload / Pfad: firmware/loader/ / Refs: AR21,29;IR06;ICD-02,09 | Deps: WP2.09, WP1.06 / Inkompatibles ELF abgelehnt; Laden/Start/Stop/Unload ohne dangling callbacks; Fault-Recovery |

MASTER IMPLEMENTATION PLAN

# WS02 · Hardware & BSP

Work Package Register · 11–15 von 15

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP2.11 / Rust Target Integration / M03 · G1 | no_std, Target/ABI, FPU, Panic und Allocator-Contract / Pfad: sdk/rust/, platform/rk3506/ / Refs: AR22;IR06;ICD-02 | Deps: WP2.03, WP1.05 / Rust/C Referenzwerte identisch; ABI-Größen/Offsets auf ARM; kein Warten auf ELF-Loader |
| WP2.12 / RK3576 Linux Platform / M04 · G7, G8 | Gepinntes Debian/BSP, Service-Lifecycle, Ethernet/NVMe; Linux Service-Backends für WLAN, LTE, 868 MHz sowie optionaler Security-Provider NONE; offenes Schreibinterface nur isoliert / Pfad: platform/rk3576/ / Refs: AR10,15;ICD-09,10 | Deps: WP2.01, WP5.01 / Reproduzierbares Image; Dienstneustart; parallele Netz-/Storage-Nutzung |
| WP2.13 / Multimedia Hardware / M05 · G7 | Dual Kamera/Audio, Vision, GNSS/IMU, HW-Pfade; Funk-/Linkstatus und Ground-Speed-/Vision-Referenz, keine zwingende Nutzeralgorithmik / Pfad: services/media/ / Refs: AR11,12,13;ICD-10 | Deps: WP2.12, WP3.13 / 2×1080p60 plus Audio und Vision bei Logging; Drops, Sync, thermische Dauerlast messen |
| WP2.14 / Power / Watchdog / Recovery / M06 · G8 | Backup, RTC-AON, Watchdogs, Fehlerdomänen / Pfad: hardware/power/ / Refs: AR16,17,35;ICD-11,13 | Deps: WP2.03, WP2.12, WP1.14, WP3.05 / 60 s Betrieb plus Flush/Shutdown bei nachgewiesener Last; RTC, Brownout, Reset und Rejoin |
| WP2.15 / P2 Carrier / Mainboard / M07 · G9 | Zwei identische RT-Carrier, Linux-Carrier, Mainboard / Pfad: hardware/p2/ / Refs: AR18,19,36;IR10;ICD-13 | Deps: WP2.04, WP2.06, WP2.07, WP2.08, WP2.14, WP5.08, WP5.09 / G1–G4/Pinmux vor Freeze; Schaltplan/SI/Power/Thermik/EMV Review, Bench- und Fahrzeugfreigabe getrennt |

MASTER IMPLEMENTATION PLAN

# WS03 · Data & Standards

Work Package Register · 1–5 von 13

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP3.01 / Binary Wire Protocol / M00 · G0, G3 | Versionierte Header, Records, Golden Vectors und Parser / Pfad: contracts/wire/, core/wire/ / Refs: AR26;IR02,03;ICD-04 | Deps: WP1.01 / CRC32C, MTU, invalid length/version, index 65535, epoch/sequence, TIMED-Entwurf; Fuzz ohne Crash |
| WP3.02 / Capture Engine / M01 · G5 | Periodic/change/delta/event/conditional/burst/raw / Pfad: services/capture/ / Refs: AR08,26;ICD-04,08 | Deps: WP1.04, WP1.07, WP3.01 / Ereignisse/Raten korrekt; dedupe nur identische Semantik; Quality/Age erhalten |
| WP3.03 / Loggingtable / Trigger Engine / M02 · G5 | Versionierte Tabellen, Pflichtsatz, Trigger und Loggerstate / Pfad: services/logging/ / Refs: AR08,45,48;ICD-08,11 | Deps: WP3.02, WP1.13, WP1.10 / Leere User-Tabelle enthält Pflichtsatz; getrennte Rates; alle Triggerquellen und Re-Trigger |
| WP3.04 / MDF4 Writer / Reader / M02 · G5 | Library-PoC, Writer-Schnittstelle, unabhängige Readerprüfung / Pfad: services/mdf/ / Refs: AR30;IR08;ICD-08 | Deps: WP5.01 / 32.768×1Hz, 1.024×2kHz, Mixed/Raw/Events; gültige Dateien, CPU/RAM/Disk und Round-trip |
| WP3.05 / Hybrid Storage / M05 · G5, G8 | RAM short buffer, SSD-Segmente, Pinning, Recovery / Pfad: services/storage/ / Refs: AR09;IR05;ICD-08 | Deps: WP3.04, WP3.03 / 60s Pre/Post im zugelassenen Profil; Storage-full/slow/powercut; kein stilles Kürzen |

MASTER IMPLEMENTATION PLAN

# WS03 · Data & Standards

Work Package Register · 6–10 von 13

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP3.06 / Dataset Management / M02 · G6 | Immutable Content-ID, Compare/Merge, Branch, Freeze, Migration / Pfad: core/datasets/ / Refs: AR14,27,28;ICD-07 | Deps: WP1.02, WP3.08 / Three-way Konflikt, schema/unit mismatch, CDF Roundtrip, Historie |
| WP3.07 / Calibration Transactions / M02 · G6 | Prepare/commit, Revisionen, Leases, Snapshots, Journal; CAL01–27 einschließlich Scheduled Apply, Overlay, History, Bookmarks, Migration und XCP-konformer Fehlersemantik / Pfad: services/calibration/ / Refs: AR14,27,42;IR07;ICD-07 | Deps: WP3.06, WP1.07, WP3.13 / Disjunkte Writes parallel, gleiche/abhängige Konflikte; lokale atomare Aktivierung; Partition/Reconcile |
| WP3.08 / XCP / A2L / CDF / M02 · G6 | XCPlite/A2L/CDF-PoC und Mapping-Adapter / Pfad: services/standards/ / Refs: AR14,27;ICD-07 | Deps: WP5.01, WP1.01 / Referenzclient DAQ, scalar/curve/map, Page-Switch, CDF Roundtrip; Lizenz und ACK-Semantik belegt oder Blocker |
| WP3.09 / Session Management / M02 · G5, G6 | Manifeste, Checkpoints, Media-Verweise, portable Bundles / Pfad: services/session/ / Refs: AR30,44;ICD-08 | Deps: WP3.04, WP3.06, WP3.03 / Historischer Dataset-Stand zu Zeitpunkten rekonstruierbar, unabhängiger Reader; Hashes und Lücken |
| WP3.10 / Telemetry Engine / M02 · G5 | Ein Fahrzeugstream pro aktivem Profil, Rate/Quality/Lease / Pfad: services/telemetry/ / Refs: AR13,42;ICD-10 | Deps: WP3.02, WP3.01, WP1.10 / 2. Stream unbeabsichtigt verhindert; Relay-Ausfall ändert Storage nicht |

MASTER IMPLEMENTATION PLAN

# WS03 · Data & Standards

Work Package Register · 11–13 von 13

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP3.11 / Measurement / Client Sessions / M02 · G4, G6 | Individuelle Control-Sessions, Layout-Abos, optionale Downlink-Gruppen / Pfad: services/measurement/ / Refs: AR42;ICD-07,12 | Deps: WP3.02, WP3.07, WP1.10 / 16 Clients im zugelassenen Profil; disjunkt/überlappt; Reject/Offer; Logging-/Telemetryhash unverändert |
| WP3.12 / Deployment Service / M05 · G8 | Stage/validate/activate/verify/rollback, Hash/ABI / Pfad: services/deployment/ / Refs: AR15,29,37;ICD-09 | Deps: WP1.06, WP1.03 / Unterbrochener Transfer, incompatible bundle, partielle Aktivierung, Previous-good |
| WP3.13 / Time Coordination / M01 · G3 | Virtuelle und reale Mapping-API, Master/Epoch/Holdover / Pfad: core/time/ / Refs: AR04;ICD-06 | Deps: WP3.01, WP1.05 / GNSS-Ausfall, Master-Crash, Partition/Rejoin und Monotonie im Host; physischer Nachweis WP2.08/5.08 |

MASTER IMPLEMENTATION PLAN

# WS04 · Engineering Toolchain

Work Package Register · 1–5 von 10

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP4.01 / Common Engineering Library / M02 · G0, G6 | In-process Connection, Subscription, Dataset, Session Clients / Pfad: engineering/common/ / Refs: AR33,42;ICD-12 | Deps: WP3.01, WP1.02 / Kein PC-Daemon; unabhängige Client-Sessions; Reconnect und Schemawechsel |
| WP4.02 / CLI und Python API / M02 · G0, G6 | Skriptbare Commands, JSON/Error/Exit Codes / Pfad: engineering/cli/ / Refs: AR33,47;ICD-12 | Deps: WP4.01 / Build/SIL/Cal/Record/Export Workflow ohne GUI; spätere Backends ergänzen |
| WP4.03 / FindSys / M02 · G0 | Discovery, Identität, Firmware/Capabilities; Geräteprofil für generische externe CAN-Geräte, keine Multi-ECU-Orchestrierung vor M07 / Pfad: engineering/findsys/ / Refs: AR33;ICD-12 | Deps: WP4.01 / Virtual ECU auffindbar; stale/duplicate/incompatible IDs korrekt; manuelle IP |
| WP4.04 / Common UI Framework / M02 · G0 | Docking, Workspaces, Multi-Monitor, Properties / Pfad: engineering/ui/ / Refs: AR43;ICD-12 | Deps: WP4.01 / Layout speichern/laden, Display-Kontext, Drag/drop; kein globaler Dienst |
| WP4.05 / SysAdmin Measurement / M02 · G6 | Layoutabhängige Live Measurement mit Rate/Quality / Pfad: engineering/sysadmin/measurement/ / Refs: AR42,43;ICD-12 | Deps: WP4.04, WP3.11 / Layout öffnen/schließen unter Logging; Hash unverändert, Offer/Reject sichtbar |

MASTER IMPLEMENTATION PLAN

# WS04 · Engineering Toolchain

Work Package Register · 6–10 von 10

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP4.06 / SysAdmin Calibration / M02 · G6 | Alle CAL01–27 im Zusammenspiel mit Backend, Map/Curve/Active Cell / Pfad: engineering/sysadmin/calibration/ / Refs: AR14,42;ICD-07,12 | Deps: WP4.04, WP3.07, WP3.08 / Zwei Engineers disjunkt, Konflikt sichtbar; Compare/Merge/Commit/Rollback, Scripts und Replay |
| WP4.07 / SysAdmin Deployment / M05 · G8 | Software-/Config-/Dataset-Versionen und Codeload UI / Pfad: engineering/sysadmin/deployment/ / Refs: AR29,33;ICD-09,12 | Deps: WP4.04, WP3.12 / Stage/Verify/Rollback, Fortschritt, Fehler, Versions-/Ressourcencheck sichtbar |
| WP4.08 / SysInspect Acquisition / M02 · G5 | Ein Fahrzeugstream, LAN-Multicast im Toolprozess / Pfad: engineering/sysinspect/acquisition/ / Refs: AR31,42;ICD-10,12 | Deps: WP4.01, WP3.10 / 1/2/16 Empfänger ohne Fahrzeugstream-Zunahme; Relay-Rejoin, Seq-Lücken und Catalog-Wechsel |
| WP4.09 / SysInspect Data Engine / M02 · G5 | MDF4 Reader, Lazy Loading, Index/Cache, portable Library / Pfad: engineering/sysinspect/data/ / Refs: AR31,44;ICD-08,12 | Deps: WP3.09, WP4.01 / Mehrstündige Sessions ohne vollständiges Laden; numerisch korrekte Analyse ohne Display-Decimation |
| WP4.10 / SysInspect Analysis / M02 · G5, G6 | Graph/Multi-Y, scatter/hist/math, lap/distance, Video, Replay, T-Hotkey; Statistik, Reports, CSV/Python/MATLAB, Calibration-/Algorithm-Replay und Custom Displays / Pfad: engineering/sysinspect/analysis/ / Refs: AR31,43,44;ICD-12 | Deps: WP4.04, WP4.08, WP4.09 / Live/Local global und je Display, Drag/drop, Condition Lights, Compare/Export und Calibration Replay |

MASTER IMPLEMENTATION PLAN

# WS05 · Verification & Integration

Work Package Register · 1–5 von 11

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP5.01 / Development Infrastructure / M00 · G0 | Monorepo skeleton, pinned build, CI, Lizenzinventar; keine Abhängigkeit von CANView, keine Legacy-Migration / Pfad: architecture/, ci/, CMakePresets.json / Refs: AR37;IR11–13;ICD-09,14 | Deps: keine / Clean configure/build/test; maschinenlesbarer Report; keine Repo-Initialisierung durch dieses Dokument |
| WP5.02 / Common Test Runner / M00 · G0 | Manifest-basierter Host/SIL/HiL Runner, Seeds, Evidence / Pfad: tests/runner/ / Refs: AR47;IR13;ICD-14 | Deps: WP5.01 / Pass/fail/skip/block getrennt; Exit Code, Seed/Hash und Logs; fehlende Hardware nie Pass |
| WP5.03 / Virtual ECU / M01 · G0, G4 | Drei logische MPUs, vier User-Kerne, Clock, Transport Ports / Pfad: simulation/virtual_ecu/ / Refs: AR32;IR09,12;ICD-12 | Deps: WP1.04, WP1.05, WP1.07, WP3.01, WP5.02 / Host-Apps starten, virtuelle Zeit/Reset/Peer-Ausfall reproduzierbar; keine WCET-Behauptung |
| WP5.04 / Virtual CAN und Netzwerk / M01 · G2, G3 | Virtueller CAN/Netzwerk, Arbitration-Modell, Fehler und Latenzen / Pfad: simulation/transports/ / Refs: AR32,40,47;ICD-04,05,12 | Deps: WP5.03, WP1.11 / Deterministischer Trace/Seed; Loss/reorder/overflow und Bus-Off injizierbar |
| WP5.05 / FMI Integration / M05 · G6 | FMI 2/3 Kandidat, Co-Simulation/Model Exchange Adapter / Pfad: simulation/fmi/ / Refs: AR32;ICD-12 | Deps: WP5.03, WP3.08 / Referenz-FMU steuerbar, Zeit/Parameter/Einheiten stimmen; Lizenz und Toleranzen dokumentiert |

MASTER IMPLEMENTATION PLAN

# WS05 · Verification & Integration

Work Package Register · 6–10 von 11

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP5.06 / Reference Vehicle Project / M02 · G0, G5, G6 | Dynamics, Traction, Thermal, Energy als vier Referenzapps / Pfad: projects/reference_vehicle/ / Refs: IR09;AR20,32,47;ICD-12 | Deps: WP5.04, WP3.09, WP3.07, WP3.10, WP4.05, WP4.06, WP4.10 / Vier Apps, zwei Engineers, MDF4, Relay, Replay und fault tests reproduzierbar |
| WP5.07 / CAN Performance Suite / M06 · G2, G4 | Vier-Bus-Lastmatrix mit aktiven User-Kernen / Pfad: tests/performance/can/ / Refs: AR03,38,40;IR04;ICD-05,14 | Deps: WP2.06, WP2.07, WP2.09, WP5.02, WP5.10 / DLC8 1/4 Mbit/s 100%: 0 Drops, max 500µs lokal/remote; weitere DLC/8M separat |
| WP5.08 / System Performance Suite / M06 · G3, G4, G5, G7 | Kombinierte Profile, DDR/Cache, Logging und Download / Pfad: tests/performance/system/ / Refs: AR38,48;IR01–05;ICD-14 | Deps: WP5.10, WP2.13, WP3.05, WP1.10, WP5.07 / Zugesagte Profile inkl. Systemreserve; Worst-case, Drops, WCET, Wire, RAM und Storage evidenziert |
| WP5.09 / Fault & Recovery Suite / M06 · G8 | Reset/Partition/Storage-full/Power Cut/Rollback / Pfad: tests/fault/ / Refs: AR20,35,47;ICD-11,14 | Deps: WP5.10, WP2.14, WP3.12, WP3.07, WP1.09 / Kein globaler Halt gesunder RT; IN_DOUBT/Gap sichtbar, Recovery und tatsächliche Datenverluste dokumentiert |
| WP5.10 / Triple-MPU Integration / M04 · G1, G3, G4 | 2×RK3506 + RK3576, selektive Replikation, reale Dienste / Pfad: tests/integration/bench/ / Refs: AR01,02,06,26;IR12;ICD-03,04 | Deps: WP2.05, WP2.06, WP2.07, WP2.08, WP2.09, WP2.12, WP1.14, WP3.02, WP3.13 / Vier User-Kerne aktiv, beide RT-Links, Logging smoke test; volle Performance erst M06 |

MASTER IMPLEMENTATION PLAN

# WS05 · Verification & Integration

Work Package Register · 11–11 von 11

| WP / Ziel / Gates | Scope und Deliverables | Abhängigkeiten / Abnahme |
| --- | --- | --- |
| WP5.11 / Vehicle Validation / M07 · G9 | Single-ECU Fahrzeugtests, gestufte Sendefreigabe und sichere Abbruchkriterien / Pfad: tests/vehicle/ / Refs: AR20,36;ICD-13,14 | Deps: WP2.15, WP5.08, WP5.09, WP5.06, WP4.07 / Freigegebene Fahrzeug-Testprotokolle, unabhängiger Shutdown/Recovery, dokumentierte Grenzen; keine Safety-Zertifizierung |

MASTER IMPLEMENTATION PLAN

# Technology-PoC-Register

1–9 · P0 = höchstes technisches Risiko; P1 = regulärer Nachweis; optional = kein P1-Blocker.

| ID / Priorität | PoC / WP | Erfolgskriterium |
| --- | --- | --- |
| TP01 · P0 | RK3506 AMP Boot / WP2.03 | 3 unabhängige A7-Instanzen je Modul |
| TP02 · P0 | Pinmux / Dual Ethernet / WP2.04 | 2 CAN und 2 MAC gleichzeitig |
| TP03 · P0 | Shared Memory / WP2.05 | Kohärenz / Reset / bounded Queue |
| TP04 · P0 | CAN FD Volllast / WP2.06, WP5.07 | 4 native CAN; 0 Drops / max. 500 µs im Pflichtprofil |
| TP05 · P0 | MDF4 Writer / WP3.04 | High count/rate, gültige MDF4 und unabhängiger Reader |
| TP06 · P0 | XCPlite / A2L / CDF / WP3.08 | DAQ, scalar/curve/map, CDF Roundtrip, Lizenz |
| TP07 · P0 | Ethernet Fast Path / WP2.07, WP3.01 | Latenz/Wire-Budget unter Mischlast |
| TP08 · P0 | Time Synchronisation / WP2.08, WP3.13 | PPS/PTP, Holdover, Masterwechsel |
| TP09 · P1 | Static User SDK / WP2.09 | Host/ARM gleiche Referenz-App |

MASTER IMPLEMENTATION PLAN

# Technology-PoC-Register

10–18 · P0 = höchstes technisches Risiko; P1 = regulärer Nachweis; optional = kein P1-Blocker.

| ID / Priorität | PoC / WP | Erfolgskriterium |
| --- | --- | --- |
| TP10 · P1 | ELF Loader / WP2.10 | Laden/Entladen, Fault/Recovery |
| TP11 · P1 | Rust Integration / WP2.11 | C-ABI / no_std Referenz-App, früh parallel |
| TP12 · P1 | LAN Multicast / WP4.08 | Ein Fahrzeugstream, 1/2/16 LAN-Empfänger |
| TP13 · P1 | FMI / WP5.05 | FMU steuerbar und zeitkorrekt |
| TP14 · P1 | Persistent App State / WP1.09 | Checkpoint, Power Cut, Restore |
| TP15 · P1 | Multimedia / WP2.13 | Dual Capture/Encode/Vision bei Logging |
| TP16 · P1 | Deployment Recovery / WP3.12 | Fehlerhaftes Update und Rollback |
| TP17 · P1 | Backup Power / WP2.14 | 60 s plus Finalisierung |
| TP18 · Optional | SPI CAN FD / WP2.06 Erweiterung | 4 Zusatz-CAN nur bei Systemreserve; keine User-Core-Nutzung |

MASTER IMPLEMENTATION PLAN

# Erste Implementierungstranche

Foundation und risikoreiche PoCs; Reihenfolge = Startpriorität, nicht zwingend Abschlussreihenfolge.

| Start | WP | Ziel / frühe Teilfreigabe |
| --- | --- | --- |
| 1 | WP5.01 | Development Infrastructure · Vollständiger Host-/Design-Teil; physische Gates bleiben offen. |
| 2 | WP1.01 | Unified Data Model · Vollständiger Host-/Design-Teil; physische Gates bleiben offen. |
| 3 | WP1.02 | Channel Catalog · Vollständiger Host-/Design-Teil; physische Gates bleiben offen. |
| 4 | WP1.05 | Application SDK / ABI · Vollständiger Host-/Design-Teil; physische Gates bleiben offen. |
| 5 | WP3.01 | Binary Wire Protocol · Vollständiger Host-/Design-Teil; physische Gates bleiben offen. |
| 6 | WP1.04 | Signal Store · Vollständiger Host-/Design-Teil; physische Gates bleiben offen. |
| 7 | WP5.02 | Common Test Runner · Vollständiger Host-/Design-Teil; physische Gates bleiben offen. |
| 8 | WP3.04 | MDF4 Writer / Reader · Synthetischer Host-Library-PoC zuerst, Capture-Adapter und Zielhardware-Performance später. |
| 9 | WP3.08 | XCP / A2L / CDF · Host-Library-/Interop-PoC zuerst, lokale RT-DAQ/Distributed Calibration später. |
| 10 | WP5.03 | Virtual ECU · Foundation: virtuelle Uhr, Node/Lifecycle/Transport-Schnittstellen und Smoke-Tests; vollständige Scheduler-/CAN-Integration nach WP1.07/5.04. |
| HW parallel | WP2.01 | P1 Hardware Inventory · Inventar sofort; reale SKU/Pinout und Beschaffungsstatus verifizieren. |
| HW parallel | WP2.02 | RK3506 Bring-up · Beginnt sobald reales Board vorhanden. |
| HW parallel | WP2.03 | AMP Boot · AMP-PoC nach WP2.02; kein Full-Platform-Stack nötig. |
| HW parallel | WP2.04 | Peripheral Matrix · Matrix parallel ab WP2.01; simultaner Bench-Test nach WP2.02. |

WP5.02/Test Runner früh ab Foundation parallel, nicht erst nach vollständigem Signal Store. WP5.03 Foundation nach gemeinsamen Basis-Contracts, voller M01-Nachweis erst nach Scheduler und Transporten. WP3.04 und WP3.08 als isolierte Host-PoCs; WP3.05 Hybrid-Spike unmittelbar nach Writer-PoC. Hardwarepfad WP2.01 sofort, WP2.02/03/04 bei Hardwareverfügbarkeit. Ohne Board nur Inventar/Design, kein Testpass.

MASTER IMPLEMENTATION PLAN

# WP5.01 – Development Infrastructure

WS05 · M00 · G0 · Status: geplant

Referenzen: AR37;IR11–13;ICD-09,14 | Abhängigkeiten: keine.

### Implementierungsauftrag

Vollständiger Host-/Design-Teil; physische Gates bleiben offen. Monorepo skeleton, pinned build, CI, Lizenzinventar; keine Abhängigkeit von CANView, keine Legacy-Migration.

### Deliverables

Datei-/Modulziele: architecture/, ci/, CMakePresets.json. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| INF-001 | Clean checkout in leerer Umgebung; Configure/Build/Test auf Windows und Linux (gepinnt). | Exit 0; Toolchain-Version, Commit, Artefakthash und Report vorhanden. |
| INF-002 | Unzulässige Abhängigkeit aus core/ auf firmware/ einführen. | Boundary-Check schlägt fehl; keine Änderung außerhalb erlaubter Pfade. |
| INF-003 | Bibliothek ohne Lizenz-/Versionsmetadaten eintragen. | Validator meldet fehlende Metadaten; kein Release-Pass. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP1.01 – Unified Data Model

WS01 · M00 · G0 · Status: geplant

Referenzen: AR05,24,28,48;ICD-01 | Abhängigkeiten: WP5.01.

### Implementierungsauftrag

Vollständiger Host-/Design-Teil; physische Gates bleiben offen. UUID, Typen, Einheiten, Ownership, Timing, Schema. AR49: Capability-Schema und optionales Naming-Profil; REG-24.

### Deliverables

Datei-/Modulziele: contracts/catalog/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| CAT-001 | Signal UUID anlegen, umbenennen und Producer-MPU wechseln. | UUID bleibt identisch; Source-Mapping explizit aktualisiert. |
| CAT-002 | Doppelte UUID, zwei Owner und inkompatible Einheit einspeisen. | Alle ungültigen Manifeste mit eindeutiger Fehlerdiagnose abgelehnt. |
| CAT-003 | Alle primitiven Typen, Array/Struct mit Bounds und NaN-Policy validieren. | Erlaubte Werte akzeptiert; falsche Typen/Bounds abgelehnt. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP1.02 – Channel Catalog

WS01 · M00 · G0 · Status: geplant

Referenzen: AR24,48;ICD-01 | Abhängigkeiten: WP1.01.

### Implementierungsauftrag

Vollständiger Host-/Design-Teil; physische Gates bleiben offen. Catalog laden, kanonisieren, validieren und hashen. AR49/50: Code-First-Metadaten zusammenführen; message-spezifische Source-Keys; REG-03.

### Deliverables

Datei-/Modulziele: core/catalog/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| CAT-004 | Catalog mit 65.536 eindeutigen Signalen erzeugen. | Alle Indizes 0…65535 nutzbar; kein Sentinel-Konflikt. |
| CAT-005 | 65.537. Signal einfügen, danach Reihenfolge ändern. | Kapazitätsfehler; kanonischer Hash bei semantisch gleichem Input unverändert. |
| CAT-006 | Export/Reimport und Generationwechsel. | UUID und Typ bleiben erhalten; alte Runtime-Handles werden abgewiesen. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP1.05 – Application SDK / ABI

WS01 · M00 · G0, G1 · Status: geplant

Referenzen: AR21,22,25;IR06;ICD-02 | Abhängigkeiten: WP1.01.

### Implementierungsauftrag

Vollständiger Host-/Design-Teil; physische Gates bleiben offen. C-Header, C++ Wrapper, Rust-Binding, App Descriptor und Host ABI. AR49: Code-First-Descriptor für C/C++/Rust und Konfliktprüfung; REG-15.

### Deliverables

Datei-/Modulziele: sdk/, contracts/abi/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| ABI-001 | C/C++ und Rust Host-Referenz kompilieren; size/align/offsetof vergleichen. | ABI-Vertrag identisch je Target; kein Panic/Exception über ABI. |
| ABI-002 | Major mismatch, kleinerer kompatibler Minor-Descriptor und invalid handle. | Inkompatibel abgelehnt; additive Minor-Erweiterung über size geprüft. |
| ABI-003 | Referenz-App init/start/step/stop/shutdown ausführen. | Erwartete Status und Werte; ARM-Nachweis separat WP2.09/11. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP3.01 – Binary Wire Protocol

WS03 · M00 · G0, G3 · Status: geplant

Referenzen: AR26;IR02,03;ICD-04 | Abhängigkeiten: WP1.01.

### Implementierungsauftrag

Vollständiger Host-/Design-Teil; physische Gates bleiben offen. Versionierte Header, Records, Golden Vectors und Parser.

### Deliverables

Datei-/Modulziele: contracts/wire/, core/wire/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| WIRE-001 | CRC32C ASCII 123456789 und handgefertigte LE-Header/Record-Vektoren. | 0xE3069283; bitgenaue Encode/Decode; MAX Payload 1424 B. |
| WIRE-002 | Trunkierung, Länge, falsche CRC, Generation, Boot-ID und Typ fuzzing. | Ungültiges Paket abgewiesen; keine OOB-Zugriffe/Crashes. |
| WIRE-003 | Sequence wrap, duplicate, reorder, Epochwechsel und Slot 65535. | Explizite Gap/Reset-Semantik; kein stale update; 65535 gültig. |
| WIRE-004 | TIMED32/GROUP Entwurf mit Source/RX unbekannt und variabler Unsicherheit. | Validitätsbits eindeutig; keine erfundene Latenz; erst nach Review binär einfrieren. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP1.04 – Signal Store

WS01 · M01 · G1, G4 · Status: geplant

Referenzen: AR05,39,48;IR01;ICD-01,03 | Abhängigkeiten: WP1.01, WP1.02, WP1.05.

### Implementierungsauftrag

Vollständiger Host-/Design-Teil; physische Gates bleiben offen. Vorallokierte Hot Values, selektive Timing-/Override-/History-Regionen. AR51/52: Explizite Fallback-Quality; keine stille Synthese; REG-07.

### Deliverables

Datei-/Modulziele: core/signal_store/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| SIG-001 | 65.536 logische Signale, selektive Materialisierung und Slot 65535. | Kapazitätsgrenze korrekt; tatsächlicher RAM-Bedarf gemessen. |
| SIG-002 | Falscher Typ und nicht autorisierter Writer publizieren. | Explizite Ablehnung ohne Änderung des bisherigen Werts. |
| SIG-003 | Konkurrierender Read/Publish und Reset mit Sequenzprüfung. | Wert/Quality/Timing aus derselben Publikation; kein torn read. |
| SIG-004 | Known/unknown Source, RX, Unsync, stale und Override. | Alter/Latenz nur bei gültiger Zeitbasis; Originalwert erhalten. |
| SIG-005 | Fast Path mit Allokations-/Blocking-Instrumentierung stressen. | Keine Runtime-Heap-Allokation oder blockierender Netzwerkzugriff; Benchmark report. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP5.02 – Common Test Runner

WS05 · M00 · G0 · Status: geplant

Referenzen: AR47;IR13;ICD-14 | Abhängigkeiten: WP5.01.

### Implementierungsauftrag

Vollständiger Host-/Design-Teil; physische Gates bleiben offen. Manifest-basierter Host/SIL/HiL Runner, Seeds, Evidence.

### Deliverables

Datei-/Modulziele: tests/runner/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| RUN-001 | Je einen Pass-, Fail-, Skip- und Blocked-Test definieren. | Status unterscheidbar, Fehler propagiert; kein falscher Pass. |
| RUN-002 | Gleichen Seed/Stimulus zweimal ausführen, Artefakte hashen. | Deterministische Host-Ergebnisse; Metadaten und Exit-Code vorhanden. |
| RUN-003 | HiL ohne Board/Fixture ausführen. | BLOCKED, keine Sendefreigabe; kein Hardware-Pass. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP3.04 – MDF4 Writer / Reader

WS03 · M02 · G5 · Status: geplant

Referenzen: AR30;IR08;ICD-08 | Abhängigkeiten: WP5.01.

### Implementierungsauftrag

Synthetischer Host-Library-PoC zuerst, Capture-Adapter und Zielhardware-Performance später. Library-PoC, Writer-Schnittstelle, unabhängige Readerprüfung.

### Deliverables

Datei-/Modulziele: services/mdf/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| MDF-001 | 32.768 User-Kanäle ×1 Hz, synthetische bekannte Werte, 60 s Host. | Unabhängiger Reader prüft Kanalanzahl, Zeit, Werte, Quality und Pflichtsatz; keine Drops. |
| MDF-002 | 1.024 User-Kanäle ×2 kHz, 60 s + Raw CAN/Events nach Testprofil. | 2.048.000 User-Samples/s; Throughput/CPU/RAM/Disk/Größe dokumentiert; keine Datenlücke im Test. |
| MDF-003 | Mixed rates, Calibration-Checkpoint, Change/Event, Raw DLC0/8/64 und Parallel-Read. | Werte und historische Dataset-ID rekonstruierbar; Dateien standardkonform. |
| MDF-004 | Writer während Segmentcommit abbrechen; Neustart/Scan. | Abgeschlossene Segmente gültig; offenes Segment recovered oder explizit als Lücke; keine erfundene Verlustgrenze. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP3.08 – XCP / A2L / CDF

WS03 · M02 · G6 · Status: geplant

Referenzen: AR14,27;ICD-07 | Abhängigkeiten: WP5.01, WP1.01.

### Implementierungsauftrag

Host-Library-/Interop-PoC zuerst, lokale RT-DAQ/Distributed Calibration später. XCPlite/A2L/CDF-PoC und Mapping-Adapter.

### Deliverables

Datei-/Modulziele: services/standards/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| STD-001 | Gepinnte XCPlite/A2L/CDF Kandidaten lokal bauen; Lizenz/Linkage inventarisieren. | Build und SPDX/NOTICE dokumentiert; nicht geeignete Kandidaten begründet. |
| STD-002 | Referenz-XCP-Client gegen Host-Server; scalar/curve/map, DAQ, Page-Switch. | A2L-Mapping eindeutig, Read/Write und Eventzeiten korrekt; Fehler nicht als Erfolg quittieren. |
| STD-003 | CDF Roundtrip mit Units/Achsen und native History/Branch-Referenzen. | Keine stillen Verluste; Erweiterungen getrennt; Hash- und Conflict-Policy dokumentiert. |
| STD-004 | Zwei native Sessions mit disjunkten/konkurrierenden Writes und XCP-Write testen. | Objektrevisionen respektiert oder Integrationsblocker offen; kein unkontrollierter Memory-Write. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP5.03 – Virtual ECU

WS05 · M01 · G0, G4 · Status: geplant

Referenzen: AR32;IR09,12;ICD-12 | Abhängigkeiten: WP1.04, WP1.05, WP1.07, WP3.01, WP5.02.

### Implementierungsauftrag

Foundation: virtuelle Uhr, Node/Lifecycle/Transport-Schnittstellen und Smoke-Tests; vollständige Scheduler-/CAN-Integration nach WP1.07/5.04. Drei logische MPUs, vier User-Kerne, Clock, Transport Ports.

### Deliverables

Datei-/Modulziele: simulation/virtual_ecu/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| SIL-001 | Boot von drei virtuellen Nodes, vier logische User-Kerne und statische Host-Apps. | Eindeutige Boot-IDs, Ownership, reproduzierbarer Start/Stop; keine SoC-Emulation behauptet. |
| SIL-002 | Virtuelle Uhr steppen/beschleunigen; identische Eventzeit auf zwei Nodes. | Definierte Tie-Break-Reihenfolge und gleicher Trace bei gleichem Seed. |
| SIL-003 | Linkverlust, Reboot, verspätete/duplizierte Pakete injizieren. | Explizite Quality/Gap/Generation, gesunde Nodes bleiben aktiv. |
| SIL-004 | Engineering-Handshake gegen Virtual ECU; fehlende Capability anfordern. | Identischer API-Vertrag; Unsupported/Blocked sichtbar. Vollintegration nach WP1.07/5.04. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP2.01 – P1 Hardware Inventory

WS02 · M00 · G0 · Status: geplant

Referenzen: AR01,18,19,36;IR10;ICD-13 | Abhängigkeiten: WP5.01.

### Implementierungsauftrag

Inventar sofort; reale SKU/Pinout und Beschaffungsstatus verifizieren. Exakte Board-SKU, Schaltplan, Pinout, SDK, BoM, Beschaffungsstatus.

### Deliverables

Datei-/Modulziele: hardware/p1/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

Bench only: Versorgung, physische Abschaltung, Bus-Lastgenerator und Debug-Fixture vor Test prüfen. Fehlende Hardware/Instrumentierung = BLOCKED. Keine Fahrzeug-TX-Freigabe.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| HW-001 | Beschaffbare exakte SKUs, Pinout/Schaltplan, BSP-Commit und Versorgung erfassen. | Quellen und Revision je Item; unbekannte Pins markiert, keine SoC-Pinannahme. |
| HW-002 | Peripheral-Matrix für 2 CAN + 2 MAC je RT und PPS/Debug erstellen. | Konflikte/Hypothesen explizit; Prüfplan für HW-006; Bestellung nicht als Testpass werten. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP2.02 – RK3506 Bring-up

WS02 · M03 · G1 · Status: geplant

Referenzen: AR06,15;ICD-13 | Abhängigkeiten: WP2.01.

### Implementierungsauftrag

Beginnt sobald reales Board vorhanden. Flash, Boot, UART/JTAG, reproducible BSP build.

### Deliverables

Datei-/Modulziele: platform/rk3506/bringup/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

Bench only: Versorgung, physische Abschaltung, Bus-Lastgenerator und Debug-Fixture vor Test prüfen. Fehlende Hardware/Instrumentierung = BLOCKED. Keine Fahrzeug-TX-Freigabe.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| HW-003 | BSP clean build, Image flashen, UART Bootlog und JTAG/Debug prüfen. | Reproduzierbare Befehle, Imagehash, Boardrevision und Log; Recovery-Weg getestet. |
| HW-004 | Beschädigtes Testimage bzw. definierten Recovery-Modus im Bench testen. | Board wieder flashbar; keine Fahrzeugausgänge aktiv. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP2.03 – AMP Boot

WS02 · M03 · G1 · Status: geplant

Referenzen: AR06;IR10;ICD-02,03 | Abhängigkeiten: WP2.02.

### Implementierungsauftrag

AMP-PoC nach WP2.02; kein Full-Platform-Stack nötig. Drei A7-Runtimes, Boot-/Memory-/IRQ-Partitionierung.

### Deliverables

Datei-/Modulziele: firmware/amp/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

Bench only: Versorgung, physische Abschaltung, Bus-Lastgenerator und Debug-Fixture vor Test prüfen. Fehlende Hardware/Instrumentierung = BLOCKED. Keine Fahrzeug-TX-Freigabe.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| AMP-001 | Drei A7-Runtimes mit separaten Memory-/IRQ-Zuordnungen und Heartbeats booten. | Drei gleichzeitig lebende Instanzen ohne Linux-Abhängigkeit; zwei exklusive User-Kerne. |
| AMP-002 | User-Workload auf beiden User-Kernen, System-Core IRQ/Load aktiv. | Keine Systemdienste auf User-Kernen; Cache/DDR-Interferenz und Fehlerdomänen gemessen. |
| AMP-003 | Eine App/Core gezielt stoppen bzw. Fault injizieren. | Tatsächliche Resetgranularität nachgewiesen oder als Blocker; keine unbewiesene Isolation. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# WP2.04 – Peripheral Matrix

WS02 · M03 · G1 · Status: geplant

Referenzen: AR02,03,18,36;IR10;ICD-13 | Abhängigkeiten: WP2.01, WP2.02.

### Implementierungsauftrag

Matrix parallel ab WP2.01; simultaner Bench-Test nach WP2.02. Pinmux/Clock/IRQ/DMA-Konflikte und gleichzeitiger Betrieb.

### Deliverables

Datei-/Modulziele: hardware/p1/pinmux/. Zusätzlich öffentliche Contracts, Build-/Test-Target, README mit reproduzierbaren Befehlen, Ergebnisreport mit Commit/Versionen. Out of scope: fremde Work Packages, P2-Freeze, unbewiesene Target-Performance und ungefragte Schnittstellenänderungen.

Bench only: Versorgung, physische Abschaltung, Bus-Lastgenerator und Debug-Fixture vor Test prüfen. Fehlende Hardware/Instrumentierung = BLOCKED. Keine Fahrzeug-TX-Freigabe.

### Akzeptanztests

| Test-ID | Stimulus | Erwartetes Ergebnis |
| --- | --- | --- |
| HW-005 | Pinmux/Clock/IRQ/DMA-Konfiguration mit realem Board abgleichen. | Keine gleichzeitigen Pin-/Ressourcenkonflikte im Pflichtprofil; PPS/Debug dokumentiert. |
| HW-006 | Zwei native CAN FD und zwei MAC gleichzeitig je RK3506 unter Bench-Last betreiben. | Alle vier Interfaces gleichzeitig funktionsfähig; tatsächliche Drops/Fehler/Linkrate protokolliert. |
| HW-007 | PPS-Capture, Timer, Debug und Watchdog während Interface-Betrieb prüfen. | Capabilities bestätigt oder Blocker mit Fallback/Änderungsbedarf; kein P2-Freeze ohne Nachweis. |

### Definition of Done

Relevante Tests PASS mit Evidence; nicht verfügbare Target-Tests explizit BLOCKED. Review von Contract-/Scope-Abweichungen. Keine Änderung der freigegebenen Anforderungen; ungeklärte technische Parameter als ADR/TBD erfassen.

MASTER IMPLEMENTATION PLAN

# Repository und agentischer Workflow

| Pfad | Zweck |
| --- | --- |
| architecture/ | Baseline, ICD, IRR, MIP, decisions, requirements, work_packages, test_specs, verification |
| contracts/ | Schemas, ABI, Wire, generierte Bindings |
| core/ | Catalog, Store, Scheduler, Dataset, Resource Manager |
| platform/ · firmware/ | Host/RK3506/RK3576 Backends, HAL, Boot |
| services/ · sdk/ | MDF4/Calibration/Deployment/Media, C/C++/Rust SDK |
| engineering/ · simulation/ | Common Library, FindSys, SysAdmin, SysInspect, CLI, SIL/FMI |
| hardware/ · projects/ | Bench/Carrier/Mainboard, Referenzfahrzeug |
| tests/ · ci/ · third_party/ | Runner, Unit/SIL/HiL, Builds, gepinnte Abhängigkeiten und Lizenzen |

### Agentischer Ausführungscontract

Agent liest referenzierte AR/IR/ICD und WP-Manifest; validiert Abhängigkeiten und Arbeitsbaum. Implementiert ausschließlich zugewiesenen Scope, erzeugt Tests und führt verfügbare Backends aus. Abweichung → ADR/Review statt stiller Vertragsänderung. Report enthält Commit, Änderungen, Testbefehle, Resultate, offene Blocker. Keine parallelen Änderungen desselben Contracts ohne Review; gemeinsame Schnittstellen über versionierte PRs.

### Definition of Done (für alle WPs)

Scope/Contracts erfüllt; Build und Unit-/Integrationstests erfolgreich; Grenzfälle/Faults, Ressourcen/Performance soweit relevant gemessen; keine ungewollten Fremdänderungen; Docs, Lizenzen und Abhängigkeiten aktualisiert; Evidence mit Commit/Hash. Host, SIL, Bench und Vehicle separat freigeben. SKIP/BLOCKED ist kein PASS. Nachweis der Hardware-Gates nicht durch Dokumente ersetzen.

<a id="source-page-36"></a>

<!-- MASTER IMPLEMENTATION PLAN  /  36 -->

## GA-002 · Work-Package-Erweiterungen (1/2)

AR49–56 bestätigt; keine zusätzlichen WP-IDs, Abhängigkeiten und Phase unverändert. Normative Ergänzung der WP-Aufträge.

### AR49 – User-Code Instrumentation

Zwei Deklarationswege, ein kanonischer Catalog. C/C++-Makros und Rust-Attribute/-Makros exportieren Signale, Parameter, State und Tasks samt Typ, Einheit, Owner und Capabilities. Stabile UUIDs bleiben bei Rename/Rebind erhalten; Konflikte blockieren den Build. Optionales Naming-Profil mit Linter, keine verpflichtenden Präfixe.

Betroffene WPs: WP1.01, WP1.02, WP1.03, WP1.05, WP4.05 · ICD-01/02/12

### AR50 – DBC & Communication Management

Projektbezogene DBC-Registry mit Import/Replace/Enable/Disable/Remove, Bus- und Local-Node-Zuordnung, Force RX/TX, Ignore, Signal-Overrides, Rebuild und Diagnose. TX Message State erhält nicht bearbeitete Signalwerte; Routing und Sendefreigaben werden atomar lokal aktiviert und zurückgelesen. Raw Logging unabhängig von DBC und Decode-Filtern; Advanced Raw/HAL bleibt möglich.

Betroffene WPs: WP1.02, WP1.03, WP1.11, WP4.07 · ICD-01/05/09/12

### AR51 – Signal Conditioning & Fallback

Optionale Gain/Offset/Kennlinien-/Filterfunktionen mit normalen Calibration-Datasets; User-Code darf eigene Verarbeitung bereitstellen. Invalid, Keep Last, Default, Application Fallback und Degradation explizit konfigurieren. Reale Signale werden nie still durch synthetische Daten ersetzt; Ersatzwert, Herkunft, Alter und Quality bleiben sichtbar. Producer-, Capture- und Fresh-Sample-Raten getrennt darstellen; Sample-and-hold erlaubt.

Betroffene WPs: WP1.04, WP1.12, WP3.02, WP4.05 · ICD-01/02/07/08

### AR52 – Capture Consistency

Eine Signalpublikation entsteht einmalig beim Producer; Consumer sind keine Quellen. Identische Publikation hat konsistente Originalwerte, Source-Time, Source-Quality und Sequenz; lokale Age-/Link-Quality getrennt. Unabhängige Consumer-Raten und Capture-Ereignisse bleiben zulässig. Simulationswerte/Rauschen einmalig im virtuellen Fahrzeug erzeugen.

Betroffene WPs: WP1.04, WP3.02, WP3.11, WP5.03 · ICD-01/03/04/08/12

<a id="source-page-37"></a>

<!-- MASTER IMPLEMENTATION PLAN  /  37 -->

## GA-002 · Work-Package-Erweiterungen (2/2)

AR49–56 bestätigt; keine zusätzlichen WP-IDs, Abhängigkeiten und Phase unverändert. Normative Ergänzung der WP-Aufträge.

### AR53 – Project Synchronization & Device Provisioning

Aktive und persistente Fahrzeugstände komponentenweise lesen, vergleichen, bewusst pullen/pushen und kompatible Änderungen mergen. Kein implizites Überschreiben lokaler Working Copies; inkompatible Handles/A2L-Adressen nicht nutzen. Geräte provisionieren, Identität/Netz konfigurieren, Selftest/Recovery/Factory Reset separat. Quellcode auf ECU nicht verpflichtend; verfügbare Binärartefakte und referenzierte Quellen unterscheiden.

Betroffene WPs: WP3.06, WP3.12, WP4.03, WP4.07 · ICD-07/09/11/12

### AR54 – Session & Storage Lifecycle

Session Library mit Latest/Missing/Auto-Download, Wiederaufnahme, Manifest-/Hash-Verifikation, Deduplication, explizitem Remote Delete, Retention und Index-Rebuild. Persistente Run-Nummer und konfigurierbares Display-/Dateinamenschema zusätzlich zu UUID; kein globaler Samplecounter. Automatisches Löschen standardmäßig aus; Downloads pausieren Onboard Logging nicht.

Betroffene WPs: WP3.05, WP3.09, WP4.08, WP4.09 · ICD-08/12

### AR55 – Host Telemetry Recording

SysInspect Acquisition Manager kann den bereits empfangenen Fahrzeugstream manuell, automatisch oder ereignisgesteuert als MDF4 aufzeichnen. Kein zusätzlicher Fahrzeugstream, kein Einfluss auf Onboard Logging. Originalzeit, Sequenzen, Lücken und verfügbare Metadaten erhalten; Telemetry Recording eindeutig vom vollständigen Onboard-Bundle unterscheiden und korrelieren.

Betroffene WPs: WP3.09, WP3.10, WP4.08, WP4.09 · ICD-08/10/12

### AR56 – Display Templates & Composite Widgets

Versionierte Display-Templates, verschachtelte Gruppen, parametrisierte Signalbindungen, Instanz-Properties, Conditions und projektübergreifende Bibliothek. Für SysAdmin und SysInspect soweit sinnvoll; Measurement-Abos aus aktiven Bindings ableiten. Kein grafischer Algorithmus-Editor; keine Änderung von Loggingtable oder Telemetrieprofil durch Layouts.

Betroffene WPs: WP4.04, WP4.05, WP4.10 · ICD-12

<a id="source-page-38"></a>

<!-- MASTER IMPLEMENTATION PLAN  /  38 -->

## GA-002 · Regressionstestregister (1/2)

Alle Tests: not_run. REG-01–14 aus Audit abgeleitet; REG-15–24 zusätzliche Abnahmeentwürfe für die bestätigten Funktionen.

| Test / WP | Stimulus | Erwartung |
| --- | --- | --- |
| REG-01 / WP3.11 | Zwei Clients abonnieren dieselbe Producer-Sequenz; einer hat andere Capture-Rate. | Identischer Originalwert/Source-Time/Source-Quality je Publikation; kein eigener Producer; lokale Age/Link-Quality separat. |
| REG-02 / WP1.03 | DBC importieren, Local Node nur als Signal-Receiver deklariert. | Node erkannt und RX-Rollen korrekt; keine falsche TX-Freigabe. |
| REG-03 / WP1.02 | Zwei gleichnamige Signale in unterschiedlichen CAN-Messages importieren. | Eindeutige Source-Keys und UUIDs; kein Namenskonflikt-Abbruch. |
| REG-04 / WP1.03 | DBC deaktivieren, aktivieren, zweimal identisch rebuilden. | Nur aktive Quellen wirksam; identischer Input erzeugt identische Artefakte; Auswirkungen sichtbar. |
| REG-05 / WP1.11 | Zwei disjunkte Signalwerte derselben TX-Message ändern. | Beide Werte bleiben erhalten, andere Werte unverändert; konsistenter Frame-Snapshot. |
| REG-06 / WP1.11 | Unzulässigen Standardprofil-TX auslösen und erlaubten TX vergleichen. | Verbotener TX abgelehnt/protokolliert; erlaubter TX erreicht Testbus. |
| REG-07 / WP1.04 | Reales CAN-Signal ausfallen lassen, Simulation deaktiviert. | Keine synthetische Substitution; STALE/INVALID bzw. explizite Fallback-Quality mit Originalzeit. |
| REG-08 / WP4.05 | Control Widget an read-only RX binden. | Nicht zulässiger Control-Typ abgelehnt; kein TX oder Calibration-Write. |
| REG-09 / WP3.12 | Deployment-Upload vor Hashprüfung unterbrechen. | Inkomplette Artefakte bleiben inaktiv; Previous-good unverändert. |
| REG-10 / WP3.12 | Absolute Pfade, ../ und Archivpfade mit Traversal als Paketinhalt anbieten. | Ablehnung; keine Datei außerhalb Staging/zulässigem Ziel verändert, auch bei Security NONE. |
| REG-11 / WP3.11 | Measurement-Layout bei voll reserviertem Logging/Telemetry ändern. | Rate reduziert oder Abo abgelehnt; aktive Konfiguration und Ressourcenreservierung unverändert. |
| REG-12 / WP3.11 | Client ohne Disconnect ausfallen lassen. | Lease/Abos laufen ab, temporäre Ressourcen frei; persistente Konfiguration unverändert. |

<a id="source-page-39"></a>

<!-- MASTER IMPLEMENTATION PLAN  /  39 -->

## GA-002 · Regressionstestregister (2/2)

Alle Tests: not_run. REG-01–14 aus Audit abgeleitet; REG-15–24 zusätzliche Abnahmeentwürfe für die bestätigten Funktionen.

| Test / WP | Stimulus | Erwartung |
| --- | --- | --- |
| REG-13 / WP3.02 | 500-Hz-Producer mit 2-kHz-Latest-Capture betreiben. | Raten getrennt ausgewiesen; vier Capture-Zeitpunkte je idealer Producer-Periode, kein erfundener Source-Timestamp. |
| REG-14 / WP5.06 | Build, Deploy, Record, Download und Verify mit virtuellem Fahrzeug ausführen. | Katalog/Deployment/Dataset konsistent; MDF4 unabhängig lesbar; Aufzeichnung läuft bei Download weiter. |
| REG-15 / WP1.05 | Dieselbe Definition per Catalog und C/C++/Rust-Instrumentierung zusammenführen; Typkonflikt injizieren. | Kanonische Identität und Capabilities konsistent; Konflikt blockiert Build; keine zweite autoritative Definition. |
| REG-16 / WP1.12 | Gain/Offset-Dataset während Betrieb aktivieren; Originalwert und Korrektur loggen. | Korrektur ab tatsächlicher Aktivierungsgrenze, Originalwert erhalten, Dataset-Historie rekonstruierbar. |
| REG-17 / WP4.07 | Lokaler Projektstand weicht vom Target ab; Compare/Pull und inkompatibles Write versuchen. | Readback ohne stilles Überschreiben; unkompatibles Handle abgelehnt; Pull explizit. |
| REG-18 / WP4.03 | Zwei Geräte mit identischem Alias entdecken; eines neu provisionieren. | UUID/MAC/Interface unterscheiden Geräte; Selftest und eindeutige Zuordnung; Factory Reset getrennt. |
| REG-19 / WP4.08 | Bundle-Download unterbrechen, ein Video fehlt, danach fortsetzen und verifizieren. | Kein COMPLETE vor vollständiger Manifestprüfung; kein Duplikat; kein automatisches Löschen ohne Opt-in. |
| REG-20 / WP3.09 | Run Counter reservieren, Neustart und Namenskollision erzwingen. | Keine Wiederverwendung einer vergebenen Nummer; UUID eindeutig, sichere Kollisionsbehandlung; Lücken zulässig. |
| REG-21 / WP4.08 | Telemetrie mit Sequenzlücken empfangen, parallel LAN verteilen und MDF4 schreiben. | Ein Fahrzeugstream; erhaltene Source-Zeit, Gap-Marker und Herkunft; Onboard unverändert. |
| REG-22 / WP4.04 | Vier Template-Instanzen mit unterschiedlichen Bindings und einer unzulässigen Bindung laden. | Gültige Bindings korrekt aufgelöst, Fehler sichtbar; deduplizierte Measurement-Abos; Logging/Telemetry unverändert. |
| REG-23 / WP1.11 | Routing-Generation mit ungültiger Regel und danach gültigem Update aktivieren. | Ungültiges Update lässt alte Generation aktiv; gültiges lokal atomar; aktiver Hash aus Target-Readback; Raw-Logging getrennt. |
| REG-24 / WP1.01 | Capability-Kombinationen und optionales Naming-Profil validieren. | RX-Override erzeugt keine TX-Berechtigung; eigener Naming-Stil bei deaktiviertem Linter zulässig. |

## Approved supplement · 2026-12-09

Work-package contracts incorporate the approved runtime, publication and logging supplement. Dependency order and hardware gates are retained. See [approval and traceability](../verification/architecture-approval-2026-12-09.md).

<a id="structured-calibration-plan"></a>

## Structured calibration implementation sequence · 2026-12-10

Use the [approved direction and technical specification](../verification/DR-native-structured-calibration.md)
and [SC acceptance requirements](VCLP_IRR_Rev1.1.md#structured-calibration-requirements).
These are integration increments, with prerequisite contracts called out per
increment. The authoritative WP dependency graph and original gates still
apply. Host PoCs can use admitted prerequisite subsets. Evidence in one
increment cannot mark another package complete.

| Order | WPs and contract | Implementation and prerequisites | Executable checks and expected host evidence | Target evidence |
| --- | --- | --- | --- | --- |
| 0 · Prepare Gate | WP1.02/1.03/1.05, ICD-01/02/14, SC-A1 | Verify Catalog axis schemas and generate metadata; lock down the approved SDK prefix independently of the approved extension. After ABI approval implement generated C/C++/Rust fields and layout checks. WP1.01/1.02/1.10 are existing prerequisites. | SC-A01/02/03. Save Catalog/binding hashes, independent build logs, layouts and loader rejection results. | A7 hard-float layout, import and descriptor tests with the target toolchain. |
| 1 · Local lookup bank | WP1.05/1.06/1.07, WP2.05/2.09, CAL-A, ICD-02/03/14, SC-A2/A3 | After 0, build immutable bank and generation-bound public lookup/part access. Add standard arithmetic, custom bounded reads and retirement. Reuse lifecycle and snapshot hooks. | SC-A04–09. Save oracle comparison, concurrent release trace, allocation/copy/IPC instrumentation and host bounds. | Local residency, coherent or noncoherent AMP handoff, cache/failover behavior and WCET on four cores under combined load. |
| 2 · Prepare the CAL-B path | WP3.06/3.07/3.12/3.13, ICD-06/07/09, SC-B1 | With canonical Catalog datasets and the WP3.08 interchange baseline, connect a verified initial artifact to compatibility, bank preparation, activation and rollback. Full upload/resume is a parallel CAL-B follow-up with the same checks. Reuse existing scheduled pre-arm checks. Transfer features beyond the verified artifact path do not gate the initial cell-edit slice. | SC-B01–05. Save verified manifests, distinct active hashes and phase/outcome/clock traces including aborted/failed attempts. | Target loader and placement, measured activation boundary lead and uncertainty, physical participants and crash/rejoin. |
| 3 · CAL-C edit on native path | WP3.07/4.01/4.02, ICD-07/12, SC-C1 | After 1/2, admit patch bounds, diff and source read sets. Connect authorized Engineering cell edit to local bank and native scalar+map+curve fixture. After the cell-edit slice has reached 4, add region/axis, backend recipes, freeze and inverse edits. Respect WP3.01 and per-session ownership. | SC-C01–04. Save before/after hashes, conflict/rebase and idempotent retry evidence. Measure command-to-confirmed-activation distributions against the provisional objective. | Mixed-load command measurement and target bank prep interference. |
| 4 · Record and observe the connected slice | WP1.13/3.02/3.04/3.05/3.08/3.11/5.03, ICD-07/08/12/14, SC-D1/D2/E1 | After local activation, trace phases and anchors through existing Capture/MDF while the native fixture runs. Add independent XCP/DAQ reads, D3/D4 and overflow evidence. Initiate the same fixture via the authorized single-cell edit. | SC-D01–08, SC-E01. Save independent MDF and DAQ readback, actual Active Cell evidence, history through rollover, gaps and recovery artifacts. | SSD durability, full System Core and user budgets, physical CAN G2 and nonblocking operation at admitted rates. |
| 5 · Engineering and reconstruction | WP4.04/4.06/4.10, ICD-08/12, SC-C1/D2 | With WP4.01, Acquisition Manager and 3/4, wire actual lookup visualization to online editor, stored history and independent analysis. | SC-C04, SC-D07/09, SC-E02. Save compare/merge/freeze, session independence and matching live/offline view. | Admitted network and retention use on final deployment. |
| 6 · Physical qualification | WP2.08/2.09/5.08/5.09, ICD-03/06/08/14, SC-E1 | After host connected evidence and normal target gates, qualify profiles and repeat hardware fault/load suites. | SC-E03/04 contract and trace tooling reuse. Host evidence is an input. | ARM/AMP, WCET, storage durability, measured scheduled-apply bounds and 500 µs G2 on real systems. |

First integration objective is Engineering single-cell edit → authorized
transaction → local revision activation → native map lookup → read-only
XCP and Active Cell → MDF → independent historical reconstruction.
A complete dataset activation and a custom lookup using bounded axis/cell
reads exercise the same activation and recording path. Implement these as
separate test increments. CAL-C and CAL-D control-plane pieces can be
prepared in parallel against approved scalar behavior while the structured
ABI implementation is under way. Keep target release and distributed work behind their
existing dependency gates.
