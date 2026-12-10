TECHNISCHE ARCHITEKTURBASELINE

# Motorsport Vehicle
Compute & Logging Platform

Triple-MPU-Architektur • Echtzeit-Compute • Measurement & Calibration • synchronisierte Datenerfassung

Dokument-ID VCLP-ARCH-001   |   Revision 1.6   |   06. Dezember 2026

### Zweck und Geltungsbereich

Konsolidierte Architektur nach AR01–AR56, GA-001/002 und IR01–IR13. Rev. 1.6 integriert das Repository-Audit. ICD-001 Rev. 0.5 enthält Schnittstellenentwürfe; IRR-001 und MIP-001 Rev. 1.1 steuern Nachweise. Keine bereits nachgewiesene Hardwareleistung.

| Schlüsselanforderung | Baseline |
| --- | --- |
| Echtzeit-Compute | 4 dedizierte Cortex-A7-User-Code-Kerne; 2 Systemkerne |
| CAN FD | 4 native Kanäle; 4 zusätzliche SPI-Kanäle optional |
| Logging | 32.768 User-Loggingkanäle; 1.024 × 2 kHz; Pflichtsatz zusätzlich |
| Massenspeicher | 64/128 GB Einstieg; 512 GB maximaler Ausbau |
| Engineering | Frei programmierbare und frei bedatbare ECU; Standards nach Eignung intern oder als Schnittstelle nutzen. |
| Hardware | P1 SBCs / Kabel; P2 3 austauschbare Module auf Mainboard |

### Statuskonvention

F = freigegebene Architektur / Anforderung; Z = Entwicklungsziel bzw. vorläufiger Auslegungswert; O = offen / technisch nachzuweisen; X = ausdrücklich außerhalb des initialen Umfangs. F bedeutet nicht, dass die Realisierung bereits verifiziert wurde.

### Inhaltsübersicht

02 Scope · 03 Requirements · 04 Hardware · 05 Netzwerk · 06 CAN · 07 Zeit · 08 AMP/Runtime · 09 Datenmodell/Deployment · 10 MDF4 · 11 Bandbreite · 12 RAM/SSD · 13 Measurement & Calibration · 14 Transaktionen · 15 Tools · 16 Linux/Sensorik/Funk · 17 Betrieb/Elektrik · 18 Entscheidungsmatrix · 19 Validierung · 20 Quellen · 21–29 AR21–38 · 30 Standards · 31 Gates · 32–34 GAP-Contracts · 35–36 AR39–48 · 37–39 Detailentscheidungen AR39–42. 40–42 IR01–13 und Implementierung. · 43–46 GA-002 / AR49–56.

<a id="source-page-02"></a>

<!-- ARCHITEKTURBASELINE  /  02 -->

## Scope, Historie und Positionierung

### Ausgangssystem und bewusster Neuaufbau

Vor der Neuarchitektur basierte der Logger auf Raspberry Pi 5 (8 GB) + STM32G474. Drei SPI-Pfade (SPI0_CONTROL, SPI1_DATA, SPI2_SERVICE) trennten Steuerung, Daten und Service. CAN-Rohdaten wurden gebündelt übertragen; DBC-Dekodierung, Routing und Logging lagen überwiegend auf dem Host. Der neue Ansatz verschiebt die zeitkritische Dekodierung und Applikationsausführung auf dedizierte RT-MPUs; Linux bleibt zentrale Engineering-, Logging- und Multimediaebene.

| Alternative | Entscheidungsgrund |
| --- | --- |
| Pi 5 / CM5 + STM32 | Bestehender Stand; MCU-Rechenleistung und SPI-Hostpfad begrenzen skalierbaren RT-User-Code. |
| Günstige MPU/SoM (u. a. T536, RV1126B) | Interessantes Preis-/Leistungsverhältnis; Verfügbarkeit, SDK, RAM und deterministische I/O nicht ausreichend attraktiv oder belegt. |
| Ein RK3506 + großer Linux-MPU | Günstig, aber zu wenig unabhängige User-Code-Ressourcen bei 4 CAN FD. |
| 2 × RK3506B + RK3576 (F) | Vier dedizierte User-Kerne, 4 native CAN FD, leistungsfähiger Linux-/Vision-Pfad, getrennte Fehlerdomänen. Mehraufwand für IPC, Zeit und Deployment bewusst akzeptiert. |

### Marktpositionierung

Referenzfamilien: Marelli HDL/VCU-320/VCU-480/VEC, McLaren TAG-320/TAG-510/VCU-500, Bosch C70/C80/MS und MoTeC L-Serie. Abgeleitet werden Multi-Rate-Logging, frei konfigurierte Messgrößen, Codeload, Datenstandsverwaltung, Echtzeit-Tasks, Trigger, Diagnose und robuste Kommunikation. Die bisherigen Vergleichszahlen sind keine verifizierten Abnahmekriterien; nominelle DMIPS/CoreMark und TOPS sind keine Garantie für WCET oder Gleichwertigkeit mit Renn-ECUs.

Historische Vergleichsorientierung (nicht erneut datenblattvalidiert): VCU-320/480 wurden mit 32 GB / 1.024 Kanälen / bis 2 kHz eingeordnet, McLaren VCU-500 mit 4 GB / 2.000 Kanälen, Bosch C80 mit 20 GB / 1.500 Kanälen / bis 1 kHz. Die neue Plattform zielt auf wesentlich mehr Speicherkapazität und gleichzeitig loggbare Signale, aber bewusst weniger integrierte I/O. Die frühere Modul-Kostenschätzung lag bei ca. 150 € für alle drei SoMs; kein aktueller Bestellpreis oder vollständige BOM.

### Abgrenzung

Initial: Compute, Logging, Measurement, Calibration, Sensorfusion, Kamera, Funk und Engineering-Toolchain. Keine integrierten Analog-/Digital-I/O, PWM, High-/Low-Side-Treiber oder H-Brücken; externe Sensor- und Aktuatormodule über CAN FD. LIN, SENT, FlexRay, RS232/485 und universelle externe USB-Ports sind nicht Bestandteil der initialen Produktanforderungen. Interne USB-/Debug-Verbindungen bleiben möglich. Integrierte I/O können später auf separaten Modulen folgen. Keine Behauptung einer Safety-Zertifizierung oder Freigabe zur alleinigen sicherheitskritischen Fahrzeugsteuerung.

<a id="source-page-03"></a>

<!-- ARCHITEKTURBASELINE  /  03 -->

## Systemanforderungen

Anforderungsregister • F = freigegeben, Z = Ziel, O = offen

| ID | Anforderung | Status |
| --- | --- | --- |
| SYS01 | 2 × RK3506B + 1 × RK3576; RT unabhängig von Linux | F |
| RT01 | 4 dedizierte A7-User-Kerne; keine Nutzung durch Systemdienste | F |
| RT02 | CAN RX → dekodiertes Signal im User-Code ≤ 500 µs, auch cross-node; 4 Busse bei 100 % @ 1/4 Mbit/s, BRS, DLC8 | F |
| RT03 | Zyklische, ereignis-, triggergesteuerte und Background-Tasks; 100 µs schnellster lokaler Zyklus als Ziel | F/Z |
| COM01 | 4 native CAN FD, optional 4 SPI-CAN FD; hohe FD-Bitraten bis 8 Mbit/s als Ziel | F/Z |
| COM02 | Zwei 100M Full-Duplex je RT; dedizierter RT-Link + Logging; 1G externer Download | F |
| LOG01 | 32.768 User-Signale bei 1 Hz; 1.024 × 2 kHz; Mischprofile; Systemreserve zusätzlich. | F |
| LOG02 | Bis 2,048 MSa/s als abgeleitete Auslegungsgrenze; vollständige Roh-CAN-Erfassung in zugelassenen Profilen | F/Z |
| LOG03 | 60 s Pre-Trigger, 60 s Post-Trigger und 60 s Power-Off-Logging | F |
| LOG04 | 100 µs Logging-Timestamp-Auflösung; feinere interne Clock; kein UTC-Zwang | F |
| LOG05 | 64/128 GB Start, 512 GB maximale Kapazität; Download parallel zum Logging | F |
| CAL01–27 | Vollständiges natives Measurement/Calibration-System inkl. XCP/A2L; Details Kap. 13–14 | F |
| TIME01 | GNSS bevorzugt, batteriegepufferte RTC, PPS/PTP, RT-Master-Failover; ohne GNSS synchron | F |
| MEDIA01 | 2 Kameras, 2 Mikrofone, Lautsprecher; 1080p60 je Kamera, Vision-Ziele Kap. 16 | F/Z |
| NAV01 | GNSS ≥20 Hz, RTK-Option, 6-DOF IMU, Speed-/Slip-Fusion | F/Z |
| PWR01 | Perspektivisch 8–60 V Versorgung; interne Batterie für 60 s Weiterbetrieb | F |
| HW01 | P1 SBC-Aufbau; P2 drei individuelle Carrier auf Mainboard; RT-Module austauschbar | F |

RT02 definiert Ende der vollständigen CAN-Frame-Rezeption bis zur Verfügbarkeit des dekodierten Signals. Eine spätere User-Task-Ausführung, Aktuatorreaktion oder TX-Deadline ist separat zu spezifizieren. 8 Mbit/s und zusätzliche Kanäle erhalten erst nach Messung eine garantierte Lastgrenze.

<a id="source-page-04"></a>

<!-- ARCHITEKTURBASELINE  /  04 -->

## Hardwarearchitektur und Modulkonzept

| Komponente | Funktion / Ressourcen |
| --- | --- |
| RT A / RT B | Je Luckfox Core3506 (RK3506B), 3 × Cortex-A7 + Cortex-M0, 512 MB DDR3L, 2 × 100M RMII; bevorzugt Variante mit 8 GB eMMC. [1] |
| Linux-Modul | Luckfox Core3576, RK3576, 4 × Cortex-A72 + 4 × Cortex-A53, mindestens 4 GB RAM, 6 TOPS NPU, VPU/ISP/RGA, 2 × Gigabit Ethernet. [2] |
| Mainboard | Versorgung, Backup-Batterie, RTC, GNSS/PPS-Verteilung, Switch, Modulstecker, externe CAN-/ETH-Anschlüsse, Reset/Flash/Debug. |
| RT-Carrier ×2 | Identisch: SoM, PHYs, native CAN-Transceiver, optional SPI-CAN footprints, lokale Boot-/Debug-/Versorgungskomponenten; Zuordnung physisch festzulegen. |
| Linux-Carrier | SoM, NVMe, Kameras, Funk, Audio, PHYs; Schnittstellen zum Mainboard. |
| P1 | Entwicklungsboards/SBCs, Kabel, Adapter und einfache mechanische Fixierung; Bench-Aufbau, keine Fahrzeugqualifikation. |
| P2 | Drei separate Carrier, gemeinsames Mainboard/Backplane, definierter Interface-Contract; Austauschbarkeit der RT-Module. |
| P3 | Optionale Integration und Produktqualifikation, nicht Voraussetzung für P2. |

### Logische Topologie

| RT-Modul A | Mainboard / Infrastruktur | RT-Modul B |
| --- | --- | --- |
| 2 native CAN FD / A7: System + User 1/2 | RT-Link: direkt 100M FD / PPS/SYNC, RTC, GNSS, Power | 2 native CAN FD / A7: System + User 3/4 |
| ETH1: 100M | 5-Port-Switch: 2 × 100M + 1G Uplink / 2 Erweiterungsports | ETH1: 100M |
| Option: 2 SPI-CAN FD | RK3576: Linux, NVMe, Kameras, Funk / separater externer 1G-Port | Option: 2 SPI-CAN FD |

### Pinmux und Modulrisiken

AR18: vor PCB-Freeze vollständige Pin-/Peripheral-Matrix einschließlich RMII-Referenztakt, MDIO, PHY-Reset, CAN TX/RX, SPI, DMA/IRQ, PPS Capture/Output, RTC, GNSS UART, IMU, Boot-Straps, Flash, Debug, Power und Reset. Hersteller-Pinout gegen Schaltplan prüfen; gleichzeitige Ausbindung ist nicht aus der Anzahl der Controller ableitbar. Das Core3506 ist laut Hersteller für −20 bis +60 °C spezifiziert [1]; ein höheres Fahrzeugtemperaturziel benötigt geeignete Variante oder thermische Qualifikation.

<a id="source-page-05"></a>

<!-- ARCHITEKTURBASELINE  /  05 -->

## Netzwerk und Kommunikationsdomänen

AD-001 / AR02 • Topologie eingefroren

| Port | Verbindung | Budget |
| --- | --- | --- |
| RT A ETH0 ↔ RT B ETH0 | Dediziertes direktes Full-Duplex-Ethernet | 100 Mbit/s; regulär ≤35 % je Richtung |
| RT A ETH1 | Interner Switch, Port 1 | 100 Mbit/s; regulär ≤70 % |
| RT B ETH1 | Interner Switch, Port 2 | 100 Mbit/s; regulär ≤70 % |
| RK3576 ETH0 | Interner Switch, Port 3 | 1 Gbit/s; bis 140 Mbit/s RT ingress im Regelbudget |
| RK3576 ETH1 | Externer Service-/Downloadport | 1 Gbit/s Link; Nutzdatenrate nachweisen |
| Switch Ports 4/5 | Optionale interne Erweiterungsmodule | 2 freie Ports |

### Trennung und Betrieb

RT-Link transportiert ausschließlich zeitkritische Signalreplikation, Synchronisation und zugehörige Control-Metadaten. Logging/Measurement/Calibration/Deployment laufen über die zweite Domäne. Der externe Port dient Download, Engineering und ggf. Servicezugriff; kein ungefiltertes Bridging in die RT-Domäne. Der Linux-Uplink ist nicht Voraussetzung für RT-RT-Kommunikation. Ein 5-Port-Switch-IC ist vorgesehen, konkrete PHY-/Switch-Auswahl offen.

### Transportmodell und Prioritäten

Binäre, versionsgebundene UDP-Datagramme für sequenzierte RT-/Logging-Datenblöcke; zuverlässiger separater Control-Kanal für Konfiguration, Calibration, Codeload und Wiederholung zulässiger historischer Daten. Pakete enthalten Schema-/Stream-ID, Source, Sequenz, Zeitbezug und Quality. Kein blockierender Request im User-Code. Gap-Erkennung, Buffer-Backpressure und Verlustzähler. Konkrete Entwurfsformate: ICD-03/04.

### Warum kein direktes Ethernet-Dreieck ohne Switch?

Die zwei RT-Ethernet-Ports sind bereits durch direkten RT-Link und Logging belegt. Ein Switch hält beide RT-Logging-Pfade bei 100M und bündelt sie auf einen Gigabit-Port; der zweite RK3576-Port bleibt exklusiv extern. Zusätzliche RT-Module können später über freie Switchports angebunden werden, ohne den direkten RT-Link umzubauen.

35/70 % sind gewählte Auslegungsbudgets, keine bewiesenen Latenzgrenzen. Overhead hängt von Paketgröße, VLAN, Protokoll und Interframe Gap ab. Kurze Pakete im RT-Pfad erfordern explizite Wire-Rate-Bilanz.

```mermaid
flowchart TB
    A["RK3506 A: 2 native CAN FD, 2 User-Kerne"] <-->|"ETH0 - ETH0 / 100M"| B["RK3506 B: 2 native CAN FD, 2 User-Kerne"]
    A ---|"ETH1 / 100M"| SW["Interner 5-Port-Switch: 2 freie Ports"]
    B ---|"ETH1 / 100M"| SW
    SW ---|"1G Uplink"| L["RK3576 Linux: ETH0 intern / ETH1 extern"]
    L --- NV["NVMe / Media: 64-512 GB"]
    L --- S["Serviceport: 1G extern"]
```

RT-Link unabhängig von Linux; Logging und Service getrennt.

<a id="source-page-06"></a>

<!-- ARCHITEKTURBASELINE  /  06 -->

## CAN FD, Treiber und Latenz

AR03 • optimierter Treiber auf Rockchip-HAL

### Baseline und optionale Erweiterung

Je RK3506 zwei native Controller, je Bus zunächst 1 Mbit/s Arbitration und 4 Mbit/s Datenphase mit BRS. 8 Mbit/s als Ausbauziel; tatsächliche Takt-/Timing-Konfiguration, Transceiver, Leitungsqualität und Pinmux sind nachzuweisen. Vier zusätzliche SPI-CAN-FD-Controller (z. B. MCP2518FD als Kandidat) optional, nicht Voraussetzung. Sie dürfen die vier dedizierten User-Kerne nicht beanspruchen; die zulässige Last kann eingeschränkt werden.

