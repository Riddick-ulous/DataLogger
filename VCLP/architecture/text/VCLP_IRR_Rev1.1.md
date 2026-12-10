<a id="source-page-01"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  01 -->

# Implementation Readiness Review

VCLP-IRR-001 · Rev. 1.1 · 06.12.2026 · Entscheidungskonsolidierung

Geltung: ARCH-001 Rev. 1.6 und ICD-001 Rev. 0.5. AR01–AR56 und IR01–IR13 bestätigt. Dokumentenbasierter Review ohne Hardware-/Bibliotheksnachweise. GA-002 ergänzt funktionale Anforderungen, nicht die 13 IR-Entscheidungen; MIP-001 Rev. 1.1 übernimmt sie.

### Freigabeempfehlung

| Klasse | Umfang |
| --- | --- |
| Implementierbar | Repository/CI, logisches Catalog-Schema, Host-ABI, Signal Store, DBC, Simulator, Trigger, Dataset-Logik, Engineering UI gegen virtuelle Backends. |
| Mit PoC / Review | MDF4, XCPlite/A2L/CDF, FMI, Timing-Record, Transaktionen, Multicast, State, Loader/Rust, Linux/Media. Host-Prototypen sofort, endgültige Freigabe nach Nachweis. |
| Kritischer HW-Nachweis | AMP, Pinmux, Shared Memory/Cache, CAN FD, Ethernet, PPS/PTP, Power und P2-Hardware. Früh beginnen; kein Hardware-Freeze aus Datenblattannahmen. |

### Nicht verhandelbare Randbedingungen

Vier exklusive User-Kerne; vier native CAN FD 1/4 Mbit/s, 100 % DLC8 ohne Drops und max. 500 µs bis lokaler/Remote-User-Store; optionale 8 Mbit/s/SPI separat. 65.536 verwaltbare Signale, 32.768 gleichzeitig geloggte User-Signale, 1.024 ×2 kHz / 2,048 MSa/s plus Pflichtsatz. 60 s Pre/Post und Power-Off. CAL01–27 Pflicht. MDF4 nativ, kein Legacy; CANView separat. Ein Fahrzeugstream SysInspect→LAN-Multicast; individuelle SysAdmin-Sessions; Multi-ECU erst nach M07.

<a id="source-page-02"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  02 -->

## IR01 – Signal Store

Status: bestätigt · Wahl B

| Variante | Konzept |
| --- | --- |
| A | Monolithischer Store |
| B | Kompakter Hot Store + getrennte Metadaten |
| C | Dynamische Objektverwaltung |

### Freigegebener Ansatz

Vorallokierte Hot Values, selektive Mirrors, Timing/Catalog/Override/History separat. 65.536 logische Signale, kein Zwang zur Vollkopie. Value und Timing müssen dieselbe Publikation beschreiben.

### Traceability

ICD-01/03; AR05/24/39/48 · WP1.04

### Abnahme und offene Nachweise

Grenzindex 65535, kohärente Reads, RAM/Cache und Zeitkosten messen; 16 MiB vorläufig, kein festes 64-B-Slot-Versprechen.

<a id="source-page-03"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  03 -->

## IR02 – RT-IPC

Status: bestätigt · Wahl B + Gruppierung aus C

| Variante | Konzept |
| --- | --- |
| A | Ein Record mit allen Metadaten |
| B | Optimierte Record-Klassen |
| C | Generierte Gruppenlayouts |

### Freigegebener Ansatz

FAST32 8 B, EXT64 16 B; TIMED32, GROUP und EVENT bei Bedarf. Compiler wählt nach Consumer-Semantik; Source-/RX-Zeit und Quality nicht erfinden.

### Traceability

ICD-04/06; AR26/39 · WP3.01

### Abnahme und offene Nachweise

Golden Vectors, Versions-/Epochwechsel, Verlust/Reorder, MTU und Wire-Budget. TIMED32-Layout erst nach Review.

D: 48-B-Paketheader, 114 B Wire-Overhead bei IPv4/UDP. 250k FAST32/s in 100-µs-Batches ≈25,12 Mbit/s; TIMED32 bei gleicher Rate ≈57,12 Mbit/s, noch ohne zusätzliche Pakete/Control. 35 % je RT-Richtung regulär, 70 % Bulk. Reale Paketgrößen und Bursts einbeziehen.

<a id="source-page-04"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  04 -->

## IR03 – Echtzeitlatenz

Status: bestätigt · Wahl B

| Variante | Konzept |
| --- | --- |
| A | Einzelpaket pro Signal |
| B | Micro-Batching + priorisierte Queues |
| C | Statische Netzwerkslots |

### Freigegebener Ansatz

Konfigurierbare maximale Batchzeit je Stream, getrennte RT/Bulk-Pfade. 500 µs RX-Ende bis lokaler/Remote-User-Store bleiben; Reglerketten separat.

