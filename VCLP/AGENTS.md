# VCLP – Arbeitsanweisungen für Entwicklungsagenten

Geltungsbereich: `VCLP/`. Dieses Paket enthält die Spezifikation und Planung, noch keinen Firmware-/Produktcode.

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