| Datenpfad | Design |
| --- | --- |
| RX | ISR/IRQ → FIFO drain → vorallokierter RX-Ring → DBC-decode → Signal Store / Publish → User-API |
| TX | Zeitgesteuerte/ereignisgesteuerte TX-Requests, priorisierte Mailbox-/Queue-Verwaltung, keine blockierenden User-Aufrufe; Bus-Arbitration separat betrachten. |
| Rohdaten | Alle akzeptierten Frames mit Bus-ID, ID, DLC/Flags, Timestamp, Payload und Sequenz; Drops / Fehler / Bus-Off sichtbar. |
| DBC | Konfigurationscompiler erzeugt Lookup und Decode-Routinen: Skalierung, Offset, Endian, signedness, multiplexing; unbekannte Frames bleiben roh loggbar. |
| Treiberreview | Frühere SDK-Inspektion: FIFO-Leseumfang, RX-ISR nur ein Frame, FD-Erkennung über Länge, Bitrate/BRS, Fehler-ISR-Ausgaben, fehlende Timestamp-Weitergabe. Im gewählten Commit erneut prüfen. |
| Fehler | Bus-off Recovery gemäß konfigurierter Policy, Error Counters, stale/invalid Signale; kein stilles Verwerfen. |

### 500-µs-Zielbudget (vorläufig)

| Abschnitt | Budget |
| --- | --- |
| CAN ISR/FIFO + DBC Decode | 90 µs (50 + 40) |
| Micro-Batching | 100 µs |
| TX Queue + Wire-Time | 130 µs |
| Remote RX + Decode | 50 µs |
| Shared Memory → User-Store | 30 µs |
| Restreserve | 100 µs |
| Summe | 500 µs |

Budget ist nicht gemessen; Timer-Messpunkte an RX-Ende und Publish. 100k Frames/s Gesamtsystem (DLC8, 8 Mbit/s) ist eine Planungsannahme, nicht mathematisch bestätigter Worst Case. Kürzere DLC, 29-bit IDs, Stuffing, DLC64, klassische Frames, Fehlerframes und Bursts gesondert untersuchen. 32 Byte/Frame gilt nur für kompakte kurze Frames; bei DLC64 steigt Record-Größe.

<a id="source-page-07"></a>

<!-- ARCHITEKTURBASELINE  /  07 -->

## Zeitbasis, GNSS, RTC und Failover

AR04 • Redundante Masterfähigkeit beschlossen

Alle Zeitstempel werden auf eine monotone Systemzeit abgebildet. Absolute Zeit (UTC/TAI-Referenz und deren Qualität) ist separat; ein GNSS-Ausfall darf RT, Logging oder zeitliche Korrelation nicht verhindern. Beide RT-MPUs sind masterfähig; jeweils nur ein aktiver Master pro intakter Zeitdomäne. Linux ist Client und keine Voraussetzung für RT-Zeitführung.

| Baustein | Funktion |
| --- | --- |
| GNSS | Bevorzugte absolute Referenz, PPS-Flanke und zugehörige Zeitnachricht; GNSS-Fix-/Zeitvalidität prüfen; gültige Referenz rekalibriert RTC. |
| RTC | Unabhängig zugänglich und batteriegepuffert; Kaltstart ohne GNSS; Drift/Validity speichern. Versorgung auch nach Ende des 60-s-Backups; kein Zwang zur gültigen absoluten Uhrzeit. |
| PPS / SYNC | Hardware-Capture an allen MPUs; Flanke + Epoch-Information koppeln. Optional Master-generiertes SYNC-Signal bei GNSS-Ausfall; nur ein Treiber aktiv, sichere Umschaltung. |
| PTP | Relative Offset-/Frequenzkorrektur und Zeittransfer; direkter RT-Link sowie Logging-Domäne zum Linux-Client. PHC und lokale Scheduler-Timer korrelieren. [5] |
| Holdover | Master nutzt lokale Clock und zuletzt geschätzte Frequenzkorrektur. B folgt A und hält Zustand bereit; kein Reset der monotonen Zeit. |
| Failover | A-Ausfall → B übernimmt; A startet als Client, übernimmt Zeit/Epoch, bleibt Standby; kein erzwungenes Failback. |
| Split Brain | Priorität, Heartbeat, Epoch/Fencing, Linkpartition-Erkennung, Beobachtung über zweiten Pfad. Bei Partition Zeitqualität herabsetzen; keine unbegründete globale Synchronitätsgarantie. |

### Zeitgenauigkeit und Nachweis

F: Logging-Auflösung 100 µs. Z: relative Abweichung im Normalbetrieb ≤10 µs, interne Timerauflösung feiner; Failover-Zeit, Holdover-Fehler und maximaler Re-Sync-Slew offen. 20 ppm ergeben 20 µs/s pro Oszillator bzw. bis 40 µs/s relativen Fehler zweier Oszillatoren. Hardware-Capture, PTP-Hardwaretimestamps pro MAC, PTP-Rollen über beide Netze und Switch-Asymmetrie müssen gemessen werden. PTP allein garantiert keine Genauigkeit.

Zeitdatensatz: monotone Zeit, Referenz-Epoch, optional absolute Uhrzeit, Quelle (GNSS/RTC/Holdover), Unsicherheit/Qualität, Master-ID und Master-Wechsel. Keine rückwärts laufenden Logger-Timestamps; GNSS-Rückkehr über Mapping/Slew, nicht UTC-Sprung der Scheduler-Clock. Zeitereignisse werden in der MDF4-Session gespeichert.

<a id="source-page-08"></a>

<!-- ARCHITEKTURBASELINE  /  08 -->

## AMP, RTOS und User-Code-Runtime

AR06 • je RT-MPU drei unabhängige A7-RTOS-Instanzen

| Variante | Abwägung |
| --- | --- |
| SMP | Ein Kernel, einfache Shared-Memory-Nutzung; globale Locks, Scheduling-/IRQ-Interferenz und eingeschränkte Fehlerisolation. |
| AMP mit RTOS (F) | Separate Kernel/Scheduler, statische Peripherie- und Speicherzuordnung; höherer Boot-/IPC-Aufwand. RT-Thread bevorzugt. |
| AMP mit eigener Minimalruntime | Potenziell niedrigerer Overhead, aber hoher Entwicklungs-/Validierungsaufwand; spätere Optimierung. |
| FreeRTOS / Zephyr / Bare Metal | Alternativen bei BSP-Lücken; höherer Portierungsaufwand. Linux PREEMPT_RT nicht primärer RT-Pfad. |

| Kern je RT-MPU | Zuständigkeit |
| --- | --- |
| A7 Core 0 | System: CAN/DBC, beide Ethernet-MACs, Zeit, Signal-Store-Publish, Logging, Diagnostics, Control. |
| A7 Core 1 und 2 | Exklusiv User-Applikationen und deren schlanke Runtime; keine regulären Systemdienste/Peripherie-IRQs. |
| Cortex-M0 | Optionale Watchdog-/Supervisor-/Power-Funktion; HAL/Bare Metal, keine Voraussetzung für A7-User-Code. |

RT-Thread auf allen drei A7 ist Ziel. Firefly dokumentiert drei RTOS-A7 für RK3506, Luckfox dokumentiert standardmäßig gemischtes Linux/RTOS [3–4]. Boot ohne Linux auf genau dem gewählten B-Modul, getrennte Images/Linkerbereiche, Interrupt-Routing und Reset-Granularität müssen in P1 bewiesen werden. AMP ist keine vollständige Isolation: DDR, L2/Interconnect, DMA und Clock/Power bleiben gemeinsam. Cache-Kohärenz und MMU-/MPU-Zugriffsschutz müssen konkret verifiziert werden.

### Task- und Application-Contract

Statisch eingebundene und separat ladbare Applikationen sind Pflicht (AR21). C/C++ und Rust als Integrationsziel über versionierte C-ABI; VS Code als Default. Externe Modellgeneratoren/FMI später; kein eigener Blockeditor. Linux zusätzlich Python nach Bedarf. Fixed-Priority-Scheduler mit statischen Cores und optionalen Phasen. Cyclic (100 µs als Ziel), Event, Trigger, Background, Init, Shutdown. Task-Snapshot und Publish am Ende, WCET/Overrun-Überwachung. Standard-SDK und Advanced-HAL/Firmware-Zugriff; direkte Hardwareeingriffe können Garantien aufheben.

<a id="source-page-09"></a>

<!-- ARCHITEKTURBASELINE  /  09 -->

## Distributed Signal Layer und Deployment

AR05 + AR07 • globale Adressierung, lokale Ausführung

### Signalmodell

Ein gemeinsames logisches Datenmodell mit genau einer kanonischen Definition je Signal ist Pflicht (AR24). Globale stabile IDs, Typ, Einheit, Scaling, Source/Owner, Rate, Quality/Age, Timestamp, Gültigkeit und Schema-Version. Ein eindeutiger Writer je Signal; lokale Spiegel sind keine zusätzlichen Definitionen. DBC, A2L, Loggingtable, SDK und Telemetrie referenzieren dieselbe Identität. 65.536 × 64 Byte = 4 MiB pro vollständigem Store; Metadaten, Snapshots, Parameterkatalog separat. Standards + Extensions als gewähltes Modell, konkrete Abbildung im ICD-01.

| Element | Verhalten |
| --- | --- |
| Intra-SoC IPC | Shared RAM, vorallokierte SPSC-Ringe/Mailboxes, atomare Publish-/Snapshot-Mechanismen. Cache-Maintenance, Barriers und MMU-Mapping explizit prüfen. |
| Cross-SoC IPC | Selektive Replikation anhand deklarierter Subscriptions; gebündelte Updates, Sequenz, Source-Timestamp, Quality, Version. RT-Verbraucher lesen ausschließlich lokal. |
| Data freshness | Age, stale, invalid, never-received, gap und source-restart sichtbar; kein stilles Ersetzen alter Werte durch gültige Null. |
| Linux Measurement | Gemeinsame Erfassung für MDF4, SysAdmin, SysInspect und XCP; zusätzliche Subscriptions werden Ressourcenprüfung unterzogen. |
| Consistency | Je Task definierte Eingangs-Snapshot-Semantik; Cross-node Snapshot nicht automatisch zeitgleich. Kohärente Gruppen explizit spezifizieren. |

### Ressourcenmanager – B als Einstieg, C als Ziel

P1: manuelle Core-/MPU-Zuordnung, automatische Zulässigkeitsprüfung. Final: Optimierungsassistent erstellt zulässige Alternativen, schlägt Verschieben ganzer Tasks vor (z. B. EKF zur CAN-Quelle) und quantifiziert Auswirkungen auf CPU, WCET, RAM, Transfer, Latenz und Reserve. Kein automatisches Live-Migrieren während Fahrt; Benutzer bestätigt neuen Deployment-Plan.

Modell: gerichteter Task-/Signalgraph mit Datenrate, Deadline, Core-Affinität, Producer-/Consumer-Beziehung und Ressourcenbedarf. Harte Constraints (4 User-Kerne, Deadline, verfügbare RAM/IO) vor Optimierungszielen (Transfer minimieren, Last ausgleichen, Reserve maximieren). Zyklische Abhängigkeiten und inkompatible Raten erkennen. Build-/Deployment-Artefakt enthält Signal-/Parameter-Schema, IPC-Subscriptions, Schedule, Loggingtable, Versionsmanifest und Ressourcenbilanz. Reject statt stiller Überbuchung.

```mermaid
flowchart TB
    S["RT A/B Systemkern: CAN Decode / Publish"] --- V["Lokaler Signal Store: stabile IDs / Quality / Zeit"]
    V --- U["2 User-Kerne je RT: Snapshot / Task / Publish"]
    V --- C["Capture / IPC: Subscriptions / Blöcke"]
    C --- M["MDF4: Logging / Replay"]
    C --- E["SysAdmin / SysInspect: Measurement / Telemetrie"]
    C --- X["XCP / A2L: Calibration / DAQ"]
```

<a id="source-page-10"></a>

<!-- ARCHITEKTURBASELINE  /  10 -->

## Logging-Engine und MDF4

AR08 • vollständige Session-Rekonstruktion als Kernfunktion

| Modus | Semantik |
| --- | --- |
| Periodic | 1–2.000 Hz, pro Kanal konfigurierbar; Zeitbasis und sample/hold bzw. Source-Update eindeutig. |
| On Change | Bei Änderung; optional Rate-Limit, Max-Interval/Heartbeat, Quality-Änderung erfassen. |
| On Delta | Absolute/relative Schwelle, Hysterese, Max-Interval, Rate-Limit. |
| On Event / Conditional | Frame-/Systemereignis bzw. Bedingung; Edge/Level, Triggergruppe, Re-Trigger-Regel festlegen. |
| Burst | Temporär erhöhte Rate; vorallokierte Ressourcen, Pre-/Post-Trigger. |
| Raw Stream | CAN-Rohdaten, Audio, Video; unabhängig von Signalraten. |
| Multi-Rate | Storage-, Telemetrie- und Measurement-Raten unabhängig; möglichst gemeinsame Capture-Blöcke. |

### Logisches Session-Record-Schema

| Record-Klasse | Inhalt |
| --- | --- |
| Session / Manifest | Session-ID, Fahrzeug, Zeitmapping, SW-/FW-Hashes, Catalog-/DBC-/Loggingtable-Versionen, Deployment und Initial Dataset. |
| Signal / CAN | Zeitbasierte Blöcke, native Typen, Quality/Age, Source, Sequenz, Roh-CAN inkl. Flags/Fehler. |
| Calibration | Initialer Parametersatz, Änderungen alt/neu, Transaction-ID, tatsächliche Aktivierungszeit je MPU, Dataset-Switch, Commit/Rollback, Bookmarks. |
| System / Time | Boot/Reset, Dropped Data, Buffer, Error, Watchdog, Masterwechsel, GNSS/RTC-Status, Zeitunsicherheit. |
| Media / Marker | Synchronisierte Video-/Audio-Referenzen mit Zeitmapping, Index, User-/Lap-/Trigger-Marker. |
| Recovery | Segmentierte MDF4-Dateien, Integritäts-/Commit-Metadaten, Sequenzen und Recovery-Index; Abbruch und Lücken explizit. |

MDF4 ist ab P1 natives Messdatenformat (4.2 als Startkandidat, 4.3 bei nachgewiesener Writer-/Reader-Unterstützung). DLG2 entfällt; kein Legacy-Reader oder Altprojekt-Import vorgesehen. CAN BLF/ASC-Export. Vollständige Session-Semantik inkl. Calibration-/Manifest-/Zeitereignissen erhalten, standardkonforme Gruppen, Events, Attachments und bei Bedarf Sidecars. Pre-Trigger-Checkpoint am Segmentbeginn. Algorithm Replay benötigt zusätzlich relevante Inputs, Initialzustand und ggf. Ereignisreihenfolge.

<a id="source-page-11"></a>

<!-- ARCHITEKTURBASELINE  /  11 -->

## Datenrate und Kommunikationsbudgets

Rechenbasis: dezimale MB/s, 10 % pauschaler Wire-Overhead; Modellwerte ohne zusätzliche Pflichtkanäle, keine Benchmarks (präziser Paketentwurf: ICD-04).

| Profil | Samples/s | 5 B/Sample |
| --- | --- | --- |
| 32.768 × 1 Hz | 32.768 | 0,164 MB/s |
| 32.768 × 10 Hz | 327.680 | 1,638 MB/s |
| 16.384 × 100 Hz | 1.638.400 | 8,192 MB/s |
| 1.024 × 2 kHz | 2.048.000 | 10,240 MB/s |
| Max. 2-kHz-Profil bei 4 / 8 B | 2.048.000 | 8,192 / 16,384 MB/s |

User-Mischprofile: N ≤ 32.768, Σ(nᵢ × fᵢ) ≤ 2.048.000 Samples/s; Pflichtsatz und Eventreserve zusätzlich. Typ-/Record-Größe, Eventrate, Lokalisierung, CPU und Netzbudget begrenzen. 5 B/Sample setzt 32-bit Werte und amortisierte Metadaten voraus; größere Typen, Quality und unregelmäßige Events gesondert budgetieren.

| RT → Linux (je RT, gleich verteilt) | Payload | Wire-Last |
| --- | --- | --- |
| CAN, 50k Frames/s × 32 B | 1,60 MB/s | 14,08 Mbit/s |
| Logging 1,024 MSa/s × 5 B | 5,12 MB/s | 45,06 Mbit/s |
| Modell ohne Pflichtsatz | 6,72 MB/s | 59,14 % von 100M |
| Gesamt, 8 B/Sample | 9,792 MB/s | 86,17 % |
| Alle 1.024 schnellen Kanäle auf einer RT, 5 B | 11,84 MB/s | 104,19 % |
| 32.768 × 1 Hz, gleich verteilt + CAN | 1,682 MB/s | 14,80 % |

