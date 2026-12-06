# GA-002 – Repository Gap Analysis

Audit: main `6c0b2e620fdeea8322f3bd671b1d2e86f39d662d` (10.02.2026), MCU_Sim `0d14dcfc6c853a9d39591bab8c0caa80c7177ff2` (21.06.2026). Beide Dateibäume inventarisiert, Dokumente und ausgewählte Quell-/Testdateien geprüft, kein Testlauf, Juli-Stand nicht sichtbar. Keine Legacy-Migration.

## AR49 – User-Code Instrumentation
GAP 23, 24, 33; B bestätigt.

Zwei Deklarationswege, ein kanonischer Catalog. C/C++-Makros und Rust-Attribute/-Makros exportieren Signale, Parameter, State und Tasks samt Typ, Einheit, Owner und Capabilities. Stabile UUIDs bleiben bei Rename/Rebind erhalten; Konflikte blockieren den Build. Optionales Naming-Profil mit Linter, keine verpflichtenden Präfixe.

WP: WP1.01, WP1.02, WP1.03, WP1.05, WP4.05

## AR50 – DBC & Communication Management
GAP 25, 26, 27; B bestätigt.

Projektbezogene DBC-Registry mit Import/Replace/Enable/Disable/Remove, Bus- und Local-Node-Zuordnung, Force RX/TX, Ignore, Signal-Overrides, Rebuild und Diagnose. TX Message State erhält nicht bearbeitete Signalwerte; Routing und Sendefreigaben werden atomar lokal aktiviert und zurückgelesen. Raw Logging unabhängig von DBC und Decode-Filtern; Advanced Raw/HAL bleibt möglich.

WP: WP1.02, WP1.03, WP1.11, WP4.07

## AR51 – Signal Conditioning & Fallback
GAP 28, 29, 30; B bestätigt.

Optionale Gain/Offset/Kennlinien-/Filterfunktionen mit normalen Calibration-Datasets; User-Code darf eigene Verarbeitung bereitstellen. Invalid, Keep Last, Default, Application Fallback und Degradation explizit konfigurieren. Reale Signale werden nie still durch synthetische Daten ersetzt; Ersatzwert, Herkunft, Alter und Quality bleiben sichtbar. Producer-, Capture- und Fresh-Sample-Raten getrennt darstellen; Sample-and-hold erlaubt.

WP: WP1.04, WP1.12, WP3.02, WP4.05

## AR52 – Capture Consistency
GAP 31; B bestätigt.

Eine Signalpublikation entsteht einmalig beim Producer; Consumer sind keine Quellen. Identische Publikation hat konsistente Originalwerte, Source-Time, Source-Quality und Sequenz; lokale Age-/Link-Quality getrennt. Unabhängige Consumer-Raten und Capture-Ereignisse bleiben zulässig. Simulationswerte/Rauschen einmalig im virtuellen Fahrzeug erzeugen.

WP: WP1.04, WP3.02, WP3.11, WP5.03

## AR53 – Project Synchronization & Device Provisioning
GAP 32, 38; B bestätigt.

Aktive und persistente Fahrzeugstände komponentenweise lesen, vergleichen, bewusst pullen/pushen und kompatible Änderungen mergen. Kein implizites Überschreiben lokaler Working Copies; inkompatible Handles/A2L-Adressen nicht nutzen. Geräte provisionieren, Identität/Netz konfigurieren, Selftest/Recovery/Factory Reset separat. Quellcode auf ECU nicht verpflichtend; verfügbare Binärartefakte und referenzierte Quellen unterscheiden.

WP: WP3.06, WP3.12, WP4.03, WP4.07

## AR54 – Session & Storage Lifecycle
GAP 34, 35; B bestätigt.

Session Library mit Latest/Missing/Auto-Download, Wiederaufnahme, Manifest-/Hash-Verifikation, Deduplication, explizitem Remote Delete, Retention und Index-Rebuild. Persistente Run-Nummer und konfigurierbares Display-/Dateinamenschema zusätzlich zu UUID; kein globaler Samplecounter. Automatisches Löschen standardmäßig aus; Downloads pausieren Onboard Logging nicht.

WP: WP3.05, WP3.09, WP4.08, WP4.09

## AR55 – Host Telemetry Recording
GAP 36; B bestätigt.

SysInspect Acquisition Manager kann den bereits empfangenen Fahrzeugstream manuell, automatisch oder ereignisgesteuert als MDF4 aufzeichnen. Kein zusätzlicher Fahrzeugstream, kein Einfluss auf Onboard Logging. Originalzeit, Sequenzen, Lücken und verfügbare Metadaten erhalten; Telemetry Recording eindeutig vom vollständigen Onboard-Bundle unterscheiden und korrelieren.

WP: WP3.09, WP3.10, WP4.08, WP4.09

## AR56 – Display Templates & Composite Widgets
GAP 37; B bestätigt.

Versionierte Display-Templates, verschachtelte Gruppen, parametrisierte Signalbindungen, Instanz-Properties, Conditions und projektübergreifende Bibliothek. Für SysAdmin und SysInspect soweit sinnvoll; Measurement-Abos aus aktiven Bindings ableiten. Kein grafischer Algorithmus-Editor; keine Änderung von Loggingtable oder Telemetrieprofil durch Layouts.

WP: WP4.04, WP4.05, WP4.10

## Quellen
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/SoftwareV2/docs/ARCHITECTURE.md
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/SoftwareV2/docs/IMPLEMENTATION_STATUS.md
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/SoftwareV2/docs/MANUAL.md
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/Software/docs/projectdescription.txt
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/SoftwareV2/sysadmin/tests/test_dbc_can_workspace.py
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/SoftwareV2/sysadmin/tests/test_channel_catalog_live_layout.py
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/SoftwareV2/projects/PICU_A100/firmware/runtime/can_processing/tx_message_state.py
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/SoftwareV2/projects/PICU_A100/firmware/runtime/can_processing/parameter_store.py
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/SoftwareV2/projects/PICU_A100/firmware/runtime/tests/test_can_phase5_e2e.py
- https://github.com/Riddick-ulous/DataLogger/blob/0d14dcfc6c853a9d39591bab8c0caa80c7177ff2/SoftwareV2/projects/PICU_A100/firmware/runtime/tests/test_network_receiver_paths.py
- https://github.com/Riddick-ulous/DataLogger/commit/6c0b2e620fdeea8322f3bd671b1d2e86f39d662d