### Traceability

ICD-03/04/05/06; AR03/26 · WP2.07 / WP3.01

### Abnahme und offene Nachweise

Maximalwert unter kombinierter Last, Queue-/Wire-Zeit und Frameblockierung messen. Budget 50+40+100+130+50+30+100 µs nur Entwurf.

<a id="source-page-05"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  05 -->

## IR04 – CAN-Validierung

Status: bestätigt · Wahl B + C zur Fahrzeugvalidierung

| Variante | Konzept |
| --- | --- |
| A | Nur DLC8 Volllast |
| B | Kombinierte Lastmatrix |
| C | Fahrzeugtrace-Replay |

### Freigegebener Ansatz

Vier native CAN FD 1/4 Mbit/s, DLC8 100 % ohne Drops; kurze Frames, DLC64, Signalanzahl, Gateway/TX, Fehler und aktive User-Workloads gezielt stressen. 8 Mbit/s und SPI separat.

### Traceability

ICD-05/14; AR03/40 · WP5.07 / WP2.06

### Abnahme und offene Nachweise

Externe Referenz, lokale und Remote-Latenz max. 500 µs im vereinbarten Profil, keine stillen Drops; reale Buslast/Frame-Mix dokumentieren.

Lastmatrix: DLC0/8/16/32/64, 10/50/80/100 %, 11/29 Bit, BRS an/aus, RX/TX/Gateway, DBC-Signaldichte, Logging nominal/max, User-Code idle/aktiv/stress, Bus-Off/Retry. Nicht alle Kreuzprodukte erforderlich; Worst-Case-Auswahl dokumentieren.

<a id="source-page-06"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  06 -->

## IR05 – Logging / Pre-Trigger

Status: bestätigt · Wahl B

| Variante | Konzept |
| --- | --- |
| A | RAM-only |
| B | Hybrid RAM/SSD |
| C | SSD-only |

### Freigegebener Ansatz

Hybrid-Puffer früh in P1 evaluieren; RAM-only begrenzter Einstieg. 60 s Pre/Post und Power-off, 32.768 User-Kanäle / 2,048 MSa/s plus Systemreserve bleiben. Keine stille Kürzung.

### Traceability

ICD-08/14; AR08/09/30/48 · WP3.05

### Abnahme und offene Nachweise

60-s-Fenster bei zugelassenem Profil, Segment-Pinning, Schreibstalls, Power-Cut, Wiederherstellung und Pflichtdaten prüfen.

17,478 MB/s Modellwert → 1.048,68 MB für 60 s; 5 s ≈87,39 MB, ohne zusätzliche Pflichtkanäle und abweichenden DLC/Datentypen. RAM-only 512 MiB reicht hierfür nicht; keine stille Reduktion der Prehistory.

<a id="source-page-07"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  07 -->

## IR06 – Application Loader

Status: bestätigt · Wahl B

| Variante | Konzept |
| --- | --- |
| A | Nur statisch |
| B | Gemeinsame ABI, statisch und ladbar |
| C | Nur dynamisch |

### Freigegebener Ansatz

Application Descriptor zuerst; statische Host-/ARM-Referenz, C/C++ und Rust früh parallel. ELF-Loader danach; Advanced HAL bleibt möglich.

### Traceability

ICD-02; AR21/22/23 · WP1.05 / WP2.09–11

### Abnahme und offene Nachweise

ABI-Layout/Targets, FPU, Lifecycle, bounded Unload, fehlerhafte Apps; Rust- und Loader-PoCs vor Target-Freeze.

<a id="source-page-08"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  08 -->

## IR07 – Calibration

Status: bestätigt · Wahl B

| Variante | Konzept |
| --- | --- |
| A | Direkte Einzelwrites |
| B | Snapshots und koordinierte Transaktionen |
| C | Zentraler Remote-Speicher |

### Freigegebener Ansatz

Immutable lokale Snapshots, objektbezogene Revisionen, Dependency-Readset, optionale Edit-Leases; koordinierte Aktivierung und Journal/Reconcile. Alle CAL01–27 Pflicht.

### Traceability

ICD-07; AR14/27/42 · WP3.07

### Abnahme und offene Nachweise

Disjunkte Edits parallel, Konflikte sichtbar, Task-Grenze, Partition/Crash und History; keine bedingungslose verteilte Atomizität.

<a id="source-page-09"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  09 -->

## IR08 – MDF4 Engine

Status: bestätigt · Wahl B

| Variante | Konzept |
| --- | --- |
| A | Library direkt koppeln |
| B | Schlanke Writer-Schnittstelle |
| C | Eigener vollständiger MDF4-Writer |

### Freigegebener Ansatz

MDF4 nativ; 4.2 Startkandidat / 4.3 nach Nachweis. mdflib Kandidat, unabhängiger Reader. Keine universelle Formatabstraktion, kein DLG2/Legacy.