Bei 70 % Wire-Budget und 5 B/Sample bleiben pro RT nach 1,6 MB/s CAN rund 6,35 MB/s für Signalwerte, ca. 635 schnelle Kanäle. Der Ressourcenmanager prüft die tatsächliche Verteilung. Linux-lokal erzeugte Signale verbrauchen kein RT-Logging-Link-Budget. Beide RT-Links zusammen belegen höchstens 140 Mbit/s im 1G-Uplink-Regelbudget.

| RT → RT je Richtung (8 B/Update) | Payload | Wire-Last |
| --- | --- | --- |
| 100k / 250k Updates/s | 0,8 / 2 MB/s | 7,04 / 17,6 % |
| 500k / 1M Updates/s | 4 / 8 MB/s | 35,2 / 70,4 % |

Pauschalmodell: ca. 497k Updates/s bei 8 B und 10 % Overhead. Realistischer ICD-04-Entwurf: bei 100-µs-Batches und 114 B Paket-Overhead ca. 404k Updates/s für 35 % Wire-Budget; 250k → 25,1 %. Burst-/Queue- und Latenznachweis separat, keine Lastfreigabe ohne Messung.

<a id="source-page-12"></a>

<!-- ARCHITEKTURBASELINE  /  12 -->

## RAM, SSD und Rechenzeitbudget

AR09 / IR05 • Hybrid RAM/SSD früh in P1 evaluieren • Rechenmodell ohne Pflichtkanäle/Events (AR48)

| RAM je RK3506 (Plan, MiB) | MiB | RK3576 (Plan, MiB) | MiB |
| --- | --- | --- | --- |
| RTOS / HAL / Stacks | 32 | Linux / Dienste | 512 |
| Signal Store / Config | 16 | ISP / VPU / RGA / CMA | 768 |
| CAN-Ring | 32 | Vision / NPU | 1024 |
| Signal-Logging-Puffer | 64 | Linux User-Code | 512 |
| Ethernet / DMA / IPC | 32 | Signal Store / Config | 64 |
| User Core 1 | 128 | Logging / SSD-Puffer | 512 |
| User Core 2 | 128 | Netz / Telemetrie | 128 |
| Recovery / eMMC | 16 | Reserve | 576 |
| Reserve | 64 | Summe | 4096 |
| Summe | 512 |  |  |

Nominale RAM-Kapazität ist nicht vollständig nutzbar. RAM-only dient als begrenzter Einstieg; Hybrid-PoC früh in P1: kurzer RAM-Puffer und segmentierter SSD-Ring für große Profile. Trigger pinnt Segmente statt doppelter Writes. 60 s Pre-Trigger für zugelassene Profile; keine stille Kürzung. RT-eMMC-Fallback bei Linux-Ausfall, Retention offen.

| Maximalprofil (Modell) | MB/s | 60 s |
| --- | --- | --- |
| Signal-Logging, 2,048 MSa/s × 5 B | 10,24 | 614,4 MB |
| 4 × CAN FD, 100k Frames/s × 32 B | 3,20 | 192 MB |
| 2 × Video, je 15 Mbit/s | 3,75 | 225 MB |
| Stereo-Audio (48 kHz, 24-bit) | 0,288 | 17,28 MB |
| Gesamt | 17,478 | 1.048,68 MB |

SSD: 62,92 GB/h im Modell, mit 10 % Reserve: 64 GB ≈ 55 min; 128 GB ≈ 1,83 h; 256 GB ≈ 3,66 h; 512 GB ≈ 7,32 h. Dateisystem-/Index-/Reserve-Overhead, VBR und größere Records zusätzlich. Schreibdurchsatz, Endurance, Temperatur, Power Loss, Garbage Collection und paralleler Download messen. 1G Link ≠ 125 MB/s Nutzdaten garantiert.

CPU: 1 Systemkern je RT muss CAN/Decode/IPC/Logging tragen. Bei angenommenen 1,2 GHz und 50k Frames/s stehen rechnerisch 24.000 Zyklen/Frame zur Verfügung, bevor weitere Aufgaben abgezogen werden. Frühere 40–85 %-Schätzung ist ungemessen, nicht Abnahmebasis. Bei Überlast: optional SPI-CAN zuerst streichen, Logging/Measurement-Profil begrenzen; vier User-Kerne und native CAN-Deadline schützen.

<a id="source-page-13"></a>

<!-- ARCHITEKTURBASELINE  /  13 -->

## Measurement & Calibration – Pflichtumfang

AR14 • alle nachstehenden Funktionen sind elementar für die final funktional vollständige Plattform

| ID | Funktion |
| --- | --- |
| CAL01 | Live Measurement, unabhängige Messraten und task-synchrone Erfassung |
| CAL02 | Live Edit / Live Calibration ohne Neustart |
| CAL03 / 04 | Dataset Compare / Dataset Merge (selektive Übernahme) |
| CAL05 / 06 | Commit / Freeze; Rollback |
| CAL07 / 08 | Online-Kennfeld- und Kennlinieneditor |
| CAL09 | Active Cell Highlight mit Betriebspunkt und Interpolationsbezug |
| CAL10 / 12 | Calibration History in der MDF4-Session; Calibration Replay |
| CAL11 | Compatibility Check gegen Software-/Schema-Version |
| CAL13 / 14 / 15 | Atomare Aktivierung; persistente Datasets; Grenz- und Konsistenzvalidierung |
| CAL16 / 17 | XCP-on-Ethernet-Kompatibilität; A2L Import/Export |
| CAL18 | Globale Parameter-IDs, unabhängig von Adresse und MPU |
| CAL19 | Distributed Calibration über alle Prozessoren |
| CAL20 | Calibration Transactions: zusammengehörige Änderungen |
| CAL21 | Scheduled Calibration zu definierter Systemzeit |
| CAL22 | Dataset Branching: alternative Entwicklungsstände |
| CAL23 | Automatic Dataset Migration bei Softwareupdates |
| CAL24 | Parameter Dependencies: zusammenhängende Werte prüfen |
| CAL25 | Calibration Scripting / automatisierte Parameterstudien |
| CAL26 | SIL Calibration mit identischem Parametersatz wie im Fahrzeug |
| CAL27 | Calibration Bookmarks, zeitbezogene Markierung interessanter Stände |

### Grundmodell

Parameter Catalog: stabile ID, Typ (Scalar, Boolean, Enum, Array, Curve, Map, Struct/Group), Dimension, Achsen, Einheit, Default, Grenzen, Dependencies, Owner, Zugriffsrechte, Version und Migration. Ein gemeinsames logisches Datenmodell ist führend, Standardstrukturen + Erweiterungen. XCPlite/A2L als bevorzugte Grundlage mit lokal/zentraler Engine-Architektur (AR27), konkrete Portierung offen. Alle CAL01–27 sind unabhängig vom Standard Pflicht; keine proprietäre Toolpflicht, offene Implementierungen und Lizenzprüfung.

<a id="source-page-14"></a>

<!-- ARCHITEKTURBASELINE  /  14 -->

## Calibration-Transaktionen und Standards

### Freigegebener Nachtrag · Native strukturierte Calibration · 2026-12-10

CAL-A verwendet lokal residente immutable Daten auf den User-Kernen.
CAL-B transferiert vollständige Datasets bei Bedarf. CAL-C überträgt
autorisierte Zell-, Achsen- und Regionsänderungen als begrenzte Transaktionen.
CAL-D hält Aktivierungen unabhängig von zyklischen Messungen fest und bietet
optional Operating Point und Active Cell. Alle Pfade teilen Catalog-Identität,
Revisionshistorie und die freigegebenen Aktivierungsgrenzen. Ein zyklischer
Vollkopiepfad gehört nicht zur normalen Anwendung. Der
[Entscheidungsnachtrag](../verification/DR-native-structured-calibration.md) definiert Schnittstellen,
vorgeschlagenes SDK-Profil, Admission und offene Qualifikation. AR14/27/42
und die bestehende verteilte Reconciliation gelten weiter.

AR14 / AR27 • XCP/A2L als bevorzugte Basis plus Erweiterungen; lokale Engines, zentraler Endpunkt

### Datenstände und atomare Aktivierung

Immutable Reference / Working / Active-Datasets; Änderungen zunächst in Staging. Validation prüft Typ, Limits, Dependencies, Schema, Berechtigung und Budget. Aktivierung an Task-Grenze über atomaren Pointer-/Snapshot-Wechsel; alte Version erst freigeben, wenn kein Reader sie nutzt. Keine Mutex-/Netzwerkwartezeit beim regulären Parameterlesen. Persistenz und Aktivierung getrennte Operationen: Working Edit, Apply, Commit, Rollback; tatsächlicher Zeitpunkt und Version werden geloggt.

Prozessorübergreifend: Coordinator validiert Objekt-/Dependency-Revisionen, bildet Patch auf aktuell gültigem Snapshot ab; Prepare enthält resultierende Base-/Target-Hashes, Tx-ID und Aktivierungszeit. Commit nur nach READY aller Teilnehmer, guter Zeitqualität und Vorlauf. Vor Arm Abort bei Timeout/Masterwechsel, danach Recovery/Reconciliation. Tatsächliche Aktivierungszeit je MPU quittieren; Crash/Partition kann partielle Aktivierung verursachen. Keine globale Atomizitätszusage bei Partition; Degradierung gemäß App-Policy. Siehe ICD-07 und AR42.

### Performance und Implementierungsvarianten

| Variante | Entscheidung |
| --- | --- |
| A: Native Runtime + XCP-Adapter | Eigene Engine, XCP nur an der Grenze; volle Kontrolle, mögliche Doppelentwicklung. |
| B: XCP/A2L + Erweiterungen (F/PoC) | Bevorzugter PoC: XCPlite-Mechanismen intern nutzen, eigene Features ergänzen; keine Standardgrenze für den Funktionsumfang. |
| C: Standard-first | Standards möglichst vollständig nutzen; nur akzeptabel, wenn CAL01–27 und RT-Budgets ohne Einschränkung erfüllt werden. |

Gemeinsamer Capture-Pfad für Measurement/Logging/XCP, DAQ-Events an Task-Grenzen. Lokale Measurement-/Calibration-Engines, zentraler XCP-Endpunkt auf RK3576 (AR27-C). XCPlite-Integration nach PoC; Fallback native Engine mit Adapter falls nötig. Zusätzliche Abos budgetieren; Source-Timestamps/Quality respektieren. XCP-Server Pflicht, XCP-Client als Ausbaupfad. CPU/RAM/Jitter, Lizenz und Tool-Interop validieren.

| Kandidat | Lizenz / Umgang |
| --- | --- |
| XCPlite [6] | MIT; bevorzugter XCP-on-Ethernet-Kandidat; genaue Version/Abhängigkeiten pinnen. |
| a2lfile / a2ltool [7] | MIT/Apache-2.0 laut Projekt; Parser/Generator evaluieren. |
| pyXCP / pyA2L [8] | LGPL/GPL-Kandidaten; Lizenzpflichten vor Integration prüfen; keine automatische Übernahme. |
| ASAM XCP / A2L [9–10] | Standards ≠ Open-Source-Lizenz. Nutzungs-/Weitergaberechte separat prüfen. |

Frühere Aufwandsschätzung 29–60 Personentage für Calibration-Basis + Adapter deckt den erweiterten Pflichtumfang nicht belastbar ab. Neu schätzen nach SIL- und Bibliotheks-PoC; Altprojekt-Audit optional.

<a id="source-page-15"></a>

<!-- ARCHITEKTURBASELINE  /  15 -->

## Engineering-Toolchain und Neuaufbau

Dateibasiertes Fahrzeugprojekt mit Manifest und lokaler, rekonstruierbarer Indexdatenbank. DBC, Signal-/Parameterdefinitionen, Apps, Dataset-Branches, Loggingtables, Layouts, Hardwareprofil und Deployment. Code, Konfiguration und Calibration unabhängig versionierbar. Drei MPUs erscheinen als logische ECU, physische Zuordnung für Power-User sichtbar. Getrennte Tools auf gemeinsamem Core, CLI/API-Parität und offlinefähiger Betrieb.

| Tool / Baustein | Aufgabe |
| --- | --- |
| FindSys | Discovery, Geräteidentität und Firmware-/Schema-Versionen; Serviceport. |
| SysAdmin | Konfiguration, Codeload, Live Measurement (layoutgesteuert), Calibration Editor, Datasets, Compare/Merge, Kennfelder, Skripte und Bookmarks. |
| SysInspect | Kern: Live-Telemetrie und Offline-Analyse inkl. Lap/Sector/Distance, Multi-Trace, Scatter, Histogramm, Math, Video, Session Compare, Calibration-/Algorithm-Replay, MDF4/CSV/Python/MATLAB. |
| Application Manager | Task-/Core-Zuordnung, WCET, Abhängigkeiten, Simulation, Start/Stop, Diagnose. |
| Configuration Compiler | Generierung von Signal-/Parameter-IDs, DBC-Decode, Layouts, IPC-Abos, Ressourcenprüfung und Deployment-Bundles. |
| Native API / SDK | C/C++ und Rust (Integrationsziel), versionierte C-ABI; Python/REST für externe Tools/Scripting; statische/ladbare Apps und Advanced-HAL-Zugriff. |
| Log Reader / Export | MDF4 nativ, CAN BLF/ASC, Replay und Calibration-Historie; DLG2 nicht vorgesehen. |

### Altprojekt als historische Referenz (kein Migrationspfad)

Historische Referenzen: catalog.yaml/json, generated_logvars.c/.h, stm_io_config.toml, logging_selection.toml, log_layouts/channel_selection.toml, DBC, PICU_A100, log_reader.py. Neuaufbau ohne Rückwärtskompatibilität: keine Alt-SPI-Protokolle, DLG2-Reader, alten Namespaces oder Projekt-/Layout-Konverter. Funktionale Ideen, Testfälle und geeignete unabhängige Bibliotheken können nach Prüfung als Referenz dienen.

Historischer Juli-Stand (84 Runtime-/73 SysAdmin-Tests) nicht als sichtbarer Branch verifiziert. GA-002 prüft main (10.02.2026) und MCU_Sim (21.06.2026) dokumenten- und quellcodebasiert. AR49–56 übernehmen die freigegebenen funktionalen Ergänzungen (S. 43–46); kein Migrationspfad, keine Tests ausgeführt.

<a id="source-page-16"></a>

<!-- ARCHITEKTURBASELINE  /  16 -->

## Linux, Multimedia, Sensorfusion und Funk

AR10–AR13 • bestätigte Subsystemarchitektur

| Subsystem | Architektur / Ziel |
| --- | --- |
| Linux / AR10 | P1 Hersteller-Debian, getrennte native Dienste für IPC, Logging, Measurement, Calibration, Deployment, Diagnose, Funk und Multimedia. Buildroot/Yocto als mögliche Produktoptimierung; keine harte Echtzeitgarantie unter Linux. |
| Video / AR11 | 2 × MIPI-CSI bevorzugt, Hardwaretrigger/synchronisierte Sensoren; 2 × 1080p60 Recording, 720p30 Stereo und Optical Flow 30–60 Hz als Ziel. ISP/MPP/RGA/DMA-BUF statt CPU-Kopien; NPU für Vision/Inference. |
| Audio | 2 Mikrofone, Lautsprecher, synchronisierte Capture-/Playback-Zeitbasis. 48 kHz/24-bit stereo als Budgetannahme. |
| Sensorfusion / AR12 | GNSS ≥20 Hz, RTK/PPS, IMU 6-DOF (1 kHz Ziel), Ground Speed CAN + optisch. RT-EKF / schnelle Fahrzeugdynamik, asynchrone Vision-Ergebnisse aus Linux; Quelle, Zeit, Unsicherheit und Age berücksichtigen. |
| Telemetrie / AR13 | LTE, 868 MHz, WLAN (Wi-Fi 6 Ziel). Priorisierter Binärstream, zuverlässiger Control-Kanal; getrennte Logging-/Telemetrierate, Limits, adaptive Rate, Verbindungsstatus; keine Abhängigkeit des RT-Pfads. |
| User-Code Linux | Algorithmen, Vision, Rundenstatistik, Analytics; gemeinsame logische API, andere Scheduling-/Latenzklasse als RT. |

### Media-Budget und technische Nachweise

