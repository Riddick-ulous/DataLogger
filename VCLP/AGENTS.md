# VCLP – Arbeitsanweisungen für Entwicklungsagenten

Geltungsbereich: `VCLP/`. Dieses Paket enthält Spezifikation, Planung und erste Host-Referenzimplementierungen. Target-Firmware und Hardwareverifikation stehen noch aus.

## Quellen und Freigabe

Lies `README.md`, die vier vollständigen Markdown-Spezifikationen in `architecture/text/`, das zutreffende WP-Manifest und dessen Testspezifikationen. Die AR-/IR-Register dienen der Navigation; bei Konflikten zwischen bestätigten Anforderungen, Entwürfen und Planungsmanifests nicht eigenmächtig Anforderungen ändern. Spätere freigegebene Entscheidungen ersetzen ältere widersprechende Entscheidungen. Ungeklärte Widersprüche als Blocker/ADR dokumentieren. F = bestätigt, D/Z = Entwurf/Ziel, O/TBD = offen, X = außerhalb Scope. Keine Verifikation behaupten, ohne Nachweis.

## Vorgehen

1. Repository-Status und vorhandenen Zielbranch prüfen; VCLP-only Änderungen. Keine Änderungen an Legacy, CANView oder `main`/`MCU_Sim`.
2. `python validate_plan.py` aus `VCLP/` ausführen; Ergebnisse protokollieren.
3. WP5.01 (Development Infrastructure) zuerst; `architecture/tranche_01.json` definiert Startprioritäten, keine starre Vollabschlussreihenfolge. Prüfe Abhängigkeiten und benötigte Teil-Contracts vor jedem WP. Parallel WP2.01–2.04 nur soweit Hardware tatsächlich verfügbar ist.
4. Pro WP Scope und Out-of-scope festhalten, Schnittstellen/ABI respektieren, passende Tests implementieren, ausführen und Report mit Commit/Target/Toolchain/Artefakten sichern. Ein WP nur nach Definition of Done schließen; Host-Pass und Target-Hardware-Pass getrennt. Keine Testspezifikation als ausgeführter Test behandeln.
5. Keine unkontrollierten Cross-WP-Änderungen. Toolchains/Libs pinnen; Lizenz/SBOM überprüfen. Bei hardwareabhängigen Risiken zuerst PoC und Messnachweis. Vier exklusive User-Kerne, 500-µs-Vertrag und unabhängiges Logging nicht still abschwächen.
6. Neue Entscheidungen/Abweichungen als ADR dokumentieren; Manifeste und Testreferenzen synchron halten; Planvalidator erneut ausführen. Status mit tatsächlichem Testreport aktualisieren, nicht blind auf `done` setzen.

## Grenzen

Greenfield; kein DLG2-Reader/Writer, keine CANView-Integration, kein Multi-ECU vor erfolgreicher Single-ECU-Fahrzeugvalidierung M07. MDF4 nativ, zentrale Semantik mit einheitlichem Catalog, keine stillen Änderungen von Logging/Telemetrie durch SysAdmin-Layouts. Security-NONE nur isoliertes Vertrauensnetz. NanoPi M5 optionaler, noch nicht validierter P1-Kandidat, kein Ersatz der Architekturentscheidung.

## Autonome Umsetzungssitzungen

Eine allgemeine Aufforderung wie „Implementierung fortsetzen“ startet eine
mehrere Arbeitspakete umfassende Sitzung. Nach einem erfolgreichen Test,
Commit, Push oder WP-Schritt unmittelbar das nächste abhängigkeitssichere
Vorhaben auswählen. Nicht wegen eines grünen Testlaufs oder eines einzelnen
erledigten Schritts zurückgeben. Ziel sind bei verfügbarem Ausführungsbudget
etwa 30–60 Minuten produktive Entwicklungsarbeit; keine Wartezeit oder
wiederholten Tests zur künstlichen Verlängerung einbauen.

Vor der Umsetzung aktuellen HEAD, Arbeitsbaum, Architektur/ICD, WP-Verträge,
Abhängigkeiten und Statusbericht prüfen und mindestens fünf konkrete,
abhängigkeitssichere Aufgaben identifizieren. Hardwareunabhängige Arbeiten
priorisieren. Pro Inkrement relevante Anforderungen und Tests prüfen,
implementieren, verifizieren, den Status mit tatsächlichem Nachweis
aktualisieren und einen kleinen, überprüfbaren WP-Commit auf
`vclp-development` erstellen. Am Sitzungsende Regressionen ausführen und
verifizierte Änderungen pushen; `main` weder ändern noch mergen.

Fehlende Hardware, externe Geräte oder offene Architekturentscheidungen
präzise als Blocker erfassen und mit unabhängigen Aufgaben fortfahren.
Komplexe ABI-, AMP-, IPC-, RT- und verteilte Calibration-Entscheidungen für
vertiefte Prüfung markieren; freigegebene Verträge nicht eigenmächtig
ändern. Target-Leistung nicht aus Host-Tests ableiten. Akzeptanzkriterien
nicht abschwächen und ungetestete Fälle nicht als bestanden markieren.

Eine Sitzung endet erst, wenn das Ausführungs- oder Kontextbudget knapp wird,
das angestrebte Zeitfenster erfüllt ist, keine weitere abhängigkeitssichere
Arbeit existiert, ein projektweiter Blocker jede sinnvolle Arbeit verhindert
oder eine Fortsetzung gegen die freigegebenen Grenzen verstoßen würde.
Vor Abschluss finalen HEAD, vollständige und teilweise WPs, tatsächlich
ausgeführte Tests, offene Hardware-Nachweise und nächste Tranche im
persistentem Statusbericht festhalten.

## Coding Standard

Für neuen und geänderten First-Party-Code gilt [CODING_STANDARD.md](CODING_STANDARD.md).
Korrektheit, Verständlichkeit, überprüfbare Grenzen und Wartbarkeit haben Vorrang vor spekulativer Optimierung. Freigegebene RT-, Speicher- und Performanceanforderungen bleiben verbindlich. Legacy nur lesen und im bestätigten Architekturrahmen wiederverwenden. Abweichungen nicht eigenmächtig genehmigen.

Für den automatisierten AutoWorker gelten dessen engeren Controller-Policies zusätzlich: genau ein Implementierungskontext pro Arbeitspaket, keine direkten Commits oder Pushes nach vclp-development, getrennte Hybrid- und Local-Only-Branches, bestätigte Architekturentscheidungen als Voraussetzung, neue Entscheidungen als pfadbezogene Holds. Die obigen Anweisungen zu direkten Commits/Pushes gelten weiterhin für den bisherigen manuell gesteuerten Entwicklungsprozess, nicht für den AutoWorker.

## Implementation maturity and architecture ownership

Before selecting a development task, check `architecture/component-classification.md`.
Prefer integration of existing product components over parallel implementations.
Do not optimize prototypes beyond their explicitly defined experimental purpose,
or derive new product requirements from benchmark implementation details.
Temporary Host limits do not define mandatory Target architecture. Do not add a
second implementation of an existing product responsibility without a documented,
approved reason. Optimize against approved requirements, not arbitrary intermediate
metrics. Keep implementation classification independent from qualification status.

The approved 500 microsecond requirement is CAN RX-end to local or remote User
Store availability under its specified physical CAN load. It does not impose that
cadence on asynchronous MDF serialization or SSD persistence. Preserve the RT
requirement and report acquisition timing separately from scheduler deviations,
Capture admission, bulk transport, writer throughput, drain, persistence and recovery.