### Traceability

ICD-08; AR30 · WP3.04

### Abnahme und offene Nachweise

32.768×1 Hz und 1.024×2 kHz, Raw CAN, Events, Quality, Checkpoints, Recovery, paralleler Download.

<a id="source-page-10"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  10 -->

## IR09 – Virtual ECU

Status: bestätigt · Wahl B

| Variante | Konzept |
| --- | --- |
| A | Einfacher Mock |
| B | Funktionale Virtual ECU |
| C | SoC-Vollsimulation |

### Freigegebener Ansatz

Drei logische MPUs, vier User-Kerne, gemeinsame Runtime-Contracts, virtuelle Uhr/Bus/Netz. Referenzfahrzeug mit Dynamics, Traction, Thermal, Energy. FMI statt eigener umfassender Modellsprache.

### Traceability

ICD-12; AR32/47 · WP5.03 / WP5.06

### Abnahme und offene Nachweise

Reproduzierbarer Host-Workflow, Fault Injection und Replay. Kein physischer WCET-Nachweis durch SIL.

<a id="source-page-11"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  11 -->

## IR10 – Hardware Bring-up

Status: bestätigt · Wahl B

| Variante | Konzept |
| --- | --- |
| A | P2 sofort anhand Datenblatt |
| B | P1 Bench vor P2-Freeze |
| C | Eigenes SoC-Evalboard |

### Freigegebener Ansatz

Reale SKU/Pinout, AMP, zwei CAN + zwei MAC je RT, PPS/Timer/Debug/Watchdog und Linux-Peripherie gleichzeitig verifizieren. P2 vorbereiten, nicht einfrieren.

### Traceability

ICD-13; AR18/19/36 · WP2.01–04 / WP2.15

### Abnahme und offene Nachweise

G1–G4 plus Pinmux-/Rail-/SI-Freigabe; Fahrzeug-Gate G9 separat.

<a id="source-page-12"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  12 -->

## IR11 – Repository

Status: bestätigt · Wahl C

| Variante | Konzept |
| --- | --- |
| A | Ein unmodularisiertes Monorepo |
| B | Separate Repositories |
| C | Modulares Monorepo |

### Freigegebener Ansatz

Ein VCLP-Repository, unabhängige Build-Targets, explizite Abhängigkeiten und gemeinsame Contracts. CANView vollständig separat.

### Traceability

AR28/33/37; ICD-09/12 · WP5.01

### Abnahme und offene Nachweise

Clean checkout/build, dependency boundaries, gepinnte SDK/Libs und dokumentierte Lizenzen.

Ordner: architecture/, contracts/, core/, platform/, firmware/, services/, sdk/, engineering/, simulation/, hardware/, tests/, projects/, third_party/, ci/. CMake/Cargo, Toolchain-Pinning und modulare Targets als Planung; konkrete GUI-/Build-Library-Auswahl offen.

<a id="source-page-13"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  13 -->

## IR12 – Entwicklungsstrategie

Status: bestätigt · Wahl C

| Variante | Konzept |
| --- | --- |
| A | Hardware First |
| B | Software First |
| C | Software und HW-PoCs parallel |

### Freigegebener Ansatz

Host/Core/SIL/Engineering und kritische Hardware-PoCs früh parallel. Gemeinsame Schnittstellen; Integration bei M04. Multi-ECU erst nach M07.

### Traceability

AR20/32/38; ICD-14 · WP5.03 / WP2.01–04

### Abnahme und offene Nachweise

M01/M02 funktional, M03 real; kein Weiterreichen unbewiesener Timing-Annahmen.

<a id="source-page-14"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  14 -->

## IR13 – Entwicklungsorganisation

Status: bestätigt · Wahl C

| Variante | Konzept |
| --- | --- |
| A | Sequentiell |
| B | Unabhängige parallele Subsysteme |
| C | Workstreams + gemeinsame Gates |

### Freigegebener Ansatz

Fünf Workstreams, 63 geplante WPs, 18 PoCs, M00–M07. Maschinenlesbare WP-Verträge, Abhängigkeiten, Tests und Evidence; agentische Umsetzung mit Review.

### Traceability

AR20/37/38/47; ICD-14 · WP5.01 / WP5.02

### Abnahme und offene Nachweise

Traceability, DAG, funktionale und Target-Abnahme getrennt; kein Pass ohne Nachweis.

WP-Vertrag: ID, Requirements/AR/IR/ICD, Abhängigkeiten, Scope/Out-of-Scope, Deliverables, Acceptance/Test-ID, Evidence und DoD. MIP-001 ist die autoritative Planübersicht; JSON dient der agentischen Ausführung.

<a id="source-page-15"></a>

<!-- IMPLEMENTATION READINESS REVIEW  /  15 -->

