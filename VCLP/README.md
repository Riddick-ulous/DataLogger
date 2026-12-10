# VCLP – Vehicle Compute & Logging Platform

Git-freundlicher Planungsstand vom 06.12.2026. **Host-Referenzimplementierung im Aufbau.** Alle 56 AR- und 13 IR-Entscheidungen sind bestätigt; technische Entwürfe, PoCs und Verifikation sind nicht automatisch freigegeben bzw. erledigt. Alle 63 Work Packages sind geplant.

## Einstieg

1. `AGENTS.md` lesen.
2. `python validate_plan.py` (Python 3.9+; auf Windows ggf. `py -3 validate_plan.py`).
3. Architektur und ICD lesen, anschließend MIP und `architecture/tranche_01.json`.
4. WP5.01 starten; alle weiteren WPs anhand ihrer Abhängigkeiten und konkret freigegebener Teil-Contracts bearbeiten. Kein Hardware-Pass aus SIL ableiten.

## Host-Build und Nachweise

- [Native strukturierte Calibration](architecture/verification/DR-native-structured-calibration.md) mit freigegebenen Pfaden, SDK-Vorschlag und Abnahmen.

- [Build und CI](ci/README.md) mit gepinnten Host-Tools und reproduzierbarem Testaufruf.
- [Implementierungsstand](architecture/verification/README.md) mit Akzeptanztests, Grenzen und Ergebnissen.
- [Offene Hardware-Nachweise](hardware/p1/BLOCKERS.md).
- [Hardware-Wissensbasis](docs/README.md) mit lokalen Datenblättern, Schaltplänen, Handbüchern und Beispielcode-Links.

## Dokumentation (einzige Textfassungen; Originalrevisionen unverändert)

| Dokument | Revision | Datei |
| --- | --- | --- |
| VCLP-ARCH-001 | 1.6 | [Architekturbaseline](architecture/text/VCLP_Architekturbaseline_Rev1.6.md) |
| VCLP-ICD-001 | 0.5 | [Interface Control Documents](architecture/text/VCLP_ICD_Rev0.5.md) |
| VCLP-IRR-001 | 1.1 | [Implementation Readiness Review](architecture/text/VCLP_IRR_Rev1.1.md) |
| VCLP-MIP-001 | 1.1 | [Master Implementation Plan](architecture/text/VCLP_MIP_Rev1.1.md) |

Die Markdown-Dateien enthalten alle nichtleeren Body-Absätze und Tabellen der Word-Quellen; zwei Abbildungen wurden als Mermaid übertragen. Originalseiten sind als `source-page-NN` verankert; die inhaltlichen Seitenverweise beziehen sich auf die Originaldokumente, nicht auf die Markdown-Anzeige. Die Konvertierung ändert keine Anforderungen. Quellen-Prüfsummen und Umfang: [conversion_manifest.json](architecture/conversion_manifest.json).

## Maschinenlesbare Planung

- `architecture/work_packages/`: 63 WP-Manifeste (Scope, Abhängigkeiten, Deliverables und Tests).
- `architecture/test_specs/`: Testfälle je WP; `ga002_regressions.json` enthält zusätzlich die 24 Regressionen als Register (nicht als zweite unabhängige Testzählung).
- `architecture/ar_decision_index.json`: navigierbare Auszüge AR01–AR56; Details in ARCH und ICD, AR49–56 außerdem in `ar49_56_decisions.json`.
- `architecture/ir_decisions.json`, `pocs.json`, `milestones.json`, `tranche_01.json`: bestätigte Readiness-Entscheidungen und Planung.
- `architecture/ga002_audit.md`: Repository-Audit und Referenzen. `hardware/board_profiles/`: unverifizierte Board-Kandidaten.
- `validate_plan.py`: prüft Planung und Referenzen, nicht die Produktimplementierung.

## Einbindung in DataLogger

ZIP so entpacken, dass `VCLP/` auf Repository-Wurzelebene liegt. Zielbranch `vclp-development` (Basis `main` sofern Branch noch nicht existiert). Bereits vorhandenen Branch und Dateien vor dem Kopieren prüfen; keine fremden Änderungen überschreiben. Keine Änderungen an Legacy-Verzeichnissen, kein Merge nach main/MCU_Sim. CANView separat, keine Legacy-Migration, Multi-ECU erst nach M07.