Zwei 1080p60 NV12-Rohstreams ≈ 373 MB/s reine Pixelrate (1920 × 1080 × 1,5 × 60 × 2). Encoding bei je 15 Mbit/s ≈ 3,75 MB/s, tatsächliches VBR abhängig von Szene. Kamerasynchronisation ≤100 µs und Video-/Messdatenbezug ≤1 ms sind frühere Zielvorschläge, noch nachzuweisen. Zwei parallele Kamera-/ISP-/Encoderpfade, Sensor-/Treiber-Support, Hardwaretrigger, DMA-BUF, Stereo/Flow/NPU-Parallelbetrieb und thermische Dauerlast benchtesten.

GNSS-/IMU-Positionierung und Sensorpfade werden durch Pinmux, Timestamping und tatsächliche Ausführungsorte festgelegt. Bei verzögerten Vision-Messwerten mit Source-Timestamp und geeigneter Filterstrategie arbeiten; kein Zurückdatieren des aktuellen Zustands ohne explizites Modell. Funkstrecken und Frequenz-/Zulassungsanforderungen je Einsatzland separat prüfen.

<a id="source-page-17"></a>

<!-- ARCHITEKTURBASELINE  /  17 -->

## Boot, Recovery, Versorgung und Mechanik

AR15–AR19 • Betriebsarchitektur

| Subsystem | Festlegung |
| --- | --- |
| Boot / Codeload | RK3576 koordiniert Codeload, kompatible Bundles, Hash-/Integritätsprüfung und Rollback; RT startet unabhängig. Vollimage für Recovery. Signaturprüfung später optional; physischer Boot/Reset/Debug-Pfad. |
| Watchdog / Recovery | Software-Watchdogs, M0 als möglicher Supervisor und externer Watchdog; unabhängige Recovery von MPU/Applikation soweit Hardware erlaubt. Neustart einer A7-Instanz ohne SoC-Reset nicht voraussetzen. |
| Fehlerpolitik | SysInspect: CPU/WCET, Deadline Miss, Buffer, Dropped Frames, Signal Age, Clock Drift, Power, Temp, Link/BUS-Status. Explizite Degradation; User-Code nicht durch Logging-Overrun verdrängen. |
| Power-Off | 60 s Weiterbetrieb ab Versorgungsabfall, danach kontrollierter Shutdown. Logdaten, Datasets und RTC sichern; optional externe Lasten nicht automatisch mitversorgt. Backup-Low-SoC und Brownout priorisieren Flush. |
| Versorgung | Langfristig 8–60 V kontinuierlich, 48-V-Netz geeignet; Transienten, Cranking, Verpolung, Load Dump, EMV und Strompfade separat auslegen. P1 Labornetzteil, P2 automotive-taugliche Schaltung. |
| Mechanik | P1 Bench-Aufbau; P2 modulare Carrier/Mainboard; passive Gehäusekühlung bevorzugt. Automotive-Stecker und mechanische Sicherung, Vibration und EMV nachweisen. |

### Backup-Energie (Auslegungsbeispiel)

Bei 30 W und 60 s: E = 30 × 60 / 3600 = 0,50 Wh netto; mit Faktor 2 Reserve 1 Wh als grobe Energieannahme. Zuzüglich Shutdown-/Wandlerverluste, Alterung, Temperatur und hoher Entladeleistung. Batteriegröße hängt insbesondere vom maximalen Laststrom ab. RTC-AON-Pfad unabhängig vom abgeschalteten Compute-Pfad. Schutz, Charger, Unterspannungsabschaltung und geeignete Zellchemie auslegen.

### Noch nicht freigegebene mechanische Zielwerte

Frühere Vorschläge: ≤40 W ohne externe Lasten, ≤2 mA Standby, IP67, −20…+70 °C Umgebung, ≤750 g, ≤160 × 120 × 50 mm, RT Boot ≤2 s, Linux Boot ≤15 s. Diese sind keine bestätigten Requirements; insbesondere Temperaturbereich des Core3506 widerspricht einer pauschalen +70 °C-Modulfreigabe. P2-Produktziele nach P1-Messungen festlegen.

<a id="source-page-18"></a>

<!-- ARCHITEKTURBASELINE  /  18 -->

## Entscheidungsregister AR01–AR20

AR01–AR20 konzeptionell freigegeben; AR08 Speicherformat durch AR30 revidiert; AR14-Funktionsumfang fest, XCPlite/A2L-Integration gemäß AR27.

| AR | Festgelegter Ansatz und Begründung |
| --- | --- |
| 01 | 2 × RK3506B + RK3576: User-Code-Kapazität, native CAN, Linux/Vision. Günstige Alternativen mit RAM-/SDK-/Verfügbarkeitsrisiken zurückgestellt. |
| 02 | AD-001: direkter RT-Link + 5-Port-Switch und separater externer 1G; physische Trennung und Erweiterungsreserve. |
| 03 | Optimierter Rockchip-HAL-CAN-Treiber statt Standardtreiber oder vollständiger Neuimplementierung; FIFO/BRS/Timing optimieren. |
| 04 | GNSS + batteriegepufferte RTC, PPS/PTP, aktive/Standby RT-Master; GNSS-unabhängig, Failover und Rejoin. |
| 05 | Lokale Signal Stores, selektive Replikation statt zentralem Zugriff oder Vollreplikation. |
| 06 | AMP mit RTOS: je MPU 1 Systemkern + 2 User-Kerne, RT-Thread bevorzugt; SMP/Bare Metal als Alternativen. |
| 07 | Manuelle Zuordnung + Ressourcencheck, später Optimierungsassistent statt unkontrollierter Live-Migration. |
| 08 | MDF4 nativ (AR30), zyklisch + Event/Change/Delta/Conditional/Burst/Raw; vollständige Session-Zustände, kein Legacy-Format. |
| 09 | NVMe und lokaler eMMC-Fallback; Hybrid RAM/SSD früh in P1 evaluieren; RAM-only begrenzter Einstieg. |
| 10 | P1 Hersteller-Debian, getrennte native Dienste statt Monolith/Container-Zwang. |
| 11 | MIPI CSI, Hardwaretrigger, ISP/MPP/RGA/DMA-BUF; Hardwarebeschleunigung nutzen. |
| 12 | RT-EKF und asynchrone Linux-Vision; gemeinsame Zeitbasis. |
| 13 | Priorisierte Binärtelemetrie + zuverlässiger Control-Kanal; unabhängig vom RT-Betrieb. |
| 14 | CAL01–27 Pflicht; XCP/A2L + Erweiterungen bevorzugt; lokale Engines und zentraler Endpunkt; permissive Lizenzstrategie, PoC offen. |
| 15 | Zentraler Codeload über Linux, Rollback und unabhängige Recovery. |
| 16 | Software + M0 + externer Watchdog; unabhängige Fehlerdomänen soweit nachweisbar. |
| 17 | Batterie und 60-s-Weiterbetrieb, kontrollierter Shutdown, langfristig 8–60 V. |
| 18 | Vollständige statische Pinmux-/Peripheriematrix vor Carrier-Freeze. |
| 19 | P1 SBC/Kabel; P2 drei individuelle Module auf Mainboard, RT-Module identisch; passive Kühlung. |
| 20 | SIL → HiL → Volllast → Fault Injection → Fahrzeugvalidierung; messbare Abnahmekriterien. |

<a id="source-page-19"></a>

<!-- ARCHITEKTURBASELINE  /  19 -->

## Validierung und Implementierungsroadmap

AR20 • priorisierte Gates, keine behauptete Erfüllung

| Gate | Test und Erfolgskriterium |
| --- | --- |
| G0 Foundation | Referenz-Inventar, Commit/Branch und historische Tests soweit verfügbar; keine Altkompatibilität. P1-BoM, SKU/Pinout/SDK pinnen; Dual-RMII auf P1-SBC nachweisen. |
| G1 RT-Boot | 3 unabhängige RTOS-A7 je RK3506, ohne Linux. 4 User-Kerne systemseitig exklusiv; RAM/IRQ/DMA/Core-Zuordnung verifiziert. |
| G2 CAN | 4 native FD @ 1/4 Mbit/s, DLC8, 100 % Last; keine Verluste, RX-Ende→User-Store ≤500 µs. Vollständige Lastmatrix inkl. DLC64/kurzer Frames; 8 Mbit/s separat. |
| G3 IPC/Zeit | Beide Ethernet-Ports gleichzeitig; selektive Replikation, Latenz unter Mischlast. GNSS-Ausfall, RTC-Kaltstart, Master-Crash, Rejoin, Partition, monotone Zeit, Sync-Qualität. |
| G4 User-Code | Vier Kerne gleichzeitig unter repräsentativen User-Workloads. WCET/Jitter, Cache-/DDR-Interferenz, System-Core-Reserve, Deadline-Injection. Kein stiller Verlust. |
| G5 Logging | 32.768 × 1 Hz und 1.024 × 2 kHz, Mischprofile, Eventbursts, Rohdaten und Download unter zugelassener Gleichzeitigkeit; Profilgrenzen dokumentieren. |
| G6 Calibration | Alle CAL01–27, Compare/Merge/Branch/Migration, atomare lokale/verteilt geplante Aktivierung, Abbruch/Recovery, History und Replay; XCP/A2L-Interoperabilität und Lizenzprüfung. |
| G7 Multimedia | 2 × Video plus Audio, Sensorfusion, Funk und simultanes Logging; Frame-Drops, Zeitkorrelation, CPU/RAM/VPU/NPU und thermische Dauerlast. |
| G8 Recovery/Power | Linux-Ausfall, RT-Reboot, Link-/Bus-Off, SSD voll/slow, Batteriebetrieb 60 s, RTC nach Abschaltung; korrupte Updates, Rollback, Log-Recovery. |
| G9 P2 Release | Pinmux-/Schematic-Review, Stromversorgung, EMV, Temperatur, Vibration, Stecker, Isolation und Fahrzeugvalidierung; keine Safety-Freigabe impliziert. |

### Umsetzungsreihenfolge

M00 Foundation; M01/M02 Virtual ECU und Engineering parallel zu M03 AMP/CAN/Pinmux; M04 Triple-MPU; M05 P1-Features inkl. Hybrid (früher PoC), M06 Volllast/Fault, M07 P2/Fahrzeug. MIP-001 definiert 63 WPs und 18 PoCs. P2-Freeze erst nach G1–G4 und Pinmux-Freigabe.

<a id="source-page-20"></a>

<!-- ARCHITEKTURBASELINE  /  20 -->

## Quellen, Nachweise und offene Detailentscheidungen

Die verbindlichen Produktentscheidungen stammen aus dem Architecture Review vom 05.–06.12.2026. Herstellerquellen bestätigen grundlegende Bausteine, nicht die integrierte Plattformleistung. Historische Softwareangaben stammen aus früheren Projektgesprächen und sind vor Implementierung gegen den aktuellen Repository-Stand zu prüfen.

### Technische Referenzen (Abruf 06.12.2026)

[1] Luckfox Core3506: https://wiki.luckfox.com/Core3506/ – RAM, eMMC-Varianten, RMII, Temperatur, Pinout.

[2] Luckfox Core3576: https://www.luckfox.com/EN-Core3576 – Prozessor, RAM-/eMMC-Optionen, Dual GbE und Multimedia.

[3] Luckfox AMP: https://wiki.luckfox.com/Luckfox-Lyra/Multi-Core-Architecture-Introduction/ – Standardkonfigurationen; RT-Thread: https://wiki.luckfox.com/Luckfox-Lyra/RT-Thread/

[4] Firefly RK3506B AMP: https://wiki.t-firefly.com/en/ROC-RK3506B-CC/upgrade_firmware.html – 3 A7 RTOS als unterstützte SoC-Kombination.

[5] LinuxPTP: https://github.com/richardcochran/linuxptp – ptp4l, phc2sys, ts2phc; tatsächliche PHC-Unterstützung prüfen.

[6] Vector XCPlite: https://github.com/vectorgrp/XCPlite – XCP, DAQ, A2L, MIT-Lizenz (LICENSE).

[7] A2L-Kandidaten: https://github.com/DanielT/a2lfile und https://github.com/DanielT/a2ltool – Lizenz/Version vor Integration prüfen.

[8] XCP-/A2L-Client-Kandidaten: https://github.com/christoph2/pyxcp und https://github.com/christoph2/pyA2L – Lizenzprüfung erforderlich.

[9] ASAM XCP: https://www.asam.net/standards/detail/mcd-1-xcp/

[10] ASAM A2L: https://www.asam.net/standards/detail/mcd-2-mc/

[11] SDK-Kandidat aus Vorreview: https://github.com/ArmSoM/rk3506-rkr4.2-sdk – exakten Commit und Lizenzbestand auditieren.

### Offene Detailentscheidungen / Risiken

P1-Board-SKUs und verfügbare Pins; Boot/AMP/IRQ/Cache; CAN-Worst-Case und 8-Mbit/s-Validierung; PTP/PHC/PPS/RTC-Topologie und Split-Brain-Semantik; IPC-Recordgrößen und garantierte Lastprofile; User-Task-ABI, Rust und Scheduling; MDF4-Writer/Recovery und SSD-Endurance; distributed Calibration Failure-Contract; XCP/DAQ-Interop und Lizenz/SBOM; Kamera-/Funk-Komponenten; Batterie/Versorgung, EMV, thermische Grenzen, optionaler Security-Layer und externe I/O-Verträge. Für alle numerischen Budgets gelten die ausdrücklich angegebenen Annahmen; keine ungeprüfte Übertragung von Hersteller-Benchmarks in Systemgarantien.

<a id="source-page-21"></a>

<!-- ARCHITEKTURBASELINE  /  21 -->

## Application Framework und User-Code SDK

Detailreview AR21–AR38 • ★ = gewählte Variante; F = bestätigt, Z = Entwicklungsziel, O = Nachweis offen.

### AR21 – Application Framework

F: A und B als Pflichtpfade; C als Erweiterungsziel. Eigener grafischer Entwicklereditor ausgeschlossen.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A ★ Statisch | User-C/C++ wird mit Firmware/Runtime gelinkt. Geringes Risiko, einfaches Debugging; bei Änderung neues Image. |
| B ★ Ladbar | Separat gebautes App-Binary mit Manifest, kompatibler ABI und Loader. Unabhängiger Codeload; Relocation, Isolation und Recovery erforderlich. |
| C Modellintegration | Extern erzeugter C/C++-Code oder bestehende Modell-/FMU-Umgebung; kein eigener Simulink-Ersatz. RT-Eignung abhängig vom Modell. |

Favorisierung: A für Bring-up und Referenztests; B parallel als Produktanforderung, C auf derselben SDK-Basis ergänzen.

Contract: App-ID, Version, ABI, Lifecycle init/start/step/stop/shutdown, Tasks, Signal-/Parameter-IDs, Speicher, WCET, Fehlerpolicy. Start/Stop über Runtime; Advanced Mode erlaubt HAL- und Firmwarezugriff auf eigenes Risiko. App-Update getrennt von Basisfirmware.

Nachweis / offen: Beispiel-EKF statisch und ladbar mit identischer Semantik; fehlerhaftes Binary, ABI-Mismatch, Rollback; Loaderformat und MMU-Schutz evaluieren.

### AR22 – User-Code SDK und Toolchain

F: A+B, B als Default, VS Code. C/C++ und Rust als Integrationsziel; externe Modellintegration später.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A ★ Header + HAL | Direkte Header/Linker-Symbole, schnell und effizient; hohe Kopplung an BSP und Firmware. |
| B ★ Stabile C-ABI | Versionierte C-ABI, typisierte C/C++- und Rust-Bindings, Host-Mock, CMake/Cargo; RT-Vertrag. |
| C VM / Interpreter | WASM/Lua/Python als Sandbox oder Linux-Scripting; für harte RT zusätzlicher Jitter-/WCET-Nachweis. |

Entscheidung: B als Default, A für außergewöhnliche Anforderungen inkl. direkter Register-/IRQ-/DMA-/Firmwareeingriffe. C nicht als harter RT-Pfad.

Contract: Versionierte ABI, VS Code, GCC/Clang, rustc/Cargo, CMake, GDB/JTAG, generierte Bindings, Signal/Calibration/Time/CAN/Diagnostics. Standardprofil begrenzt Blocking und Allokation; Advanced/Unrestricted kennzeichnen aufgehobene Garantien. CLI/API-Parität.

Nachweis / offen: ARMv7-Hardfloat-ABI, FPU/NEON, Rust no_std, C++-Runtime, ELF/Relocation, Debug-Symbole, Host-/RT-Referenz und ABI-Tests.

<a id="source-page-22"></a>

<!-- ARCHITEKTURBASELINE  /  22 -->

## Scheduler und gemeinsames Datenmodell

### AR23 – Application Scheduler