## GA-002 · Readiness Delta

IR01–13 unverändert; AR49–56 bestätigt. Keine neuen Hardware- oder Bibliotheksnachweise.

| AR | Readiness / Gate |
| --- | --- |
| AR49 | Host-Contracts/Codegen sofort; Makro-/Rust- und A2L-PoC vor Freeze. |
| AR50 | Registry und Message-State hostseitig; atomare Routing-Aktivierung und reale TX-Latenz G2/G4. |
| AR51 | Host-Funktionen und Fallback-Tests sofort; Echtzeitkosten über G4. |
| AR52 | Deterministische SIL-Regression; physischer Fan-out und Timing G3/G5. |
| AR53 | Host-Compare und Provisioning-Verträge; Target-Recovery G8. |
| AR54 | Session-/Index-/Transferlogik hostseitig; Storage/Power-Cut G5/G8. |
| AR55 | Host-MDF4 und Multicast-PoC; reale Funkverluste/G7 gesondert. |
| AR56 | Template-Schema und UI gegen Virtual ECU; Admission und Bindings integrieren. |

Auditumfang: zwei sichtbare Branches, Dokumentation und ausgewählte Quellcode-/Testdateien. Keine Testausführung. Die bestehende Freigabe zur parallelen Entwicklung bleibt bestehen.

## Approved supplement · 2026-12-09

IR01–05 acceptance includes resource admission of the approved runtime/publication and independent system logging reservations. Physical G2 and IR05 gates remain in force. See [approval and traceability](../verification/architecture-approval-2026-12-09.md).

<a id="structured-calibration-requirements"></a>

## Ergänzende Abnahmeanforderungen · Strukturierte Calibration

IR07 und CAL01–27 gelten unverändert. Der
[freigegebene Vier-Pfad-Nachtrag](../verification/DR-native-structured-calibration.md)
ergänzt folgende prüfbare Anforderungen. Host, physisches ARM/AMP, WCET
und Storage-Durability sind getrennte Evidenzen. Technische Defaults,
der SDK-Minor-Anhang und daraus abgeleitete Testwerte bleiben im
angegebenen Freigabestatus. Die gleichnamigen maschinenlesbaren Tests
stehen in den referenzierten Work-Package-Manifesten.

| Anforderung | Bezug | Ergebnis und Acceptance-IDs |
| --- | --- | --- |
| SC-A1 | CAL02/07–09/13/15/18, ICD-01/02 | Typisierte Bindings und generationstreue Berechtigungen. Unabhängig gebaute C/C++/Rust-Apps und geprüfter ABI-Präfix. SC-A01, SC-A02, SC-A03 |
| SC-A2 | CAL07–09/13/15, ICD-02/03/14 | Begrenzter lokaler Lookup und numerische Orakel einschließlich Randfällen. Kein Vollcopy/IPC/Heap im zyklischen Pfad. SC-A04, SC-A05, SC-A06 |
| SC-A3 | CAL09/13, ICD-02/03/14 | Eine immutable Gruppenrevision pro Release; alte Bank bleibt gültig. Host-Stress, ARM/AMP und Worst-Case-Kosten separat. SC-A07, SC-A08, SC-A09 |
| SC-B1 | CAL05/06/11/13–15/19, ICD-06/07/09 | Volltransfer und Wiederaufnahme, Hash/Schema/Ressourcen, atomare Aktivierung, tatsächlicher Zeitpunkt, Rollback und Epoch-/Boot-Prüfung. SC-B01, SC-B02, SC-B03, SC-B04, SC-B05 |
| SC-C1 | CAL02–08/13/15, ICD-07/12 | Begrenzte Zell-/Regions-/Achsenänderung, Konflikte, autorisierte Wiederholung, Undo/Redo und Freeze. SC-C01, SC-C02, SC-C03, SC-C04 |
| SC-D1 | CAL10/12/14, ICD-08/14 | Start, Rotation, dauerhafte Referenzen und lückenbewusste historische Rekonstruktion auch ohne Signalpublikation. SC-D01, SC-D02, SC-D03 |
| SC-D2 | CAL01/09/10/16, ICD-02/07/08/12 | Reales Lookup, Instanzidentität, Active Cell und unabhängig admittierte Abos; unabhängige DAQ/MDF-Parität. SC-D04, SC-D05, SC-D06, SC-D07, SC-D08, SC-D09 |
| SC-E1 | CAL01–27, ICD-06/07/08/12/14 | Verbundener Virtual-ECU-Nachweis und separate physische Abnahme. SC-E01, SC-E02, SC-E03, SC-E04 |

Die vollständigen Stimuli, Ergebnisse und vorausgesetzten Schnittstellen
folgen der [Umsetzungsreihenfolge](VCLP_MIP_Rev1.1.md#structured-calibration-plan).