F: vier dedizierte User-Kerne, AMP/RTOS, Fixed Priority mit Phasen.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Zeitplan | Statische zyklische Tabelle / Time-Triggered. Hohe Vorhersagbarkeit, unflexibel bei Events. |
| B ★ Fixed Priority | RTOS-basierte präemptive Prioritäten, periodische Tasks + budgetierte Event-/Background-Queues. Statische Core-Affinity. |
| C EDF / dynamisch | Earliest Deadline First oder dynamische Verteilung. Potenziell hohe Auslastung; Überlast- und Analyseaufwand. |

Favorisierung: B mit optionalen zeitgetriggerten Phasen für abhängige Tasks. Kein dynamisches Wandern im Fahrbetrieb.

Contract: Period, Deadline, WCET, Priorität, Phase, Jitter, maximale Eventrate, Queue-Tiefe, Miss-Policy. Snapshot/Publish-Semantik; ISR auf Systemkern, keine unbudgetierten Callbacks. Admission Control berücksichtigt Blocking/Cache/DDR.

Nachweis / offen: Response-Time-Analyse, Stress und Fault Injection; 100-µs-Zyklus nur nach Messung; Worst Case inkl. gleichzeitigem CAN/IPC/Logging.

### AR24 – Unified Data Model

F: Ein Signal existiert logisch genau einmal; Metadaten konsistent über sämtliche Tools.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Native Schema | Eigene versionierte Catalog-Struktur, erzeugt A2L/DBC/MDF4-Views. Flexibel, Adapteraufwand. |
| B ★ Standard + Extensions | Kanonisches logisches Modell auf geeigneten A2L-/CDF-Strukturen und nativen Erweiterungen, sofern round-trip-fähig. Alternative A bleibt offen. |
| C Föderiert | Mehrere gleichberechtigte Kataloge mit Mapping. Geringe Migration, Konflikt- und Duplikatrisiko. |

Entscheidung: B; standardbasiertes Modell mit Erweiterungen. Kein unabhängiger Katalog je Tool; konkrete Schema-/Bibliotheksabbildung im PoC.

Contract: Stabile IDs (Signal, Parameter, Event, Message, Task, Dataset), Name/Namespace, Typ, Einheit, Skalierung, Owner, Version, Quality. Import reconciliert Identität statt Duplikate anzulegen. Lokale Adressen und Indizes sind abgeleitete Deploymentdaten.

Nachweis / offen: DBC+A2L-Import, Rename/Rebind, App-Migration, Export/Reimport, Typ-/Einheitenkonflikte und dieselbe ID in SDK, Measurement, MDF4 und SysInspect.

<a id="source-page-23"></a>

<!-- ARCHITEKTURBASELINE  /  23 -->

## Signalverarbeitung und interne Kommunikation

### AR25 – Signal Processing und Function Library

F: offene Programmierplattform; keine verpflichtende interne Math-/Block-Engine.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Nur SDK | Alle Algorithmen vom User; minimaler Plattformumfang, wiederkehrende Eigenarbeit. |
| B ★ Bibliothek | Validierte optionale C/C++-Funktionen aus SIL/HiL und Referenz-Apps. User kann eigene Bibliotheken und Algorithmen einbringen. |
| C Block-Runtime | Eigene konfigurierbare Funktionsgraphen/Editor. Zusätzlicher Runtime-, UI- und WCET-Aufwand; nicht vorgesehen. |

Favorisierung: B. Tests erzeugen ohnehin Referenzfunktionen; sinnvoll als frei nutzbare, versionierte Library veröffentlichen.

Contract: Filter, Math, PID, Hysterese, Kennfeldinterpolation, Timer, Statistik, Koordinaten-/Fahrzeugdynamik als Kandidaten. Expliziter State, deterministisches Verhalten, Einheiten, Fehlerbehandlung und Tests. Kein Zwang zur Nutzung.

Nachweis / offen: Numerische Referenzen, Grenzwerte, CPU-/Stack-Bedarf, ABI/Lizenz für eingebundene Drittbibliotheken; keine neue grafische Modellsprache.

### AR26 – Internal Communication

F: zwei getrennte Ethernet-Domänen je RT; lokale Signal Stores, selektive Replikation.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Standard Middleware | DDS/ROS-ähnliches Pub/Sub. Discovery und QoS verfügbar; Footprint/RTOS-Port/Jitter prüfen. |
| B ★ Kompaktes IPC | Statisch generierte Shared-Memory-Ringe + binäre Ethernet-Streams, separater zuverlässiger Control-Kanal. Wenig Overhead, eigener Contract. |
| C XCP-basierter Datenpfad | Standardisierte DAQ und Parameterzugriffe intern nutzen, wenn Quelle, Latenz und Replikationssemantik passen. |

Entscheidung: B für RT-RT und interne Signaltransfers. XCP-Mechanismen selektiv für Measurement/Calibration (AR27); keine Doppelübertragung.

Contract: Ein Writer/Signal, Sequenz, Source-Time, Quality, Epoch und Schema-ID; feste Byteordnung, bounded queues, Priorität, Gap-/Duplicate-/Restart-Erkennung. RT-Link 35 %, Logging-Link 70 % Designbudget; PTP separat. Kein Blocking.

Nachweis / offen: ARM Memory Barriers/Cache-Coherency, DMA, Queue-Worst-Case, Packet-Wire-Rate inkl. kurzer Pakete, Link-Ausfall, 500-µs-End-to-End unter Last.

<a id="source-page-24"></a>

<!-- ARCHITEKTURBASELINE  /  24 -->

## Measurement, Calibration und Projektverwaltung

### AR27 – Measurement & Calibration – Implementierungsgrad

F: CAL01–27 vollständig, XCP/A2L + native Extensions, lokale Engines / zentraler XCP-Endpunkt. PoC-Nachweis offen.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Native + Adapter | Eigene Catalog/DAQ/Calibration-Engine, XCPlite nach außen. Bewährte Altbausteine, möglicher doppelter Aufwand. |
| B ★ XCP + Extensions | XCPlite DAQ, Page-/Segmentverwaltung, A2L-Generierung nutzen; native IDs, Transaktionen, Replay, History und Dataset-Management ergänzen. |
| C Standard-first | XCP/A2L/CDF soweit wie möglich durchgängig; nur wenn RT-Budgets und alle Pflichtfeatures ohne Einschränkung erfüllt werden. |

Entscheidung: B; XCPlite/A2L als bevorzugte Grundlage, A als Fallback. C für Platzierung: lokale DAQ-/Calibration-Engines, zentraler XCP-Endpunkt. Keine Standardgrenze.

Contract: Ein Capture-Pfad für Logging, Measurement und XCP; atomare lokale Snapshots, verteilte Prepare/Commit-Policy mit Zeitqualität und Recovery. Keine unkontrollierten Speicherwrites. CDF für Dataset-Austausch prüfen (Kap. 30).

Nachweis / offen: DAQ-/Calibration-Last, Latenz, CPU/RAM, Task-Grenzen, XCP-Interop, Lizenz und Ausfalltests; konkrete XCPlite-Portierung/Verteilung nach PoC.

### AR28 – Configuration und Dataset Management

F: unabhängige Code-, Config- und Calibration-Stände; reproduzierbarer Fahrzeugstand.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Dateien/Git | Versionierte strukturierte Dateien, einfach diffbar; Binärartefakte/Mehrbenutzer-Workflows aufwendig. |
| B ★ Projekt + Manifest | Dateibasierte Quellen plus Content-Hashes, immutable Artefakte und lokale Index-/Metadatenbank. Git-freundlich, reproduzierbar. |
| C Zentraler Server | Datenbank/PLM als autoritative Quelle; Kollaboration, aber Infrastrukturpflicht und Offline-Risiko. |

Favorisierung: B als offline-fähiges Vehicle Project. Optionale Server-Synchronisation später, ohne Trackside-Abhängigkeit.

Contract: Projekt-/Variant-ID, Hardwareprofile, DBC, Catalog, Apps/Builds, Dataset-Branches, Logging/Telemetry, Layouts, Deployment-Manifest. Hashes, Migration, Compare/Merge, Freeze/Restore; offene Formate, CDF-Import/-Export evaluieren.

Nachweis / offen: Checkout eines historischen Stands ohne Netzwerk, Round-trip, Branch/Merge-Konflikte, Schema-Migration und Prüfung gegen Software-/Hardwareversion.

<a id="source-page-25"></a>

<!-- ARCHITEKTURBASELINE  /  25 -->

## Deployment und Logging-Datenarchitektur

### AR29 – Deployment Architecture

F: zentraler Codeload, Ressourcenprüfung und später Vorschlagsoptimierung; keine Live-Migration.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Vollimage | Gesamte Firmware/Config neu flashen. Einfach, lange Ausfallzeit, grobgranular. |
| B ★ Versionierte Bundles | Separat versionierte Images, Apps, Configs, Datasets; atomarer Manifestwechsel mit kompatiblen Ständen und Rollback. |
| C Laufzeit-Orchestrierung | Dynamische Platzierung/Migration und Hot Updates. Flexibel, schwer deterministisch und konsistent zu halten. |

Favorisierung: B; A für P1-Bring-up und Recovery, C nur als offline Optimierungsvorschlag, nicht als fahrende Live-Migration.

Contract: Build/Package/Validate/Stage/Activate/Verify; Hash (Signatur optional später), Zielhardware, ABI, Ressourcenreport, Abhängigkeitsgraph, Update-State und Previous-good. Linux koordiniert, RT behält letzten gültigen Stand unabhängig.

Nachweis / offen: Unterbrochener Transfer, inkompatible App, Stromausfall, partielles Deployment und Rollback; Aktivierung nur in erlaubtem Betriebszustand.

### AR30 – Logging Data Architecture

F: MDF4 nativ; DLG2 entfällt. Vollständiger relevanter Session-Zustand bleibt Pflicht.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A DLG2 | Eigenes kompaktes blockbasiertes Format, Altprojekt nutzbar; Format-/Reader-Pflege und Exportaufwand. |
| B ★ MDF4 direkt | Standardformat mit vorhandenen Libraries. Erweiterungen für Calibration/Manifest/Media und Recovery evaluieren. |
| C Backend-Abstraktion | Ein Session-Modell, mehrere Writer. Als verworfene Alternative dokumentiert; kein dauerhafter DLG2-Writer. |

Entscheidung: B. MDF 4.2 als initiale Baseline, 4.3 als Ziel bei nachgewiesener Bibliotheksunterstützung. Segmentierte Session und abstrahierte Storage-API; kein zweites aktives Logformat.

Contract: Chunk/Schema-ID, Zeit, Sequenz, Quality, CAN, Events, Initialdataset und Checkpoints, Calibration-Deltas, App-/Manifestwechsel, Zeitmaster, Video-/Audioindex, Trigger. Index, CRC, Version, Recovery, RAM/SSD-Ring und Segment-Pinning.

Nachweis / offen: Writer-Durchsatz, 32.768 Kanäle, 60-s-Trigger, Download, Recovery nach Stromausfall und vollständiger Session-Round-trip. DLG2 nur historische Performance-Referenz.

<a id="source-page-26"></a>

<!-- ARCHITEKTURBASELINE  /  26 -->

## SysInspect und virtuelle ECU

### AR31 – Data Analysis – SysInspect

F: sämtliche nachstehenden Analysefunktionen sind Kernfunktionen der vollständigen Plattform.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Externe Tools | MDF4/CSV-Export an vorhandene Viewer. Wenig Eigenarbeit, aber nicht eigenständig. |
| B ★ SysInspect | SysInspect neu aufbauen, offene Reader/Plot-/Compute-Libraries nutzen; ein Session-Modell. |
| C Web-Analyse | Browserbasierte zentrale Analyse. Kollaboration, jedoch zusätzlicher Server/Netzwerk-/Renderingaufwand. |

Favorisierung: B. Fremdtools bleiben optional. Native Desktop-Performance für große Sessions und Trackside-Betrieb.

Contract: Synchronisierte Multi-Channel-Traces/Multi-Y, Lap/Sector/Distance Domain, Scatter, Histogramme, Math Channels, Statistik, Video, Session Compare, Calibration Replay, Algorithm Replay, Quality/Age, Reports, MDF4/CSV und Python/MATLAB-Zugriff.

Nachweis / offen: Mehrstündige Sessions, 32k-Katalog, Lazy Loading/Decimation ohne Datenverlust in Analyse, Zeit-/Distanzkorrelation, Replay und Exporttreue; historische Inputs/State für Algorithm Replay.

### AR32 – Virtual ECU und Simulation

F: native SIL + FMI, Host-Mocks zuerst; kein eigener Modellierungseditor.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Host-Mocks | C/C++-Apps mit virtueller Zeit, Mock-CAN/IPC und Signal Store. Schnell, kaum externe Abhängigkeit. |
| B ★ Native SIL + FMI | Virtuelle Triple-MPU-Instanzen plus FMU-Import/Export zur Kopplung vorhandener Simulatoren. Gleiche SDK-/Catalog-/Dataset-Semantik. |
| C Vollsystem-Emulation | QEMU/SoC-Emulation für Binär-/OS-Tests; fehlende genaue RK3506-Peripheriemodelle und hoher Aufwand. |

Favorisierung: B, A zuerst. FMI Model Exchange/Co-Simulation auf Host, RT-Deployment nur bei geeigneter Codegenerierung oder nachgewiesenen FMU-Binaries und WCET.

Contract: Virtuelle Clock, reproduzierbare Events/Seeds, CAN/IPC-Latenz/Faults, gleiche Task- und Calibration-API. Externe Modellwerkzeuge optional; keine eigene grafische Sprache. FMI-LS-XCP als Kandidat.

Nachweis / offen: Identische Testvektoren Host/RT; Replay derselben MDF4-Session, FMU-Interoperabilität, numerische Toleranz, klar keine Hardware-WCET-Garantie aus SIL.

<a id="source-page-27"></a>

<!-- ARCHITEKTURBASELINE  /  27 -->

## Engineering-Toolchain und Security

### AR33 – Engineering Toolchain

F: FindSys, SysAdmin, SysInspect weiterverwenden; Advanced-User-Developer-Workflow.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Ein Monolith | Ein Tool für Konfiguration, Development, Logging und Analyse. Konsistente UI, starke Kopplung. |
| B ★ Gemeinsamer Core | Getrennte Tools auf gemeinsamen Project/SDK/Protocol-Libraries, CLI und Python-API. Gleiche Datenquelle, unabhängige Workflows. |
| C Plugin-Plattform | Ein Shell-Host mit Plugins und dynamischen Erweiterungen. Hohe Flexibilität; zusätzliche API-/Lifecycle-Komplexität. |

Favorisierung: B, später Plugins nach Bedarf. Keine No-Code-/Blockeditor-Entwicklung; notwendige Measurement- und Calibration-Editoren bleiben vollwertig.

Contract: FindSys Discovery; SysAdmin Projekt, Codeload, Measurement, Calibration, App-/Ressourcenmanager; SysInspect Live/Offline-Analyse. CLI/SDK für Build, Deployment, Skripte und CI. Shared Catalog und Dataset-Manager, keine getrennten Wahrheiten.

Nachweis / offen: End-to-end Workflow von C/C++-Build über Deploy und Live-Kalibrierung bis MDF4-Analyse; Script-/CLI-Parität, Offline-Betrieb, Projektmigration.

### AR34 – Security Architecture

F: A für P1, später zuschaltbarer B-Layer. Keine obligatorische Kryptografie oder geschlossene Firmware.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A ★ Vertrauensnetz | Physischer Zugriff und isolierte LANs, keine Authentifizierung. Leicht, für Funk/Remote nicht ausreichend. |
| B ★ Optionaler Schutz | Optional Authentifizierung, Rollen, Schlüssel, TLS/VPN, Signing/Encryption; Eigentümer kann Schutz konfigurieren/deaktivieren. |
| C Vollständige PKI | Geräte-PKI, Secure Boot, Hardware Root of Trust, mTLS überall. Stärker, höhere Provisionierungs- und BSP-Abhängigkeit. |

Entscheidung: A zuerst (isoliertes Labor/vertrauenswürdiges LAN), B als späterer optionaler Layer. Keine ungeschützten Schreibdienste über öffentliches LTE/WLAN. Keine Cloudpflicht.

Contract: Integritätsprüfung und Änderungsprotokoll immer; optional Auth, Berechtigungen, Verschlüsselung, Schlüssel und Signaturprüfung ohne ABI-Bruch. Kein Crypto-Overhead auf RT-Pfad; kein ungefiltertes Routing zu RT. Freier physischer Entwickler-/Recovery-Zugang.

Nachweis / offen: isolierter P1-Betrieb, spätere Negativtests für Auth/Rollen/Keys und manipulierte Bundles; sichere Aktivierung/Deaktivierung, Recovery und Performance. Keine Safety-Zertifizierung.

<a id="source-page-28"></a>

<!-- ARCHITEKTURBASELINE  /  28 -->

## Systemzustände und Hardware-Contract

### AR35 – System State Machine

F: verteilte hierarchische Zustandsautomaten, RT bleibt unabhängig von Linux.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Zentral | RK3576 bestimmt alle Zustände. Einfach, Linux-Ausfall gefährdet RT-Verfügbarkeit. |
| B ★ Hierarchisch | Lokale MPU-/App-Automaten mit aggregiertem Systemzustand. Explizite Zustands- und Failure-Contracts. |
| C Voll dezentral | Peer-to-peer Koordination ohne zentrale Managementinstanz. Robust, hohe Komplexität bei Konsistenz. |

Favorisierung: B: zentrale Engineering-Sicht, lokale Autorität und definierte Recovery; Zeitmaster-Wahl getrennt.

Contract: OFF/BOOT/SELFTEST/READY/RUN/DEGRADED/UPDATE/SHUTDOWN/FAULT als Kandidaten. App-Lifecycle separat; GNSS/Time/Logging/Link-Quality orthogonal. Power-Off 60 s weiterloggen, dann kontrolliert abschalten. Erlaubte Übergänge und Trigger dokumentieren.

Nachweis / offen: Linux-Ausfall, RT-Reboot, Time-Failover, Linkpartition, SSD voll, CAN Bus-off, App-Overrun, Stromausfall; Degradation statt undefinierter Zustände, keine stillen Datenlücken.

### AR36 – Hardware Interface Contract

F: drei individuelle Carrier auf Mainboard; P1 SBCs/Kabel; RT-Modulstandard und separater Linux-Modulstandard. O: konkrete Stecker/Pins.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Individuelle Stecker | Jedes Board anders. Einfacher erster Aufbau, wenig Austauschbarkeit. |
| B ★ RT-Standard + Linux-Modul | Beide RT-Carrier identisch; eigener Linux-Carrier. Standardisierte Versorgung, Ethernet, Sync, CAN, Reset/Boot/Debug und Identifikation. |
| C Universal-Slot | Ein gemeinsamer Steckertyp für alle Compute-/I/O-Module. Maximale Flexibilität, hohe Pin-/Signalintegritätskosten. |

Favorisierung: B; P1 beweist elektrische und logische Schnittstellen, P2 friert sie nach Pinmux-Review ein.

Contract: Power-Rails/Sequencing, Ethernet-PHY-Grenze (MAC/RMII oder PHY/MDI), CAN-Transceiver-Platzierung, PPS/RTC, Flash/Reset, Presence/ID, GND/Shield, ESD/EMV, Thermik und mechanische Keying-Definition. 8–60 V langfristig auf Mainboard.

Nachweis / offen: Pinmux, Schaltplan, Strom/Signalintegrität, Connector-Rating, sichere Austauschbarkeit ohne Hot-Plug-Annahme; konkrete Stecker und Rail-Spannungen offen.

<a id="source-page-29"></a>

<!-- ARCHITEKTURBASELINE  /  29 -->

## Build, Release und Performance-Contract

### AR37 – Build & Release Architecture

F: reproduzierbare Builds, eindeutige Artefakt- und Lizenzprovenienz.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Manuell | Hersteller-SDKs lokal, Skripte, manuelle Release-Stände. Bring-up schnell, schwer reproduzierbar. |
| B ★ Gepinnter CI-Build | Modulare Repositories/Monorepo nach Bestand, gepinnte SDKs/Compiler/Dependencies, CI mit SIL, gehashte Artefakte (Signatur optional) und SBOM. |
| C Hermetische Build-Plattform | Bazel/Nix o. ä. als vollständiges Buildsystem. Hohe Reproduzierbarkeit, aufwendige Vendor-SDK-Migration. |

Favorisierung: B; C nur bei belegtem Nutzen. Bestehendes Repo nicht unnötig neu strukturieren.

Contract: Commit/Toolchain/SDK/Config-Hash, ABI-/Schema-Version, App-/Firmware-Artefakte, Testreport, Lizenz/NOTICE und SBOM. Cross-Build für A7/ARM64 und Host. Keine Secrets in Repo oder Release.

Nachweis / offen: Clean checkout→Build→SIL→Bundle; reproduzierbare oder eindeutig attestierte Artefakte, Dependency-Audit; Vendor-Blob-Redistribution prüfen.

### AR38 – System Performance Contract

F: 4 User-Kerne, CAN-Deadline, Logging-Extrema und Schnittstellen. O: gemessene Kapazitätsregion.

| Variante | Ansatz und Trade-off |
| --- | --- |
| A Einzelmaxima | Jede Schnittstelle separat benchmarken. Schnell, verdeckt Wechselwirkungen. |
| B ★ Lastprofile + Admission | Kombinierte zulässige Lastprofile mit CPU/RAM/Wire-/SSD-/Deadline-Budgets und Ressourcenprüfung vor Deploy. |
| C Vollständiger Worst Case | Alle Maxima gleichzeitig und ohne Einschränkung garantieren. Unnötig teuer, bei variablen User-Workloads nicht allgemein möglich. |

Favorisierung: B. RT-User-Kerne und native CAN-Deadline haben Vorrang. Zusatz-CAN und nicht zugelassene Logging-/Measurement-Profile begrenzen.

Contract: Vier CAN FD 1/4 Mbit/s, BRS/DLC8, Volllast, RX→lokaler/remote Store ≤500 µs, null Verlust im spezifizierten Profil; 32.768×1 Hz und 1.024×2 kHz, Mischlasten; 100-µs-Timestamp, 35/70 % Link-Ziel. WCET/Jitter, Burst, Puffer, Fehler und 1G-Download dokumentieren.

Nachweis / offen: G1–G9 plus kombinierte Lastmatrix, reale Wire-Rate, 8-Mbit/s separat, 60-s-Power-Off, Zeit-Failover. Messmethode, Dauer, Fehlerkriterien, Konfidenz und Limitations veröffentlichen.

<a id="source-page-30"></a>

<!-- ARCHITEKTURBASELINE  /  30 -->

## Standards und Open-Source-Kandidaten

F: Wiederverwendung vor Eigenbau, sofern technische Eignung und Lizenz passen. Konkrete Bibliotheken noch nicht freigegeben.

| Standard / Kandidat | Einsatz, Nutzen und offene Prüfung |
| --- | --- |
| XCP / A2L [6–10, 12] | XCPlite (MIT laut Projekt), a2lfile/a2ltool (MIT/Apache-2.0); DAQ, Calibration, A2L-Generator und Parser. B als erster PoC: intern + native Extensions. RTOS-Port, Event-/Page-Semantik, Lizenz der konkreten Revision. |
| ASAM CDF / CDFX [13] | XML-basierter Kalibrierdaten- und Metadatenaustausch. CDF als Dataset-Repräsentation oder Export prüfen; Branches, Transaktionen, Hashes, History und Migration ggf. in Manifest/Extensions. asamint [14] (GPL-2.0 laut Repo) als Evaluierungskandidat, nicht ungeprüft einbetten. |
| ASAM MDF4 [15] | MDF4 nativ, 4.2 als Startkandidat / 4.3 nach Writer-/Reader-Nachweis. mdflib (MIT) als C++-Kandidat [16], asammdf (LGPL-3.0) als Python-Referenz [17]. Session-Rekonstruktion, Recovery und Durchsatz validieren. |
| FMI 2/3 [18] | Offener Standard der Modelica Association, kein ASAM-Standard. FMU Model Exchange/Co-Simulation; FMPy und Reference FMUs als SIL-Kandidaten (BSD-Lizenzen laut Projekt, Revision prüfen). Keine pauschale RT-Eignung von FMUs. |
| FMI-LS-XCP [19] | Layered Standard zur XCP-/A2L-Anbindung von FMUs. Interessant für identische Kalibrierung in SIL und Fahrzeug; tool-/versionsabhängig evaluieren. |
| DBC / BLF / ASC | DBC-Import/Export und CAN-Rohdaten-Interop erhalten. Library, Spezifikations- und Redistribution-Rechte je Format separat prüfen. |

### Lizenz- und Auswahl-Gate

Permissive Lizenzen (MIT/BSD/Apache) bevorzugen. LGPL/GPL nicht pauschal ausschließen, aber Linkage, Distribution und konkrete Pflichten vor Integration prüfen. ASAM-Spezifikationen, Schemata und Beispieldateien haben eigene Nutzungs-/Weitergaberechte [20]; eine MIT-Implementierung ersetzt diese Rechte nicht. FMI-Spezifikation und Code separat von FMU-Modelllizenzen prüfen. Pinning, SPDX/SBOM, NOTICE, Lizenztext und Transitivabhängigkeiten vor Produktrelease. Keine proprietäre Toolpflicht.

### Ergänzende Quellen (Abruf 06.12.2026)

[12] XCPlite technische Dokumentation: https://github.com/vectorgrp/XCPlite/blob/master/docs/xcplib.md

[13] ASAM CDF: https://www.asam.net/standards/detail/cdf/

[14] asamint: https://github.com/christoph2/asamint

[15] ASAM MDF: https://www.asam.net/standards/detail/mdf/

[16] mdflib: https://github.com/ihedvall/mdflib

[17] asammdf: https://github.com/danielhrisca/asammdf

[18] FMI: https://fmi-standard.org/ ; https://github.com/CATIA-Systems/FMPy ; https://github.com/modelica/Reference-FMUs

[19] FMI-LS-XCP: https://modelica.github.io/fmi-ls-xcp/main/

[20] ASAM License Terms: https://www.asam.net/license

<a id="source-page-31"></a>

<!-- ARCHITEKTURBASELINE  /  31 -->

## Entscheidungsstand und nächste Gates

Rev. 1.6 • AR01–AR56 und IR01–IR13 entschieden; konkrete ICD-Entwürfe und Machbarkeitsnachweise bleiben offen.

| AR | Stand nach Review | Nächster Schritt |
| --- | --- | --- |
| 21 | F: A+B; C Ausbau; eigener Blockeditor X | App-Manifest, Loader/ABI-PoC |
| 22–23 | F: SDK + Advanced HAL, VS Code; Fixed Priority | ABI, Rust, RTOS/Loader/Scheduler |
| 24 | F: Standard + Erweiterungen, eindeutiges Modell | Catalog-/Standard-Mapping-PoC |
| 25 | F: optionale Function Library, User-Code frei | Referenz-Apps und Testbibliothek |
| 26 | F: Shared Memory + binäres Ethernet-IPC | Wire-Format/Shared-Memory-Test |
| 27 | F: XCP/A2L + Extensions; lokal/zentral | XCPlite, CDF-Interop und Lizenz |
| 28 | F: Projekt + Manifest + lokale Indexdatenbank | Versionierung und Migration |
| 29–30 | F: Bundles/Vollimage; MDF4 nativ | Deployment/Recovery; MDF4-PoC |
| 31 | F: SysInspect-Analyse, Acquisition Manager/LAN-Multicast | API/Reader/Replay-Backlog |
| 32–33 | F: native SIL + FMI, gemeinsamer Tool-Core | Host-SDK, Toolchain, FMU-PoC |
| 34–35 | F: Security A → optional B; lokale Automaten | Trust Boundary, Failure-Contract |
| 36 | F: RT-Standard + Linux-Modul; Pins offen | P1-Pinmux/elektrische Matrix |
| 37–38 | F: gepinnter CI-Build/kombinierte Lastprofile | Repro-Builds, Benchmarks |

### Entwicklungsreihenfolge (ergänzend zu G0–G9)

Modulares Monorepo, gemeinsame Contracts, Software und Hardware-PoCs parallel. MIP-001 Rev. 1.1 definiert M00–M07, fünf Workstreams, 63 WPs, 18 PoCs und erste Tranche. Multi-ECU erst nach M07; CANView separat. P1-AMP/Pinmux und Library-Eignung bleiben technische Gates.

### Änderung gegenüber Rev. 1.5

GA-002 ergänzt AR49–AR56: Instrumentierung, DBC/TX/Routing, Conditioning/Fallback, Capture-Konsistenz, Readback/Provisioning, Session-Lifecycle, Host-Telemetry und Display-Templates. IR01–13 unverändert (S. 40–42). Details S. 43–46; ICD-001 Rev. 0.5.

<a id="source-page-32"></a>

<!-- ARCHITEKTURBASELINE  /  32 -->

## GA-001 · Datenpfade und Engineering

F = durch Nutzer bestätigt; Z = neuer Auslegungsentwurf; O = offen

| ID | Verbindlicher Contract |
| --- | --- |
| GAP01 / F | SysAdmin-Layouts steuern ausschließlich ephemere Measurement-Abos. Kein Schreiben an Loggingtable oder Telemetrie-Konfiguration durch Öffnen, Schließen oder Editieren eines Layouts. Änderungen dieser Konfigurationen nur über explizite separate Operationen. |
| GAP01 / F | Admission: RT, vorhandene zugesagte Logging-/Telemetrieprofile und Pflichtinformationen haben Vorrang. Zusatzabos werden bei fehlender Kapazität abgelehnt oder mit explizit angezeigter geringerer Rate angeboten. Kein stilles Drosseln laufender Aufzeichnung. Replikation/Capture nur bei identischer Semantik deduplizieren. |
| GAP02 / F | Common Engineering Core ist eine in jedes Tool eingebundene Library, kein globaler PC-Daemon. Der SysInspect Acquisition Manager kann als expliziter Relay im Streckennetz dienen; ECU verwaltet individuelle SysAdmin-Sessions und gemeinsame Capture-Ressourcen. |
| GAP03 / F | SysInspect: maximale Analysefläche; Acquisition Manager und DataBrowser separat; globaler LOCAL/LIVE-Modus (Hotkey T), pro Display explizit überschreibbar. Beweglicher Channel Browser, per Graph-Kontext aufrufbar. Condition Lights, echte Multi-Y-Achsen, Drag-and-drop, Properties und Context Menus. |
| GAP05 / F | Greenfield: kein Migrationsmapping aus PICU_A100/STM/RPi, keine Altlayout- oder DLG2-Kompatibilität. Standardformate DBC/A2L/CDF/MDF4 bleiben; spätere native Dataset-/Schema-Migration bei Softwareupdates bleibt Pflicht. |

### Datenpfad- und Ressourcengrenzen

| Pfad | Autoritative Konfiguration | Verbraucher |
| --- | --- | --- |
| RT | App-/Deployment-Abhängigkeiten | User-Code |
| Storage | Explizite Loggingtable + Pflichtsatz | MDF4 |
| Telemetrie | Explizite Telemetrieraten; ein Fahrzeugstream | SysInspect Acquisition Manager → LAN-Multicast → Abonnenten |
| Measurement | Client-Layout/Subscription | SysAdmin: individuelle Sessions; Downlink optional gruppiert |
| XCP DAQ | Externe DAQ-Konfiguration | XCP-Client |

GAP-Review war historisch/konzeptionell, ohne Zugriff auf aktuellen DataLogger-Worktree. Die Entscheidungen gelten unabhängig davon. Keine erzwungene Migration oder Wiederverwendung des Alt-Codes.

<a id="source-page-33"></a>

<!-- ARCHITEKTURBASELINE  /  33 -->

## GA-001 · Runtime und Logging

Bestätigte funktionale Erweiterungen; konkrete Mechanismen sind ICD-Entwürfe.

| ID | Verbindliche Funktion / Abgrenzung |
| --- | --- |
| GAP04 / F | Eine Trigger-Engine für Power, User-Code, Parameter, CAN, virtuelle Signale, Engineering, Zeit, Fehler, GNSS und externe CAN-Taster. Start/Stop/Status/Clear/Trigger, konfigurierte Pre-/Post-Trigger, Re-Trigger und Zustandsübergänge. Loggerzustand als normale Systemsignale. |
| GAP06 / F | Native CAN-Engine mit TX, DBC Encoding, periodisch/event, Counter/CRC, Gateway, Raw-Zugriff und Restbus/Stimulation. Keine Abhängigkeit von einem externen CAN-Tool. AR40 bestätigt. |
| GAP07 / F | Parameter-Overrides und Signalstimulation sind bestätigt. Original, effektiver Wert, Herkunft, Gültigkeit und Aktivierungs-/Freigabeereignis erhalten. Kein unbemerkter permanenter Commit. |
| GAP08 / F | App-State, persistente State-Regionen, Cold-/Warmstart, Replay-Checkpoints und versionierte Restore-/State-Migration. Von Calibration und Signal Store logisch getrennt. AR41 konkretisiert. |
| GAP09 / F | Jede Loggingtable enthält einen obligatorischen Systemkanalsatz und Kernereignisse. User kann diese nicht aus der Aufzeichnung entfernen; Rate/Umfang werden als Systemprofil definiert. Kein separater vollständiger Flight Recorder als Pflicht. Diagnose bei deaktiviertem Logging separat zu entscheiden. |
| GAP11 / F | SDK liefert Alter, Source-Time, lokale Verfügbarkeit/Latenz, Zeitqualität und kohärente Snapshots direkt für Regler. Latest, Source-Groups und begrenzte Historie/Resampling; keine falsche Synchronität aus Latest-Werten. |

### Obligatorischer Systemkanalsatz – Entwurf

Obligatorisch: Boot/Reset, Watchdog, Deadline Miss, CAN-RX/TX/Overflow/Bus-Off, Queue/RAM/CPU, Zeitqualität/Masterwechsel, Loggingstatus/Drops, Versorgung/Batterie, Calibration/Deployment, initiale Manifeste und Dataset-Checkpoints. Periodische Health-Daten zunächst 1–10 Hz; Fehler/Transaktionen eventbasiert. Konkrete Kanal-IDs, Raten und Eventbudgets nach Messung.

Systemkanäle und Eventbursts werden zusätzlich zum garantierten User-Logging-Budget reserviert; kein Abzug von 32.768 User-Kanälen bzw. 2,048 MSa/s. Gesamtauslegung einschließlich Pflichtsatz und Rohdaten nachweisen.

<a id="source-page-34"></a>

<!-- ARCHITEKTURBASELINE  /  34 -->

## GA-001 · Kapazität und Zeitmetrik

GAP10/11: bestätigte Erhöhung der Signalverwaltung, getrennte Limits und Timing-Contract.

| Ressource | Wert / Status |
| --- | --- |
| Verwaltete Signale | 65.536 (4 MiB je vollständige 64-B-Kopie), F; separates Logginglimit. |
| Gleichzeitig geloggte Signale | 32.768 User-Signale bei 1 Hz; 1.024 × 2 kHz; Pflichtkanäle zusätzlich. |
| Aggregierte Sample-Rate | 2.048.000 User-Samples/s; System-/Eventlast separat reservieren und nachweisen. |
| Parameter | 32.768 Parameter (F als Auslegungsziel); Arrays/Maps separat nach Bytes budgetieren. |
| App-/Task-/Event-/Subscription-Limits | 256 Apps, 1.024 Tasks, 128 Loggingtables, 512 Trigger, 16 Engineering-Clients; 64 Geräte/Projekt später. Math Channels im Signalbudget. F als Auslegungsziele. |
| Runtime-Index | D: u16 0…65535 vollständig nutzbar; kein reservierter 0xFFFF-Slot, Gültigkeit separat. SDK-Handle u32, UUID128 persistent. |
| RT-RAM | 16 MiB vorläufig; kompakter Hot Store, separate Metadaten und selektive Mirrors; 64 B nur Rechenannahme. |

### Timing-Semantik für User-Code (D)

| Messgröße | Definition |
| --- | --- |
| Source timestamp | Physischer Erfassungszeitpunkt, falls bekannt. RX-Ende und Producer-Zeit als gesonderte Metrik; Domain/Epoch/Quality. |
| Available timestamp | Zeit, zu der dekodierter Wert im lokalen User-Store verfügbar wurde. |
| Source-to-store latency | Available − Source; nur bei bekannter Erfassungszeit und kompatibler Zeitbasis. RX-Ende → Store separat (≤500 µs). |
| Age at read | Task-Zeit − Source; enthält zusätzlich Wartezeit bis zur Ausführung. |
| Timing uncertainty | Unsicherheit der Uhrabbildung; bei unzuverlässiger Zeit kein fingierter Wert. |
| Coherence | Gemeinsames Ereignis bzw. Snapshot-Zeit, keine Behauptung gleichzeitiger physischer Messung. |

P1: Timing-API ohne Netz-/Storage-Wait; Metadaten bevorzugt pro Signal lokal. 100 µs Logging-Auflösung bleibt unabhängig von feiner interner Zeit. RAM- und Laufzeitkosten werden vermessen.

<a id="source-page-35"></a>

<!-- ARCHITEKTURBASELINE  /  35 -->

## AR39–48 · Variantenreview (1/2)

Freigegebene Architekturvarianten; technische Nachweise und konkrete Schnittstellen bleiben offen.

### AR39 – Signal Lifecycle & Stimulation

A: Nur direkte Reads/Overrides.  B: Typisierte Source-Selection, begrenzte Historie und separate Parameter-Overlay-Transaktionen.  C: Allgemeiner dynamischer Datenflussgraph mit beliebiger Live-Umverdrahtung.

F: B. Original/effective getrennt, gleiche ID; Overrides mit Priorität, Ownership, Scope, TTL und Audit. Parameter-Overlay getrennt vom Dataset. Timing-API direkt lokal.

Offen / Nachweis: Override- und Timing-API, Gruppen-/Snapshot-Semantik; Normalbetrieb und Testbetrieb.

### AR40 – CAN Communication Engine

A: User-Code sendet alle Frames selbst.  B: Generierter RX/TX-Codec, zyklische/eventbasierte TX-Engine plus Raw-API und Gateway.  C: Vollständig frei programmierbare Restbus-Middleware auf Systemkernen.

F: B + Raw-Zugriff aus A. Native DBC-Codecs, TX-Scheduler, Counter/CRC, Gateway, Restbus und Stimulation ohne externe Projektabhängigkeit.

Offen / Nachweis: TX-Deadline, Arbitration, Burst-Last, Loop-Schutz, Sendefreigaben; vier User-Kerne schützen.

### AR41 – Application State

A: App verwaltet alles selbst.  B: Deklarierte State-Regionen + versionierte Checkpoints + optionale App-Serialisierung.  C: Vollständige Prozess-/RAM-Snapshots.

F: B + freie Eigenverwaltung. Deklarierte State-Regionen, asynchrone Persistenz, Cold/Warm/Replay, explizite Schema-Migration; keine Pointer persistieren.

Offen / Nachweis: Checkpoint-Frequenz und RAM/NVM-Budget, atomare Writes, Restore-/Failure-Policy.

### AR42 – Acquisition & Multi-Client

A: Direkte unabhängige Clients ohne gemeinsame Library.  B: Gemeinsame eingebettete Library, ECU-seitige Session-/Subscription-Verwaltung.  C: Globaler PC-Hintergrunddienst als Broker.

F: B mit SysInspect-Multicast-Relay im LAN, individuellen SysAdmin-Sessions, bedarfsgerechtem Downlink-Sharing und paralleler Calibration. Multi-ECU erst nach Fahrzeugtests.

Offen / Nachweis: Client disconnect, Lease expiry, Konflikte, Download-Resume; Admission ohne Recording-Änderung.

### AR43 – Engineering UX

A: Starre Tool-Layouts.  B: Dockbare unabhängige Displays/Layouts mit globalem Modus und Display-Override.  C: Eigener generischer visueller Plugin-/Low-Code-Editor.

F: B. Docking, Workspaces, Multi-Monitor, verknüpfte Displays, Hotkeys, Custom Displays. Keine Low-Code-Entwicklung.

Offen / Nachweis: T-Hotkey, Channel Browser, Drag/drop, Mehrfach-Y, Condition Lights, Layout-Persistenz, Multi-Monitor.

<a id="source-page-36"></a>

<!-- ARCHITEKTURBASELINE  /  36 -->

## AR39–48 · Variantenreview (2/2)

Freigegebene Architekturvarianten; technische Nachweise und konkrete Schnittstellen bleiben offen.

### AR44 – Session & Vehicle Management

A: Dateipfade plus manuelle Tags.  B: Portable Session-Bundles und rekonstruierbarer Projektindex, Track-/Lap-/Driver-Metadaten.  C: Zentrale Online-Datenbank.

F: B. Offline-first; GNSS/externes Lap-Event/manuell, Zeit-/Distanzachse, portable Session mit Software-/Dataset-Artefakten oder auflösbaren Referenzen.

Offen / Nachweis: Track-/Lap-Definition, Richtungs-/Hystereseprüfung, fehlende GNSS-Daten, Export inklusive Hash-Referenzen.

### AR45 – Diagnostics & Profiling

A: Nur Pflichtkanäle der Loggingtable.  B: Pflichtkanäle plus bedarfsgesteuertes bounded Trace/Profiling und lokaler Crash-Kontext.  C: Permanent vollständiger unabhängiger Flight Recorder.

F: B. Pflichtsatz plus optionales Profiling/Trace; persistenter Crash-Kontext optional, kein zweiter Voll-Logger.

Offen / Nachweis: Per-App Trace, WCET/CPU/Queue/Latency, Debug ohne globalen Halt soweit möglich, Overhead-Budget.

### AR46 – External Device Integration

A: Nur DBC plus User-Code.  B: DBC, versionierte Geräteprofile und optionale Adapter für XCP/UDS und CAN-I/O.  C: Proprietäres universelles Geräteprotokoll.

F: B. Basis DBC, standardisierte Gerätebeschreibungen, keine zwingende proprietäre Gegenstelle.

Offen / Nachweis: Discovery/Capabilities, Timeout/Fault/Units, TX/RX-Budgets; UDS-/XCP-Client Umfang offen.

### AR47 – Automated Test Framework

A: Separate manuelle Tests je Target.  B: Gemeinsamer skriptbarer Runner mit Host/SIL/HiL-Backends und bestehenden Testframeworks.  C: Vollständig eigene grafische Test-/Simulationssprache.

F: B. pytest/CTest/Cargo als Kandidaten; Testmanifest, virtuelle Zeit, reale Messpunkte und reproduzierbare Reports.

Offen / Nachweis: Artefakte, Seeds, Fault Injection, Test-Abbruch, HiL-Fixtures und sichere Bench-Sendefreigabe.

### AR48 – Platform Capacity Contract

A: Ein gemeinsames Limit für alle Objekte.  B: Getrennte Kapazitäten und Admission je Datentyp, Task, RAM, CPU, Bus, Logging und Measurement.  C: Vollständig dynamische Kapazitäten ohne feste Limits.

F: B. 65.536 verwaltete Signale; 32.768 User-Loggingkanäle, 1.024×2 kHz, Systemreserve zusätzlich. Separate Objektlimits gemäß S. 34.

Nachweis: Kapazitätsgrenzen, Boundary-/Overload-Tests und Zusatzbudget für Pflichtkanäle. 64 Geräte je Projekt als spätere Multi-ECU-Ausbaustufe.

<a id="source-page-37"></a>

<!-- ARCHITEKTURBASELINE  /  37 -->

## AR39–41 · Freigegebene Runtime-Details

F = bestätigte Funktion; D/Z = Implementierungsentwurf bzw. Auslegung; Hardware-Nachweise offen.

### AR39 · Signal Lifecycle & Stimulation

Native Source Selection: Originalquelle bleibt verfügbar; effektiver Wert mit Source-ID, Quality, Zeit, Age, Latenz und Unsicherheit. Manual, Generator, Replay, Simulation, Freeze und Fault Injection; Parameter-Overlays typisiert, getrennt vom gespeicherten Dataset, mit Bounds/Dependencies und atomarer Aktivierung. Noise Injection optional.

Gültigkeit: einmalige Task-Ausführung, Zeitlimit, Session, expliziter Release, geplante Systemzeit oder Bedingung. Priorität und Ownership deklarieren; gleichrangige Konflikte ablehnen. Neustart deaktiviert Overrides standardmäßig; persistente Testprofile nur explizit. Read-Timed und Group-Read ohne Netzwerk-Wait. Physische Erfassung, RX-Ende, Store-Verfügbarkeit und Read-Zeit getrennt; unbekannte Capture-Zeit als ungültig markieren.

### AR40 · Native CAN Communication Engine

RX: FIFO-Drain, Hardware-/validierter Timestamp, Filter, DBC-Decode, Timeout/Quality. TX: Raw-API, generierter Codec, Cyclic/On-Change/Event/Triggered/Response/Burst/Replay/Gateway, Phase, Deadline, Missed-Release-Policy und TX-Monitoring. Counter-/CRC-Regeln, Multiplexing, proprietäre Callback-Algorithmen und Bus-Off-Recovery konfigurierbar.

Geplanter Release, Controller-Übergabe und reale Busübertragung getrennt erfassen. Bus-Arbitration kann TX-Deadline verhindern; Analyse des Busprofils inkl. fremder Teilnehmer. Gateway mit Filter, Remap, Ratenlimit und Loop-Schutz. Komplexe Restbusmodelle auf User-Kernen nur als explizit deployte Apps; Systemdienste nicht auf User-Kerne auslagern.

### AR41 · Application State

Optional deklarierte State-Regionen: Temporary, Volatile, Retained, Persistent, Replay und Diagnostic; Calibration separat. Retained nur solange RAM erhalten bleibt. App darf State selbst verwalten. Asynchrone Persistenz aus begrenztem konsistentem RAM-Snapshot; on-demand, periodisch, change/event, shutdown, session oder pre-deployment. Lokale NVM und zentrale NVMe als Kandidaten; Storage-Latenz nie im RT-Pfad.

Checkpoint mit App-ID, Schema, Softwarehash, Zeit/Epoch, Länge, Sequenz und CRC; Restore/Migration oder Coldstart. Verteilte Replay-Checkpoints müssen kohärent sein; reproduzierbarer Replay benötigt Inputs, Kalibrierung, Startzustand und relevante Trigger/Nondeterminismus-Informationen.

<a id="source-page-38"></a>

<!-- ARCHITEKTURBASELINE  /  38 -->

## AR42 · Telemetrie und Measurement

F: eigenständige Datenpfade; keine globale PC-Dienstinstanz.

### SysInspect · ein Fahrzeugstream, viele Empfänger

Der SysInspect Acquisition Manager empfängt genau einen regulären, Loggingtable-Telemetrieraten entsprechenden Stream pro Fahrzeug und verteilt ihn im Streckennetz als LAN-Multicast. Weitere SysInspect-Instanzen abonnieren die Gruppe, statt jeweils eine zusätzliche Funkverbindung zum Fahrzeug aufzubauen. Der Acquisition Manager ist eine explizite Funktion einer SysInspect-Instanz, kein zwingender globaler Hintergrunddienst.

Alle Empfänger erhalten dieselbe Telemetrieauswahl, Sequenzen, Quellzeiten und Quality. Lokale Displayfilter ändern weder den Stream noch die Fahrzeugkonfiguration. Ein Beitritt oder Austritt im LAN verändert nicht die Fahrzeuglast. Stream-/Catalog-Generation und Lücken sind erkennbar. Relay-Wechsel, Discovery, Rejoin, Multicast-fähiges Netz und optionaler Unicast-Fallback sind Implementierungs-/Testaufgaben; Fallback darf keine zusätzlichen unkoordinierten Fahrzeugstreams öffnen.

### SysAdmin · individuelle Engineering-Sessions

Jeder Benutzer besitzt eine eigenständige bidirektionale Fahrzeugverbindung mit eigener Session, Layout-Subscriptions, Commands, Acknowledgements und Fehlerzuständen. Übertragung ausschließlich der für die gerade aktiven Layouts benötigten Messsignale (plus notwendiger Metadaten/Status). Verschiedene Layouts benötigen oft verschiedene Signalgruppen und Raten.

Downlink-Sharing ist optional: Capture-Deduplizierung nur bei gleicher Quelle, Ereignis-, Zeit- und Sampling-Semantik; identische Streams oder Teilgruppen können gemeinsam verteilt werden, wenn dies Bandbreite spart. Individuelle Daten und Control-Responses bleiben der Session zugeordnet. Keine globale Union aller Layouts an alle Clients, keine Kopplung an SysInspect-Multicast.

### Ressourcen- und Ausfallgrenzen

MDF4-Storage läuft lokal und unverändert, auch bei Ausfall eines Engineering-Clients, Relays oder Funklinks. RT und zugelassene Logging-/Telemetrieprofile vor zusätzlichen Measurement-Abos. Fehlende Reserve: explizites Rate-Angebot oder Reject, keine stillen Änderungen. Separat budgetieren: Fahrzeug-Uplink, interner Capture, Relay-LAN und Client-Verarbeitung. Multicast zunächst auf geeignetes LAN begrenzen; kein Routing über Mobilfunk vorausgesetzt.

<a id="source-page-39"></a>

<!-- ARCHITEKTURBASELINE  /  39 -->

## AR42 · Parallele Calibration und Rollout

F: flüssiges paralleles Engineering am selben System; konkrete Lease- und Transaktionsmechanismen als D im ICD.

### Parallele Bedienung ohne ECU-weite Sperre

Mehrere Engineers sollen gleichzeitig am selben Fahrzeug arbeiten können, z. B. Reglerparameter bearbeiten und thermische Grenzen, Drehzahlen oder Pumpensollwerte anpassen. Reads/Measurement bleiben parallel; nur tatsächlich kollidierende Schreiboperationen werden koordiniert.

Optional kurze Edit-Lease auf den aktuell ausgewählten Parameter oder die tatsächlich betroffene Map/Curve; sichtbar für andere Benutzer, erneuerbar während Bearbeitung, automatische Freigabe bei Disconnect/Timeout. Auswahl allein darf nicht dauerhaft sperren. Optimistische Revision je Objekt bzw. relevanter Konsistenzgruppe auch ohne Lease. Unabhängige Edits auf verschiedenen Parametern dürfen nicht an einer globalen Dataset-Revision scheitern.

Bei Abhängigkeiten mehrere betroffene Parameter als atomare Transaktion prüfen und aktivieren. Kein stilles Last-Writer-Wins. Konflikte mit aktuellen Werten/Revisionen melden; explizit neu lesen, vergleichen und erneut anwenden. Persistenter Dataset-Commit getrennt von Live Apply/Override. History zeichnet Actor/Session, alte/neue Werte und tatsächliche Aktivierungszeit auf; ohne Security ist die Identität nicht authentifiziert.

### Rollout: zuerst Single-ECU

P1 und erste Fahrzeugtests: eine logische VCLP-ECU mit drei internen MPUs, mehrere Engineering-Clients, parallele Calibration, lokale Storage- und gemeinsame Telemetrieverteilung. Keine Anforderung an mehrere VCLP-ECUs in dieser Phase.

Multi-ECU-Fahrzeugprojekte sind ein bestätigtes späteres Ausbauziel, erst nach erfolgreichen Single-ECU-Fahrzeugtests. Geräte-ID, Catalog-/Deployment-Generation, Capabilities und logische Endpunkte von Anfang an sauber kapseln. Erst danach mehrere Geräte gleichzeitig verbinden, geräteübergreifende Datenzuordnung, Zeitkorrelation, Deployment/Calibration-Orchestrierung und Ressourcenplanung implementieren. Keine Multi-ECU-Implementierung als P1-Blocker.

### Abnahme

Ein Fahrzeugstream bei mehreren LAN-Empfängern; unterschiedliche SysAdmin-Layouts ohne zusätzliche unbenötigte Signale; gleicher Capture optional geteilt; Relay-/Client-Ausfall ohne Loggingverlust; disjunkte Edits gleichzeitig erfolgreich, kollidierende Edits erkannt, atomare Dependency-Transaktion, Lease-Timeout. Unter kombinierter Last messen.

<a id="source-page-40"></a>

<!-- ARCHITEKTURBASELINE  /  40 -->

## Implementation Readiness – Datenpfade und Performance

IR01–IR13 vollständig bestätigt; technische Auslegungswerte und Nachweise bleiben offen.

| ID / Wahl | Verbindlicher Entscheid | Nachweis / Folge |
| --- | --- | --- |
| IR01 · B | Vorallokierte Hot Values, selektive Mirrors, Timing/Catalog/Override/History separat. 65.536 logische Signale, kein Zwang zur Vollkopie. Value und Timing müssen dieselbe Publikation beschreiben. | Grenzindex 65535, kohärente Reads, RAM/Cache und Zeitkosten messen; 16 MiB vorläufig, kein festes 64-B-Slot-Versprechen. |
| IR02 · B + Gruppierung aus C | FAST32 8 B, EXT64 16 B; TIMED32, GROUP und EVENT bei Bedarf. Compiler wählt nach Consumer-Semantik; Source-/RX-Zeit und Quality nicht erfinden. | Golden Vectors, Versions-/Epochwechsel, Verlust/Reorder, MTU und Wire-Budget. TIMED32-Layout erst nach Review. |
| IR03 · B | Konfigurierbare maximale Batchzeit je Stream, getrennte RT/Bulk-Pfade. 500 µs RX-Ende bis lokaler/Remote-User-Store bleiben; Reglerketten separat. | Maximalwert unter kombinierter Last, Queue-/Wire-Zeit und Frameblockierung messen. Budget 50+40+100+130+50+30+100 µs nur Entwurf. |
| IR04 · B + C zur Fahrzeugvalidierung | Vier native CAN FD 1/4 Mbit/s, DLC8 100 % ohne Drops; kurze Frames, DLC64, Signalanzahl, Gateway/TX, Fehler und aktive User-Workloads gezielt stressen. 8 Mbit/s und SPI separat. | Externe Referenz, lokale und Remote-Latenz max. 500 µs im vereinbarten Profil, keine stillen Drops; reale Buslast/Frame-Mix dokumentieren. |
| IR05 · B | Hybrid-Puffer früh in P1 evaluieren; RAM-only begrenzter Einstieg. 60 s Pre/Post und Power-off, 32.768 User-Kanäle / 2,048 MSa/s plus Systemreserve bleiben. Keine stille Kürzung. | 60-s-Fenster bei zugelassenem Profil, Segment-Pinning, Schreibstalls, Power-Cut, Wiederherstellung und Pflichtdaten prüfen. |

<a id="source-page-41"></a>

<!-- ARCHITEKTURBASELINE  /  41 -->

## Implementation Readiness – Runtime und Machbarkeit

IR01–IR13 vollständig bestätigt; technische Auslegungswerte und Nachweise bleiben offen.

| ID / Wahl | Verbindlicher Entscheid | Nachweis / Folge |
| --- | --- | --- |
| IR06 · B | Application Descriptor zuerst; statische Host-/ARM-Referenz, C/C++ und Rust früh parallel. ELF-Loader danach; Advanced HAL bleibt möglich. | ABI-Layout/Targets, FPU, Lifecycle, bounded Unload, fehlerhafte Apps; Rust- und Loader-PoCs vor Target-Freeze. |
| IR07 · B | Immutable lokale Snapshots, objektbezogene Revisionen, Dependency-Readset, optionale Edit-Leases; koordinierte Aktivierung und Journal/Reconcile. Alle CAL01–27 Pflicht. | Disjunkte Edits parallel, Konflikte sichtbar, Task-Grenze, Partition/Crash und History; keine bedingungslose verteilte Atomizität. |
| IR08 · B | MDF4 nativ; 4.2 Startkandidat / 4.3 nach Nachweis. mdflib Kandidat, unabhängiger Reader. Keine universelle Formatabstraktion, kein DLG2/Legacy. | 32.768×1 Hz und 1.024×2 kHz, Raw CAN, Events, Quality, Checkpoints, Recovery, paralleler Download. |
| IR09 · B | Drei logische MPUs, vier User-Kerne, gemeinsame Runtime-Contracts, virtuelle Uhr/Bus/Netz. Referenzfahrzeug mit Dynamics, Traction, Thermal, Energy. FMI statt eigener umfassender Modellsprache. | Reproduzierbarer Host-Workflow, Fault Injection und Replay. Kein physischer WCET-Nachweis durch SIL. |
| IR10 · B | Reale SKU/Pinout, AMP, zwei CAN + zwei MAC je RT, PPS/Timer/Debug/Watchdog und Linux-Peripherie gleichzeitig verifizieren. P2 vorbereiten, nicht einfrieren. | G1–G4 plus Pinmux-/Rail-/SI-Freigabe; Fahrzeug-Gate G9 separat. |

<a id="source-page-42"></a>

<!-- ARCHITEKTURBASELINE  /  42 -->

## Implementation Readiness – Entwicklungsorganisation

IR01–IR13 vollständig bestätigt; technische Auslegungswerte und Nachweise bleiben offen.

| ID / Wahl | Verbindlicher Entscheid | Nachweis / Folge |
| --- | --- | --- |
| IR11 · C | Ein VCLP-Repository, unabhängige Build-Targets, explizite Abhängigkeiten und gemeinsame Contracts. CANView vollständig separat. | Clean checkout/build, dependency boundaries, gepinnte SDK/Libs und dokumentierte Lizenzen. |
| IR12 · C | Host/Core/SIL/Engineering und kritische Hardware-PoCs früh parallel. Gemeinsame Schnittstellen; Integration bei M04. Multi-ECU erst nach M07. | M01/M02 funktional, M03 real; kein Weiterreichen unbewiesener Timing-Annahmen. |
| IR13 · C | Fünf Workstreams, 63 geplante WPs, 18 PoCs, M00–M07. Maschinenlesbare WP-Verträge, Abhängigkeiten, Tests und Evidence; agentische Umsetzung mit Review. | Traceability, DAG, funktionale und Target-Abnahme getrennt; kein Pass ohne Nachweis. |

### Dokumenthierarchie und Gates

IRR-001 Rev. 1.1 enthält Varianten und Nachweise; MIP-001 Rev. 1.1 ist der Planungscontract. WP- und Test-Manifeste sind noch keine Implementierung. G0–G9 bleiben maßgeblich; M00–M07 sind Integrationsmilestones. Keine Änderung der Hardwareanforderungen, keine Legacy-Migration und keine CANView-Abhängigkeit.

<a id="source-page-43"></a>

<!-- ARCHITEKTURBASELINE  /  43 -->

## GA-002 · AR49–AR50

F: Variante B bestätigt am 06.12.2026 · technische Implementierungsentwürfe siehe ICD-001 Rev. 0.5

### AR49 – User-Code Instrumentation

Zwei Deklarationswege, ein kanonischer Catalog. C/C++-Makros und Rust-Attribute/-Makros exportieren Signale, Parameter, State und Tasks samt Typ, Einheit, Owner und Capabilities. Stabile UUIDs bleiben bei Rename/Rebind erhalten; Konflikte blockieren den Build. Optionales Naming-Profil mit Linter, keine verpflichtenden Präfixe.

GAP 23, 24, 33 · ICD-01/02/12 · WP1.01, WP1.02, WP1.03, WP1.05, WP4.05

Varianten: A – Catalog First; B – Catalog First + Code First (freigegeben); C – Nur Code First.

### AR50 – DBC & Communication Management

Projektbezogene DBC-Registry mit Import/Replace/Enable/Disable/Remove, Bus- und Local-Node-Zuordnung, Force RX/TX, Ignore, Signal-Overrides, Rebuild und Diagnose. TX Message State erhält nicht bearbeitete Signalwerte; Routing und Sendefreigaben werden atomar lokal aktiviert und zurückgelesen. Raw Logging unabhängig von DBC und Decode-Filtern; Advanced Raw/HAL bleibt möglich.

GAP 25, 26, 27 · ICD-01/05/09/12 · WP1.02, WP1.03, WP1.11, WP4.07

Varianten: A – Einfacher DBC-Import; B – Registry, TX State und Routing Manager (freigegeben); C – Universeller grafischer Kommunikationseditor.

Auditbasis: Riddick-ulous/DataLogger, main 6c0b2e6 (10.02.2026), MCU_Sim 0d14dcf (21.06.2026); Software/docs und SoftwareV2/docs, ausgewählte Runtime-/SysAdmin-Tests. Kein Testlauf, kein vollständiger Zeilen-Audit, Juli-Stand nicht sichtbar.

<a id="source-page-44"></a>

<!-- ARCHITEKTURBASELINE  /  44 -->

## GA-002 · AR51–AR52

F: Variante B bestätigt am 06.12.2026 · technische Implementierungsentwürfe siehe ICD-001 Rev. 0.5

### AR51 – Signal Conditioning & Fallback

Optionale Gain/Offset/Kennlinien-/Filterfunktionen mit normalen Calibration-Datasets; User-Code darf eigene Verarbeitung bereitstellen. Invalid, Keep Last, Default, Application Fallback und Degradation explizit konfigurieren. Reale Signale werden nie still durch synthetische Daten ersetzt; Ersatzwert, Herkunft, Alter und Quality bleiben sichtbar. Producer-, Capture- und Fresh-Sample-Raten getrennt darstellen; Sample-and-hold erlaubt.

GAP 28, 29, 30 · ICD-01/02/07/08 · WP1.04, WP1.12, WP3.02, WP4.05

Varianten: A – Alles im User-Code; B – Optionale native Korrektur- und Fallback-Funktionen (freigegeben); C – Universeller Signal Processing Graph.

### AR52 – Capture Consistency

Eine Signalpublikation entsteht einmalig beim Producer; Consumer sind keine Quellen. Identische Publikation hat konsistente Originalwerte, Source-Time, Source-Quality und Sequenz; lokale Age-/Link-Quality getrennt. Unabhängige Consumer-Raten und Capture-Ereignisse bleiben zulässig. Simulationswerte/Rauschen einmalig im virtuellen Fahrzeug erzeugen.

GAP 31 · ICD-01/03/04/08/12 · WP1.04, WP3.02, WP3.11, WP5.03

Varianten: A – Unabhängige Consumer-Sampler; B – Gemeinsame Producer-/Capture-Semantik (freigegeben); C – Globaler synchroner Capture-Takt.

<a id="source-page-45"></a>

<!-- ARCHITEKTURBASELINE  /  45 -->

## GA-002 · AR53–AR54

F: Variante B bestätigt am 06.12.2026 · technische Implementierungsentwürfe siehe ICD-001 Rev. 0.5

### AR53 – Project Synchronization & Device Provisioning

Aktive und persistente Fahrzeugstände komponentenweise lesen, vergleichen, bewusst pullen/pushen und kompatible Änderungen mergen. Kein implizites Überschreiben lokaler Working Copies; inkompatible Handles/A2L-Adressen nicht nutzen. Geräte provisionieren, Identität/Netz konfigurieren, Selftest/Recovery/Factory Reset separat. Quellcode auf ECU nicht verpflichtend; verfügbare Binärartefakte und referenzierte Quellen unterscheiden.

GAP 32, 38 · ICD-07/09/11/12 · WP3.06, WP3.12, WP4.03, WP4.07

Varianten: A – Push-only; B – Readback, Project Compare und Provisioning (freigegeben); C – Verpflichtender Projektserver.

### AR54 – Session & Storage Lifecycle

Session Library mit Latest/Missing/Auto-Download, Wiederaufnahme, Manifest-/Hash-Verifikation, Deduplication, explizitem Remote Delete, Retention und Index-Rebuild. Persistente Run-Nummer und konfigurierbares Display-/Dateinamenschema zusätzlich zu UUID; kein globaler Samplecounter. Automatisches Löschen standardmäßig aus; Downloads pausieren Onboard Logging nicht.

GAP 34, 35 · ICD-08/12 · WP3.05, WP3.09, WP4.08, WP4.09

Varianten: A – Manuelle Dateiverwaltung; B – Session Library, Transferstatus und Retention (freigegeben); C – Verpflichtender Messdatenserver.

<a id="source-page-46"></a>

<!-- ARCHITEKTURBASELINE  /  46 -->

## GA-002 · AR55–AR56

F: Variante B bestätigt am 06.12.2026 · technische Implementierungsentwürfe siehe ICD-001 Rev. 0.5

### AR55 – Host Telemetry Recording

SysInspect Acquisition Manager kann den bereits empfangenen Fahrzeugstream manuell, automatisch oder ereignisgesteuert als MDF4 aufzeichnen. Kein zusätzlicher Fahrzeugstream, kein Einfluss auf Onboard Logging. Originalzeit, Sequenzen, Lücken und verfügbare Metadaten erhalten; Telemetry Recording eindeutig vom vollständigen Onboard-Bundle unterscheiden und korrelieren.

GAP 36 · ICD-08/10/12 · WP3.09, WP3.10, WP4.08, WP4.09

Varianten: A – Nur Live-Anzeige; B – Optionales PC-seitiges MDF4-Recording (freigegeben); C – Verpflichtendes permanentes PC-Recording.

### AR56 – Display Templates & Composite Widgets

Versionierte Display-Templates, verschachtelte Gruppen, parametrisierte Signalbindungen, Instanz-Properties, Conditions und projektübergreifende Bibliothek. Für SysAdmin und SysInspect soweit sinnvoll; Measurement-Abos aus aktiven Bindings ableiten. Kein grafischer Algorithmus-Editor; keine Änderung von Loggingtable oder Telemetrieprofil durch Layouts.

GAP 37 · ICD-12 · WP4.04, WP4.05, WP4.10

Varianten: A – Einzelne unabhängige Displays; B – Deklarative wiederverwendbare Templates (freigegeben); C – Universeller grafischer Low-Code-Editor.

Unverändert: Greenfield, CANView separat, Multi-ECU nach M07, keine neuen Hardwaregarantien. MIP-001 Rev. 1.1 ordnet REG-01–24 bestehenden WPs zu.

## Approved supplement · 2026-12-09

AR05/06/07/21–24/26/39 and AR45/48/GAP09 are supplemented by the approved runtime, publication and logging decisions. See [approval and traceability](../verification/architecture-approval-2026-12-09.md).
