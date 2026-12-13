# VCLP – Vehicle Performance Engineering & SysInspect

## Phase 1 – Technical Inventory & Capability Assessment

**Review-Stand: 13. Dezember 2026 | Read-only Repository Review | Revision 0.1**

Ich habe beide Repositories über GitHub auf Quellcodeebene untersucht, einschließlich der MATLAB-Berechnungskerne, ausgewählter App-Designer-Anwendungen, der internen XML-Struktur des Simulink-Modells, binärer MAT-Dateien, realer Messdaten, der aktuellen SysInspect-Implementierung, der Function Library und der relevanten VCLP-Architekturverträge.

Die wichtigste Erkenntnis vorweg: **Die Baltic-Racing-Lap-Time-Simulation enthält wesentlich mehr wiederverwendbare Substanz als nur einen Rundenzeit-Solver.** Gleichzeitig besitzt VCLP bereits mehrere der mathematischen, datenbezogenen und infrastrukturellen Grundlagen, die für eine integrierte Vehicle Performance Engineering Workbench erforderlich sind.

Eine isolierte Portierung der MATLAB-Anwendung wäre daher aus meiner Sicht nicht zielführend. Besonders interessant ist die Konsolidierung der vorhandenen physikalischen Modelle mit den bestehenden VCLP-Funktionen und dem SysInspect Data Engine.

Die nachfolgende Bestandsaufnahme ist ein erster umfangreicher, aber noch nicht vollständig abgeschlossener Review. Ich unterscheide ausdrücklich zwischen vorhandenem Quellcode, historischen Testergebnissen, geplanten Funktionen und tatsächlich validierten Modellen.

---

# 1. Repository Baseline

## 1.1 Untersuchte Revisionen

| Repository        | Branch                             | Tatsächlich ermittelter HEAD               |
| ----------------- | ---------------------------------- | ------------------------------------------ |
| DataLogger        | `vclp-development`                 | `0596f14038644ca0fb6f1b427fb6bc21c2343f5e` |
| DataLogger        | `vlcp-functionlibrary-development` | `a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493` |
| DataLogger        | `vclp-functionlibrary-integration` | `0ab9dce5cb29b9aa64de23a1c3b3139e328c4ac2` |
| DataLogger        | `MCU_Sim`                          | `0d14dcfc6c853a9d39591bab8c0caa80c7177ff2` |
| DataLogger        | `main`                             | `6c0b2e620fdeea8322f3bd671b1d2e86f39d662d` |
| Baltic Racing LTS | `main`                             | `afa9f8a0e540b7373e5c339d98a2bef4362e25a8` |
| ClusterManager    | `phase2-modular-management`        | `f3cbf1a75549f68ec392381976df2f613d8dfae4` |

Der aktuelle VCLP-HEAD liegt zwei Commits vor deinem angegebenen Stand. Die Differenz betrifft ausschließlich:

`VCLP/hardware/p1/RK3506-IBN03-04-REGISTER.md`

Damit ergibt sich aus diesen beiden zusätzlichen Commits keine Änderung der hier betrachteten Engineering-Software.

Die rekursiven Repository-Inventare umfassen 315 Git-Tree-Einträge bei Baltic Racing LTS und 668 bei VCLP. Die historischen DataLogger-Branches enthalten jeweils über 14.000 Einträge, allerdings zu einem erheblichen Teil eingecheckte Python-Umgebungen.

Quellstände: [Baltic Racing LTS](https://github.com/baltic-racing/Lap_Time_Simulation/tree/afa9f8a0e540b7373e5c339d98a2bef4362e25a8) · [VCLP](https://github.com/Riddick-ulous/DataLogger/tree/0596f14038644ca0fb6f1b427fb6bc21c2343f5e) · [Function Library](https://github.com/Riddick-ulous/DataLogger/tree/a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493)

## 1.2 Zusammenfassung der zentralen Ergebnisse

| Funktionsbereich                | Baltic Racing LTS                                 | VCLP                                                                      | Konsequenz                                            |
| ------------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------- | ----------------------------------------------------- |
| Lap-Time-Solver                 | Umfangreich implementiert                         | Nicht nachgewiesen                                                        | Bestehenden Solver als Referenz erhalten              |
| Zeitbasierte Fahrzeugsimulation | Simulink-Prototyp                                 | Virtual ECU, kein entsprechendes physikalisches Plant-Modell nachgewiesen | Dynamischen Solver ergänzen                           |
| Reifenphysik                    | MF5.2 Pure/Combined Slip                          | Kinematische Reifenfunktionen in FL06                                     | Sehr hohes Konsolidierungspotenzial                   |
| Fahrzeugparameter               | Umfangreiche MAT-Setups                           | Catalog und Calibration Infrastructure                                    | Gemeinsames Vehicle Parameter Model sinnvoll          |
| Track Engineering               | GPS-Import, Radius, Apexes, Track Analysis        | Grundlegende Datenanalyse                                                 | LTS-Algorithmen übernehmen                            |
| Energieanalyse                  | Umfangreicher historischer Ansatz                 | Numerisch klar definierte FL06-Funktionen                                 | Physikalische Modelle und Rechenprimitive kombinieren |
| Batterie                        | Strom-/SOC-/Spannungskennfelder                   | Coulomb Counting, Leistungslimits                                         | Batteriemodell überarbeiten                           |
| Fahrwerkskinematik              | Hardpoints, Rollcenter, experimentelle Berechnung | Nicht nachgewiesen                                                        | Bestehende geometrische Ansätze ausbauen              |
| Messdatenanalyse                | CSV/MAT und MATLAB-Visualisierung                 | MDF4, Live/Local, Session Library                                         | SysInspect als gemeinsame Datenbasis                  |
| Simulation Replay               | Vorhanden                                         | Teilweise vorhandene Replay-Infrastruktur                                 | Gemeinsame Replay- und Display-Funktionen             |
| Parameterstudien                | Ein- und zweidimensionale Sweeps                  | Keine entsprechende Workbench nachgewiesen                                | Vorhandenen Ansatz generalisieren                     |
| Modellvalidierung               | Reale Datensätze vorhanden                        | Test- und Provenance-Infrastruktur                                        | Quantitativen Validierungsprozess etablieren          |
| Closed-Loop-SIL                 | Nicht nachgewiesen                                | Native Host Runtime, Virtual CAN, Virtual ECU                             | Bestehende VCLP-Infrastruktur verwenden               |

---

# 2. Baltic Racing Lap Time Simulation

## 2.1 Softwarestruktur

Die LTS ist keine einzelne MATLAB-Datei, sondern eine gewachsene Engineering-Anwendung mit verschiedenen funktionalen Bereichen.

```
Baltic Racing Lap Time Simulation
│
├── MATLAB App-Designer-Anwendungen
│   ├── Vehicle Setup
│   ├── Suspension
│   ├── Drivetrain
│   ├── Aerodynamics
│   ├── Accumulator
│   ├── Track Manager
│   ├── Track Analyzer
│   ├── Telemetry Converter
│   └── Data Analysis
│
├── Simulation/
│   ├── Lap-Time-Solver
│   ├── Tire Models
│   ├── Vehicle Dynamics Functions
│   ├── Powertrain Functions
│   ├── Accumulator Functions
│   ├── Tracks/
│   ├── Tires/
│   ├── Engine Data/
│   └── Simulink Vehicle Model
│
├── Presets/
├── Setups and Results/
├── Data Inspector/
├── Tests/
│
├── Simulation Replay
├── Sensitivity Analysis
└── Reporting
```

Ein positiver Aspekt für eine spätere Migration ist, dass ein erheblicher Anteil der physikalischen Berechnungen bereits in eigenständige MATLAB-Funktionen ausgelagert wurde.

Die wesentliche Kopplung an die GUI liegt im Hauptsolver, in der Parameterbeschaffung, der Fortschrittsanzeige, dem Ergebnismanagement und der Visualisierung. Nicht alle Teilmodelle sind dadurch gleichermaßen betroffen.

---

## 2.2 Hauptsolver und numerisches Verfahren

Zentrale Quelldateien:

- [`Vehiclesim_Endurance_GUI_Version.m`](https://github.com/baltic-racing/Lap_Time_Simulation/blob/afa9f8a0e540b7373e5c339d98a2bef4362e25a8/Simulation/Vehiclesim_Endurance_GUI_Version.m) – 749 Zeilen.
- `simulationManager.m`
- `generateStartingParameters.m`
- `Simulation/initializeStartValues.m`
- `Simulation/calculateBrakepoints.m`

### Klassifikation des Solvers

Der vorhandene LTS-Solver ist ein **streckenbasierter, quasistatischer Vehicle Performance Solver mit vier radbezogenen Last- und Reifenkapazitätsberechnungen**.

Er ist kein vollständiges dynamisches Four-Wheel-Vehicle-Modell im Zeitbereich.

Die unabhängige Variable ist im Wesentlichen die Streckenkoordinate \\(s\\). Die Zeit wird aus der berechneten Geschwindigkeit rekonstruiert.

### Tatsächliche Berechnungsreihenfolge

```
Vehicle Setup
Tire Parameters
Motor Characteristics
Battery Characteristics
Track
        │
        ▼
Initialisierung und abgeleitete Fahrzeugparameter
        │
        ▼
Bestimmung der maximalen Apex-Geschwindigkeiten
        │
        ▼
Forward Pass – Beschleunigung ohne Bremsung
        │
        ▼
Backward Pass – Bremspunkte und Verzögerung
        │
        ▼
Final Forward Pass – Beschleunigung und Bremsung
        │
        ├── Radlasten
        ├── Reifenkraftgrenzen
        ├── Antrieb
        ├── Aerodynamik
        ├── Energie
        └── Batterie
        │
        ▼
Simulation Result
```

### Numerische Integration

Die longitudinale Geschwindigkeitsfortschreibung erfolgt über:

\\[ v\_{i+1}=\sqrt{v_i^2+2a\_{x,i}\Delta s_i} \\]

Die Zeit wird anschließend rekonstruiert:

\\[ t\_{i+1}=t_i+\frac{\Delta s_i}{v\_{i+1}} \\]

Die zweite Gleichung verwendet die Geschwindigkeit am Ende des Streckensegments. Das ist eine vergleichsweise einfache diskrete Approximation.

Für konstante Beschleunigung über das Segment wäre beispielsweise

\\[ \Delta t=\frac{2\Delta s}{v_i+v\_{i+1}} \\]

konsistenter. Eine Änderung dieser Gleichung darf allerdings erst erfolgen, nachdem das historische Verhalten als numerische Referenz gesichert wurde.

### Zustände und berechnete Größen

| Größe                                 | Behandlung im aktuellen Solver            |
| ------------------------------------- | ----------------------------------------- |
| Fahrzeuggeschwindigkeit               | Fortschreibung entlang der Strecke        |
| Zeit                                  | Rekonstruiert aus Weg und Geschwindigkeit |
| Gang                                  | Diskreter Zustand                         |
| Schaltvorgang                         | Zeitabhängiger diskreter Zustand          |
| Energieverbrauch                      | Akkumuliert                               |
| Rekuperierte Energie                  | Akkumuliert                               |
| Batteriekapazität                     | Fortschreibung über Strom und Zeit        |
| SOC                                   | Aus Kapazitätszustand abgeleitet          |
| Zellgruppenspannungen                 | Kennfeldbasiert                           |
| Gierrate                              | Algebraisch berechnet                     |
| Lenkwinkel                            | Algebraisch berechnet                     |
| Schwimmwinkel                         | Geometrisch approximiert                  |
| Radlasten                             | Quasistatisches Gleichgewicht             |
| Radschlupf                            | Algebraisch bestimmt                      |
| Wankwinkel                            | Algebraische Abschätzung                  |
| Fahrzeugposition                      | Durch Track vorgegeben                    |
| Raddrehzahl als Trägheitszustand      | Nicht nachgewiesen                        |
| Gierbewegung als integrierter Zustand | Nicht vorhanden                           |
| Feder-/Dämpferbewegung                | Nicht vorhanden                           |

**Wiederverwendungsentscheidung:** Der LTS-Algorithmus ist eine eigenständige, erhaltenswerte Solver-Klasse. Er sollte später neben einem zeitbasierten Solver existieren und nicht durch diesen ersetzt werden.

---

# 3. Reifenmodelle

## 3.1 Pacejka Magic Formula 5.2

Einer der wertvollsten Bestandteile der LTS sind die separaten Reifenmodellfunktionen.

| Quelldatei                         | Funktion                                   |
| ---------------------------------- | ------------------------------------------ |
| `Simulation/MF52_Fx_ps.m`          | Longitudinal Pure Slip                     |
| `Simulation/MF52_Fy_ps.m`          | Lateral Pure Slip                          |
| `Simulation/MF52_Fx_cs.m`          | Longitudinal Combined Slip                 |
| `Simulation/MF52_Fy_cs.m`          | Lateral Combined Slip                      |
| `Simulation/MF52_ALPHA_cs.m`       | Inverse Bestimmung eines Schräglaufwinkels |
| `Simulation/loadTIR.m`             | Import der TIR-Parameter                   |
| `Simulation/calculateVtirestiff.m` | Vertikale Reifensteifigkeit                |
| `Simulation/calculateDynRadii.m`   | Lastabhängiger Reifenradius                |

Die Grundstruktur entspricht dem bekannten Magic-Formula-Ansatz:

\\[ F=D\sin\left(C\arctan\left(Bx-E(Bx-\arctan(Bx))\right)\right)+S_v \\]

Die Koeffizienten sind unter anderem von der Radlast, dem Sturz und den Skalierungsfaktoren des Reifenmodells abhängig.

Die relative Radlastabweichung wird aus der nominalen Radlast bestimmt:

\\[ df_z=\frac{F_z-F\_{z,0}'}{F\_{z,0}'} \\]

Für Combined Slip werden die Pure-Slip-Kräfte mit entsprechenden Gewichtungsfunktionen kombiniert:

\\[ F_x=F\_{x,0}G\_{x\alpha} \\]\\[ F_y=F\_{y,0}G\_{y\kappa}+S\_{Vy\kappa} \\]

Die Implementierung ist damit deutlich umfangreicher als eine einfache Reibellipse oder ein konstanter Reibwert.

Quellen: [MF52 Fx Combined Slip](https://github.com/baltic-racing/Lap_Time_Simulation/blob/afa9f8a0e540b7373e5c339d98a2bef4362e25a8/Simulation/MF52_Fx_cs.m) · [MF52 Fy Combined Slip](https://github.com/baltic-racing/Lap_Time_Simulation/blob/afa9f8a0e540b7373e5c339d98a2bef4362e25a8/Simulation/MF52_Fy_cs.m)

## 3.2 Eingänge, Ausgänge und Einheiten

| Parameter                     | Aktuelle Behandlung      | Zielgröße für gemeinsame Modelle |
| ----------------------------- | ------------------------ | -------------------------------- |
| Radlast \\(F_z\\)             | N                        | N                                |
| Schräglaufwinkel \\(\alpha\\) | Grad am Funktionseingang | rad                              |
| Sturz \\(\gamma\\)            | Grad am Funktionseingang | rad                              |
| Längsschlupf \\(\kappa\\)     | Dimensionslos            | Dimensionslos                    |
| Longitudinalkraft \\(F_x\\)   | N                        | N                                |
| Lateralkraft \\(F_y\\)        | N                        | N                                |
| Reifenparameter               | MATLAB-Struktur          | Typisierter Parametersatz        |
| Reifenradius                  | m                        | m                                |

Die einheitliche Umstellung auf SI-Konventionen bietet sich insbesondere an, da FL06 bereits ein explizites Koordinaten- und Einheitenmodell verwendet.

## 3.3 Wie der LTS-Solver die Reifenmodelle tatsächlich verwendet

Die Existenz von Combined-Slip-Funktionen bedeutet noch nicht, dass der gesamte Solver einen vollständig gekoppelten Combined-Slip-Arbeitspunkt löst.

`calculateLatTireforces.m` durchsucht für die maximale Lateralkraft einen Winkelbereich von:

\\[ \alpha=0^\circ:0{,}025^\circ:12^\circ \\]

`calculateLongiTireforces.m` durchsucht für die maximale Longitudinalkraft:

\\[ \kappa=0:0{,}01:0{,}2 \\]

Damit werden die Kraftmaxima durch diskrete Abtastung bestimmt.

Im normalen Forward Pass werden die longitudinalen und lateralen Kraftkapazitäten weitgehend getrennt ausgewertet. Im neueren Backward-Braking-Verfahren werden Schräglaufwinkel an die longitudinale Kraftberechnung übergeben.

| Capability                                   | Status             |
| -------------------------------------------- | ------------------ |
| Pure Slip Fx                                 | Implementiert      |
| Pure Slip Fy                                 | Implementiert      |
| Combined Slip Fx                             | Implementiert      |
| Combined Slip Fy                             | Implementiert      |
| Radlastabhängigkeit                          | Implementiert      |
| Sturzabhängigkeit                            | Implementiert      |
| Diskrete Bestimmung maximaler Reifenkräfte   | Implementiert      |
| Vollständig gekoppelter Combined-Slip-Solver | Teilweise          |
| Dynamische Relaxation Length                 | Nicht nachgewiesen |
| Aligning Moment \\(M_z\\)                    | Nicht nachgewiesen |
| Overturning Moment \\(M_x\\)                 | Nicht nachgewiesen |
| Reifenverschleiß                             | Nicht nachgewiesen |
| Reifentemperaturmodell                       | Nicht nachgewiesen |

## 3.4 Erkannte technische Risiken

Bei der Quellcodeprüfung sind mehrere konkrete Punkte aufgefallen:

| Finding | Beobachtung                                                                                                         | Konsequenz                                             |
| ------- | ------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------ |
| TYR-01  | Fx-Funktionen verwenden innerhalb eines Terms den unverschobenen Schlupf statt des horizontal verschobenen Schlupfs | Vergleich mit unabhängiger MF5.2-Referenz erforderlich |
| TYR-02  | `LVYKA` wird aus `TIRparam.LYKA` übernommen                                                                         | Parameterzuordnung prüfen                              |
| TYR-03  | `FZMIN` und `FZMAX` werden gelesen, aber nicht konsequent als Modellgrenzen durchgesetzt                            | Gültigkeitsbereich definieren                          |
| TYR-04  | Divisionen können bei sehr kleiner oder null Radlast singulär werden                                                | Explizite Kontaktzustände erforderlich                 |
| TYR-05  | Pure- und Combined-Slip-Dateien enthalten duplizierte Gleichungen                                                   | Gemeinsamen physikalischen Kernel erwägen              |
| TYR-06  | Inverse Alpha-Berechnung verwendet eine iterative Suche ohne erkennbare harte Iterationsgrenze                      | Konvergenz und Mehrdeutigkeit untersuchen              |
| TYR-07  | Maximalwertsuche basiert auf festen Schlupfintervallen                                                              | Genauigkeit und Kosten überprüfen                      |

Das sind zunächst Ergebnisse der statischen Prüfung, keine durch Testausführung bestätigten Defekte.

### Bewertung

**Sehr hohes Wiederverwendungspotenzial.**

Die MF5.2-Funktionen sollten später als eigenständiges Reifenmodell außerhalb der SysInspect-GUI und außerhalb der eingefrorenen Function Library behandelt werden.

Damit wäre dieselbe Reifenphysik verwendbar für Lap-Time-Simulation, GGV-Diagramme, dynamische Simulation, Reifenkraftrekonstruktion, Setup-Optimierung und Reifenparameteridentifikation.

---

# 4. Fahrzeugdynamik, Radlasten und Fahrwerk

## 4.1 Radlastmodell

Die LTS berechnet Radlasten aus statischer Last, longitudinaler Lastverlagerung, lateraler Lastverlagerung und aerodynamischer Belastung:

\\[ F\_{z,j}=F\_{z,j,\mathrm{stat}} +\Delta F\_{z,j,x} +\Delta F\_{z,j,y} +\Delta F\_{z,j,\mathrm{aero}} \\]

Die longitudinale Lastverlagerung pro Rad beträgt:

\\[ \Delta F_z=\pm\frac{ma_xh\_{\mathrm{CoG}}}{2L} \\]

Das Modell ist für eine quasistatische Simulation grundsätzlich gut geeignet.

### Laterale Lastverlagerung

`calculateWheelloadLatDisp.m` unterscheidet geometrische und elastische Anteile.

Für die Vorderachse ergibt sich in der implementierten Form sinngemäß:

\\[ \Delta F\_{z,f,\mathrm{geo}}= \frac{l_r}{L} \frac{F_yh\_{\mathrm{RC},f}}{t_f} \\]\\[ \Delta F\_{z,f,\mathrm{el}}= \frac{l_r}{L} \frac{F_y(h\_{\mathrm{CoG}}-h\_{\mathrm{RC},f})}{t_f} \\]

Bei Addition kürzt sich die Rollcenter-Höhe heraus.

Das bedeutet: Die Unterteilung sieht zwar physikalisch differenziert aus, die effektive Radlastverteilung berücksichtigt in dieser Form jedoch keine unabhängige Vorder-/Hinterachs-Wanksteifigkeitsverteilung.

Damit wäre eine Setup-Optimierung über Federraten oder Stabilisatorsteifigkeiten momentan nur eingeschränkt aussagekräftig.

## 4.2 Vertikale Reifensteifigkeit

Die vertikale Reifensteifigkeit wird lastabhängig aus einem Kennfeld interpoliert:

\\[ c_z=f(F_z) \\]

Daraus ergibt sich der belastete Radius:

\\[ r\_{\mathrm{dyn}}=r_0-\frac{F_z}{c_z} \\]

Vorhandene Daten und Funktionen sind direkt für ein erweitertes Reifenmodell nutzbar.

Dabei muss später zwischen geometrischem belastetem Radius und effektivem Abrollradius unterschieden werden. Die bestehende Bezeichnung `Rdyn` alleine ist dafür nicht ausreichend.

## 4.3 Lenkungsmodell

[`calculateSteeringData.m`](https://github.com/baltic-racing/Lap_Time_Simulation/blob/afa9f8a0e540b7373e5c339d98a2bef4362e25a8/Simulation/calculateSteeringData.m) bestimmt unter anderem Lenkwinkel, Ackermann-Geometrie, Schräglaufwinkel und Gierrate.

Die Gierrate folgt direkt aus:

\\[ \dot{\psi}=\frac{v}{R} \\]

Der zentrale Lenkwinkel wird geometrisch approximiert:

\\[ \delta=\frac{L}{R} \\]

Daneben werden Einzelradlenkwinkel und eine Lenkradübersetzung berücksichtigt. In der geprüften Implementierung ist die Übersetzung 5,093 fest hinterlegt.

Das ist für eine Performance-Abschätzung brauchbar, aber kein dynamisches Lenkungsmodell mit Compliance, tatsächlichem Eigenlenkverhalten und transientem Reifenverhalten.

## 4.4 Wankmodell

`calculateRollMoment.m` enthält bereits eine Berechnung der Wankmomente und des Wankwinkels.

Die Wanksteifigkeiten sind im Quellcode fest vorgegeben:

| Achse       | Wanksteifigkeit |
| ----------- | --------------- |
| Vorderachse | 871 Nm/°        |
| Hinterachse | 864 Nm/°        |

Die Werte sollten zukünftig aus dem Fahrzeug-Setup stammen.

Außerdem wird die Querbeschleunigung innerhalb der Funktion mit \\(g\\) multipliziert, während der Hauptsolver die Querbeschleunigung bereits als \\(v^2/R\\) berechnet. Hier besteht ein konkreter Verdacht auf einen Einheitenfehler.

## 4.5 Fahrwerkskinematik

Die GUI `Suspension.mlapp` enthält tatsächlich implementierte Funktionen für Hardpoint-Verwaltung, Vorder- und Hinterachse und Rollcenter-Berechnung.

Darüber hinaus enthält:

`Simulation/SuspensionKinematicsTest.mlx`

einen experimentellen Berechnungsansatz für:

- Dreidimensionale Querlenkergeometrie.
- Hardpoints.
- Querlenkerrotation.
- Heave-Bewegung.
- Abstände und geometrische Nebenbedingungen.
- Visualisierung.

Die Live-Script-Quelldaten wurden aus dem MATLAB-Dateicontainer extrahiert und geprüft.

Eine vollständige Kopplung dieses Kinematikmodells an den Hauptsolver konnte ich nicht nachweisen.

`KinematicPointsGUI.mlapp` ist dagegen im geprüften Stand im Wesentlichen ein GUI-Gerüst ohne entsprechende eigenständige Berechnungsfunktion.

### Daraus ableitbarer zukünftiger Funktionsumfang

| Funktion               | Vorhandene Grundlage       | Erweiterung                   |
| ---------------------- | -------------------------- | ----------------------------- |
| Hardpoint Editor       | Suspension GUI             | Einheitliches Geometriemodell |
| Rollcenter             | Berechnung vorhanden       | Rollcenter Migration          |
| Camber Gain            | Geometrischer Prototyp     | Heave-/Roll-Kennfelder        |
| Bump Steer             | Hardpoints                 | Kinematische Lösung           |
| Motion Ratio           | Geometrische Grundlage     | Feder-/Dämpferübersetzung     |
| Ackermann              | Lenkungsfunktion           | Lenkwinkelabhängige Kennlinie |
| Anti-Dive / Anti-Squat | Hardpoints                 | Kraftlinienanalyse            |
| Wheel Rate             | Reifen- und Geometriedaten | Feder- und Stabilisatormodell |
| Suspension Travel      | Experimenteller Ansatz     | Kinematik und Dynamik         |
| K&C Analysis           | Teilmodelle                | Integrierte Workbench         |

Dieser Bereich ist aus meiner Sicht ein eigenständiges und sehr interessantes späteres Entwicklungsmodul.

---

# 5. Aerodynamik und Fahrwiderstände

Die Aerodynamik ist in der LTS separat implementiert.

Wesentliche Funktionen:

`calculateAeroforce.m`, `calculateVehicleResistancesForces.m`

Der Abtrieb folgt im Wesentlichen:

\\[ F\_{\mathrm{down}}= k\_{\mathrm{aero}} \left( \frac{1}{2}\rho v^2c_lA+F\_{\mathrm{constant}} \right) \\]

Der Luftwiderstand:

\\[ F\_{\mathrm{drag}}=\frac{1}{2}\rho v^2c_dA \\]

Der Rollwiderstand:

\\[ F\_{\mathrm{roll}}=k_R\sum_j F\_{z,j} \\]

Die DRS-Funktion schaltet zwischen verschiedenen Abtriebs- und Widerstandsbeiwerten um.

Die derzeitige DRS-Entscheidung erfolgt unter anderem anhand des Streckenradius. Während des Bremsvorgangs wird DRS deaktiviert.

### Reifegrad

| Feature                         | Status             |
| ------------------------------- | ------------------ |
| Quadratischer Abtrieb           | Implementiert      |
| Quadratischer Luftwiderstand    | Implementiert      |
| Aero Balance                    | Implementiert      |
| Konstanter zusätzlicher Abtrieb | Implementiert      |
| DRS                             | Implementiert      |
| Ride-Height-Aero-Map            | Nicht nachgewiesen |
| Pitch-Abhängigkeit              | Nicht nachgewiesen |
| Yaw-Abhängigkeit                | Nicht nachgewiesen |
| Windmodell                      | Nicht nachgewiesen |
| Aero-Platform-Optimierung       | Nicht nachgewiesen |

Bei der Luftdichteberechnung ist die Druckeinheit zwischen MATLAB-Solver und Simulink-Modell zu überprüfen. Der Simulink-Pfad enthält eine explizite Umrechnung mit \\(10^5\\), die im betrachteten MATLAB-Ausdruck nicht in gleicher Weise auftaucht.

**Die vorhandenen Aerodynamikfunktionen sind ein guter Ausgangspunkt für ein gemeinsames Aeromodell.** Für ein solches Modell muss die bisherige skalare Parametrisierung später um optionale multidimensionale Aero-Maps ergänzt werden können.

---

# 6. Powertrain, Bremsen und Energie

## 6.1 Antriebsmodell

Die LTS unterstützt bereits unterschiedliche Motorcharakteristiken, Übersetzungen, Getriebe, Schaltzeiten, Wirkungsgrade und unterschiedliche Motoranzahlen.

Wesentliche physikalische Beziehungen sind:

\\[ P\_{\mathrm{mech}}=M\omega \\]\\[ F\_{\mathrm{drive}}=\frac{Mi\_{\mathrm{total}}}{r\_{\mathrm{dyn}}} \\]

Die Motorkennlinie wird über MATLAB-Interpolation aus Drehmoment- und Drehzahlwerten bestimmt.

Bei einem elektrischen Antrieb wird zusätzlich die maximale Leistung begrenzt und ein Motorwirkungsgradkennfeld ausgewertet.

Vorhanden sind sowohl Verbrennungsmotor- als auch Elektromotor-Datensätze. Das ist für SysInspect interessant, weil die Engineering-Umgebung nicht auf ein einziges Antriebskonzept beschränkt werden müsste.

## 6.2 Bremsmodell

[`calculateDeceleration.m`](https://github.com/baltic-racing/Lap_Time_Simulation/blob/afa9f8a0e540b7373e5c339d98a2bef4362e25a8/Simulation/calculateDeceleration.m) verteilt eine angeforderte Bremskraft auf vier Räder und begrenzt diese anhand der jeweiligen Reifenkraftkapazität.

Die vorhandenen TC- und ABS-Zustände repräsentieren überwiegend das Erreichen einer Kraftgrenze. Sie sind nicht als zeitdynamische Regler mit Radträgheiten, Sensoren und Aktuatorbewegung implementiert.

Das ist eine wichtige Abgrenzung zur späteren Virtual ECU.

## 6.3 Rekuperation

Die LTS besitzt bereits eine Rekuperationsberechnung. Dabei wird unter anderem der Hinterachs-Radlastanteil für die Zuordnung der Bremsleistung verwendet.

Im Energiepfad existiert eine feste Begrenzung auf 16,5 kW.

Diese Begrenzung wird jedoch nicht überall konsistent auf die Batteriestrom- und Leistungsberechnung übertragen.

### Erkannte Punkte für die spätere Qualifikation

| Finding | Beobachtung                                                                                       |
| ------- | ------------------------------------------------------------------------------------------------- |
| PT-01   | Einzelradkräfte werden bei Begrenzung der Achssummenkraft nicht zwingend entsprechend korrigiert  |
| PT-02   | Brake-Bias-Berechnung enthält Ausdrücke mit offenbar gemischter Prozent- und Verhältnisdefinition |
| PT-03   | Mehrmotor-Skalierung und Zuordnung der mechanischen Leistung müssen konsistent geprüft werden     |
| PT-04   | Rekuperationslimit ist fest hinterlegt                                                            |
| PT-05   | Drehmomentindex des Wirkungsgradkennfelds besitzt keine durchgehend erkennbare obere Begrenzung   |
| PT-06   | Behandlung der Drehzahlgrenze kann einen künstlichen Zustand mit \\(a_x=0\\) erzeugen             |
| PT-07   | Schlupfrekonstruktion enthält einen Ausdruck mit fraglicher Dimensionskonsistenz                  |

Auch diese Findings sind statische Review-Ergebnisse und müssen reproduzierbar untersucht werden.

---

# 7. Batteriemodell

Das Batteriemodell ist umfangreicher, als zunächst anhand der GUI erkennbar ist.

Es verwendet tatsächliche MATLAB-Kennfelddateien für Strom, Kapazitätszustand, Zellgruppen und Spannung.

## 7.1 Vorhandene Datengrundlage

Die folgenden Dateien wurden nicht nur anhand ihres Dateinamens identifiziert. Ihre MAT-Header und enthaltenen Arrays wurden gelesen.

| Datei                                    | Enthaltene Daten        | Dimension  |
| ---------------------------------------- | ----------------------- | ---------- |
| `CorrectedDischargeInterpolated.mat`     | Strom-/Entladekennlinie | 1 × 2000   |
| `RandomizedCellData.mat`                 | `Parrallelcellgroups`   | 131 × 2    |
| `CellparametersVoltageInterpolation.mat` | `Voltage_inter`         | 301 × 1001 |
| `Emraxefficiencydata_interpolated.mat`   | `M_D_inter`             | 6001 × 161 |
| dieselbe Datei                           | `M_M_inter`             | 6001 × 161 |
| dieselbe Datei                           | `M_eff_inter`           | 6001 × 161 |

Allein diese Datenbasis ist ein guter Grund, die bestehenden Modelle als technische Referenz zu erhalten.

## 7.2 Tatsächlich implementierter Ansatz

Die Packspannung wird aus den Zellgruppenspannungen summiert:

\\[ U\_{\mathrm{pack}}=\sum\_{j=1}^{131} U_j \\]

Der Zellstrom wird aus elektrischer Leistung, Packspannung und Parallelzahl abgeleitet:

\\[ I\_{\mathrm{cell}}= \frac{P\_{\mathrm{el}}} {U\_{\mathrm{pack}}N_p} \\]

Die Zellkapazität wird über eine strom- und zeitabhängige Integration fortgeschrieben. Der SOC dient anschließend gemeinsam mit einem Stromindex als Eingangsgröße für das Spannungskennfeld.

Damit ist ein kennfeldbasiertes Batteriemodell vorhanden, das grundsätzlich über eine einfache Energieintegration hinausgeht.

## 7.3 Einschränkungen

| Finding | Beobachtung                                                                      | Bewertung                           |
| ------- | -------------------------------------------------------------------------------- | ----------------------------------- |
| BAT-01  | 131 serielle Zellgruppen fest in mehreren Berechnungen hinterlegt                | Topologie generalisieren            |
| BAT-02  | Stromintegration wird teilweise als Energie bezeichnet                           | Dimensionsprüfung                   |
| BAT-03  | Kennfeldgrenzen werden teilweise gegen die Track-Länge geprüft                   | Konkreter Indexierungsverdacht      |
| BAT-04  | SOC- und Spannungsberechnung verwenden teilweise unterschiedliche Schrittindizes | Zustandsfortschreibung prüfen       |
| BAT-05  | Leere `catch`-Blöcke können Kennfeldfehler verdecken                             | Explizite Fehlerbehandlung          |
| BAT-06  | Ähnliche Batterieimplementierung zusätzlich in `calculateAccumulatorData.m`      | Doppelimplementierung konsolidieren |
| BAT-07  | Kein nachgewiesenes dynamisches RC-Polarisationsmodell                           | Erweiterungspotenzial               |
| BAT-08  | Kein thermisch gekoppeltes Zellmodell                                            | Erweiterungspotenzial               |
| BAT-09  | Rekuperation und elektrische Leistung nicht durchgehend konsistent               | Energie- und Leistungsbilanz prüfen |

`calculateAccumulatorData.m` referenziert außerdem Variablen, die nicht Teil seiner expliziten Eingabeschnittstelle sind. Im geprüften Hauptsolver wird die Batterieberechnung direkt durchgeführt.

Die spätere Konsolidierung sollte also nicht blind den ausgelagerten Helper als kanonisches Modell übernehmen.

### Abgleich mit FL06

FL06 besitzt bereits einen numerisch definierten, vorzeichenbehafteten Energie- und Ladungsintegrator, Coulomb Counting, ein algebraisches Innenwiderstandsmodell, Leistungsgrenzen und thermische Berechnungen.

Diese Funktionen sind gerade für die Überarbeitung des vorhandenen Batteriemodells wertvoll.

Das alte Batterie-Kennfeldmodell und die neuen FL06-Grundfunktionen ergänzen sich; keines der beiden deckt vollständig den Umfang des anderen ab.

---

# 8. Simulink – Prüfung des zeitbasierten Fahrzeugmodells

Dies war einer der wichtigsten Untersuchungspunkte.

Ich habe die Datei nicht nur anhand ihres Namens klassifiziert, sondern den SLX-Dateicontainer geöffnet und die enthaltenen Blockdiagramme und System-XML-Dateien untersucht.

Quelle: [`Simulation/Simulink_Car_Model.slx`](https://github.com/baltic-racing/Lap_Time_Simulation/blob/afa9f8a0e540b7373e5c339d98a2bef4362e25a8/Simulation/Simulink_Car_Model.slx)

## 8.1 Tatsächlich vorhandene Modellbestandteile

| Subsystem / Block      | Inhalt                                     | Zustand                               |
| ---------------------- | ------------------------------------------ | ------------------------------------- |
| Aero                   | Luftdichte, Abtrieb, Drag, DRS             | Teilweise verschaltet                 |
| Drivetrain             | Übersetzung, Fahrzeugparameter             | Teilweise verschaltet                 |
| Driver                 | Lenkwinkel, Bremsdruck, APPS als Ausgänge  | GUI-/Modellgerüst                     |
| Suspension             | Vier Magic-Formula-Reifen und Vehicle Body | Blöcke ohne vollständige Verschaltung |
| Dynamic Steering       | MathWorks Library Block                    | Vorhanden                             |
| Independent Suspension | Double Wishbone Library Block              | Vorhanden                             |
| Vehicle Body 3DOF      | Referenzierter Fahrzeugblock               | Vorhanden                             |
| Vehicle Body 6DOF      | Referenzierter Fahrzeugblock               | Vorhanden                             |
| Solver Configuration   | Variable Step Auto, 10 s Stop Time         | Konfiguriert                          |

Im Root-System befinden sich lediglich 19 Verbindungen. Diese verbinden im Wesentlichen Parameterkonstanten mit den Aero- und Drivetrain-Subsystemen.

Das Driver-Subsystem besitzt drei Outports, aber keine internen Verbindungen.

Das Suspension-Subsystem besitzt die Reifen- und Fahrzeugblöcke, aber keine Verbindungen zwischen diesen Blöcken.

Auch die Ausgänge der Aero- und Drivetrain-Subsysteme sind nicht zu einem vollständigen Fahrzeugmodell verbunden.

## 8.2 Bewertung

**Es existiert bereits ein Ansatz für eine zeitbasierte Vehicle Simulation, jedoch kein nachgewiesenes vollständiges, lauffähiges dynamisches Fahrzeugmodell.**

Das SLX-Modell dokumentiert, welche physikalischen Teilsysteme damals vorgesehen waren. Es ist deshalb als historische Architektur- und Entwicklungsreferenz interessant.

Es sollte aber nicht die Grundlage einer verpflichtenden Simulink-Abhängigkeit werden.

| Wiederverwendung                      | Empfehlung                             |
| ------------------------------------- | -------------------------------------- |
| Subsystemstruktur                     | Als Referenz verwenden                 |
| Parameternamen                        | Mit Vehicle Parameter Model abgleichen |
| Aero-Gleichungen                      | Gegen MATLAB-Funktionen prüfen         |
| Drivetrain-Struktur                   | Als Referenz erhalten                  |
| Native MathWorks-Fahrzeugblöcke       | Nicht ungeprüft übernehmen             |
| Vollständiges dynamisches Modell      | Noch zu entwickeln                     |
| FMI-Export                            | Nicht nachgewiesen                     |
| Reproduzierbare Simulationsausführung | Noch nicht durchgeführt                |

Ein großer Teil der physikalischen Funktionen für ein späteres zeitbasiertes Modell liegt bereits außerhalb der SLX-Datei in den MATLAB-Quellen vor.

---

# 9. Track Engineering

Der Track-Bereich ist wesentlich weiter entwickelt als die zeitbasierte Simulation und besitzt ein sehr hohes Wiederverwendungspotenzial.

## 9.1 Vorhandene Track-Repräsentation

[`loadTrack.m`](https://github.com/baltic-racing/Lap_Time_Simulation/blob/afa9f8a0e540b7373e5c339d98a2bef4362e25a8/Simulation/loadTrack.m) verarbeitet eine Matrix mit fünf Spalten:

\\[ \mathrm{Track}= \begin{bmatrix} x&y&z&s&R \end{bmatrix} \\]

| Spalte | Bedeutung          |
| ------ | ------------------ |
| x      | Position           |
| y      | Position           |
| z      | Höheninformation   |
| s      | Streckenkoordinate |
| R      | Kurvenradius       |

Die Krümmung kann daraus bestimmt werden:

\\[ \kappa=\frac{1}{R} \\]

Die Track-Verarbeitung unterstützt unter anderem mehrere Runden und eine Erhöhung der räumlichen Auflösung.

## 9.2 GPS-basierte Track Generation

`TrackGeneration.mlx` und `TelemetryConverter.mlapp` enthalten tatsächlich implementierte Algorithmen zur Verarbeitung von GPS-Daten.

Vorhandene Grundlagen sind GPS-Koordinaten, UTM-Transformation, Streckenlänge, Höheninformation, Krümmung über geometrische Kreiskonstruktionen, Auswahl von Messdatenausschnitten, Interpolation und MAT-Export.

Die Interpolation, Streckenorientierung und Behandlung geschlossener Strecken benötigen noch eine detaillierte numerische Qualifikation.

## 9.3 Apex-Berechnung

Die Funktion `Apexes.m` verwendet `findpeaks` auf dem Betrag der Krümmung.

Dabei werden Mindesthöhe, Mindestprominenz und Mindestabstand der Peaks konfiguriert.

Der Mindestabstand ist im aktuellen Ansatz an die Anzahl der Samples gekoppelt, nicht an eine physikalische Streckenlänge. Bei einer Änderung des Resamplings kann sich dadurch das Apex-Ergebnis ändern.

Für eine allgemeine Track Engine sollte diese Definition später auf Meter und physikalische Krümmungsgrenzen umgestellt werden.

## 9.4 Bremspunktberechnung

`calculateBrakepoints.m` enthält bereits zwei Varianten einer rückwärts gerichteten Verzögerungsberechnung.

Ausgehend von der Apex-Geschwindigkeit wird das vorherige Geschwindigkeitsprofil bestimmt:

\\[ v\_{i-1}= \sqrt{v_i^2-2a\_{x,i}\Delta s_i} \\]

Damit werden Bremspunkte und überlappende Bremsabschnitte ermittelt.

Ein auffälliger Punkt ist der Aufruf der longitudinalen Radlastverlagerung mit einer Fahrzeugmasse von null in einer der Varianten. Dadurch entfällt in diesem Aufruf der betreffende Lastverlagerungsterm.

## 9.5 Track Analyzer

`TrackAnalyzer.mlapp` enthält bereits Visualisierungsfunktionen für Streckenverlauf, Höhenprofil, Kurvenradius und zeitbezogene Streckenauswertung.

Zusammen mit der Telemetry-Converter-Funktionalität ergibt sich daraus eine gute Basis für folgende spätere SysInspect-Funktionen:

| Feature                  | Vorhandene Grundlage            |
| ------------------------ | ------------------------------- |
| Track Library            | Track Manager                   |
| GPS Track Reconstruction | Telemetry Converter             |
| Track Elevation Profile  | Track Analyzer                  |
| Curvature Profile        | Track Analyzer                  |
| Apex Detection           | `Apexes.m`                      |
| Brake Point Detection    | `calculateBrakepoints.m`        |
| Time Loss Map            | Streckenbezogene Zeitauswertung |
| Speed Map                | Track und Simulation Replay     |
| Lap Distance Alignment   | Teilweise vorhanden             |
| Track Sector Editor      | Erweiterung                     |
| Racing Line Analysis     | Erweiterung                     |
| Multiple Driving Lines   | Erweiterung                     |
| Track Width / Boundaries | Erweiterung                     |
| Track Grip Map           | Erweiterung                     |
| Track Banking            | Erweiterung                     |
| GPS Map Matching         | Erweiterung                     |

Die aktuell vorhandene Track-Repräsentation beschreibt vor allem eine Linie. Für Racing-Line-Optimierung muss sie später zusätzlich zwischen Streckengeometrie, befahrbarem Korridor und tatsächlich gefahrener Linie unterscheiden.

---

# 10. Sensitivitätsanalyse, Replay und Reporting

## 10.1 Sensitivitätsanalyse

Die Sensitivitätsanalyse ist bereits funktional implementiert.

`simulationManager.m` unterstützt die Ausführung einzelner Simulationen sowie ein- und zweidimensionale Parameterstudien.

Bei zwei Parametern ergibt sich eine vollständige Rasterauswertung:

\\[ N\_{\mathrm{runs}}=N\_{\mathrm{steps}}^2 \\]

`PlotSensitivity.m` enthält Zuordnungen für 39 Parameteroptionen sowie entsprechende Visualisierungsmöglichkeiten.

Die Ausführung kann über MATLAB `parfor` parallelisiert werden.

Was derzeit nicht nachgewiesen ist, sind ein generischer Optimierungsalgorithmus, explizite Nebenbedingungen, automatische Parameterschätzung, Pareto-Optimierung oder globale Sensitivitätsanalyse.

Die bestehende Parameterstudie sollte später als eine Strategie innerhalb einer allgemeinen Experiment- und Optimierungsumgebung erhalten werden.

Ein weiterer wichtiger Prüfpunkt: Teile der abgeleiteten Fahrzeugparameter werden im Hauptsolver vor der Anwendung einzelner Sensitivitätsparameter berechnet. Je nach verändertem Parameter können daraus inkonsistente abgeleitete Werte entstehen.

## 10.2 Simulation Replay

Die Funktionen `initalizeSimulationReplay.m`, `updateReplayData.m` und `updateLiveReplay.m` implementieren bereits die Wiedergabe gespeicherter Simulationen.

Vorhanden sind unter anderem eine Zeitposition, Auswahl des Simulationslaufs, Position auf der Strecke, Geschwindigkeit, Motordrehzahl, Gang und Lenkradvisualisierung.

Der Begriff `LiveReplay` bezeichnet hier die animierte Wiedergabe vorhandener Ergebnisse. Es handelt sich nicht um dieselbe Funktion wie die Live Measurement Acquisition in VCLP.

## 10.3 Datenanalyse

`DataAnalysisGUI.mlapp` enthält implementierte Callback- und Darstellungslogik für das Laden und Auswählen von Daten.

`createRunObject.m` unterstützt die Aufbereitung von Daten für MATLAB-basierte Analysewerkzeuge.

Im dortigen Distance Mode wird die Streckenposition als Ersatz für die Zeitachse verwendet. Für SysInspect sollten Zeit, Strecke und Rundenkoordinate dagegen explizite, unterschiedliche Achsendomänen sein.

## 10.4 Reporting

`createReport.m` erstellt die Grundstruktur eines Reports mit Titelseite und Inhaltsverzeichnis.

Eine vollständige automatisierte Generierung eines Performance- oder Validierungsreports konnte ich nicht nachweisen.

**Status: Reporting-Prototyp, nicht fertige Reporting Engine.**

---

# 11. Historische Tests und Verifikation der LTS

In `Tests/SimulationTests.m` sind vier Testfälle vorhanden.

| Testbereich                       | Vorhanden          | Bewertung                                    |
| --------------------------------- | ------------------ | -------------------------------------------- |
| Acceleration                      | Ja                 | Smoke Test                                   |
| Sensitivity 1D                    | Ja                 | Eingeschränkte Abdeckung                     |
| Sensitivity 2D                    | Ja                 | Eingeschränkte Abdeckung                     |
| Endurance Ottobiano               | Ja                 | Smoke Test                                   |
| Numerische Referenzwerte          | Nicht ausreichend  | Teilweise auskommentierte Assertions         |
| Physikalische Invarianten         | Nicht nachgewiesen | Offen                                        |
| Grenzwerttests                    | Nicht nachgewiesen | Offen                                        |
| Solver Convergence                | Nicht nachgewiesen | Offen                                        |
| Quantitative Messdatenvalidierung | Nicht reproduziert | Historisch laut Projektinformation vorhanden |

Die Sensitivitätstests rufen teilweise direkt den Hauptsolver auf und nicht den vollständigen Simulation Manager. Dadurch ist nicht sichergestellt, dass die gesamte Rasterauswertung tatsächlich geprüft wird.

Die Tests sind trotzdem wertvoll: Sie geben vorhandene Anwendungsszenarien vor, aus denen sich spätere reproduzierbare Regression Cases ableiten lassen.

---

# 12. VCLP und SysInspect – Bestandsaufnahme

## 12.1 Architekturverträge

Für die Analyse wurden insbesondere folgende vorhandene Dokumente untersucht:

| Dokument                             | Revision        |
| ------------------------------------ | --------------- |
| `VCLP_Architekturbaseline_Rev1.6.md` | 1.6             |
| `VCLP_ICD_Rev0.5.md`                 | 0.5             |
| `VCLP_IRR_Rev1.1.md`                 | 1.1             |
| `VCLP_MIP_Rev1.1.md`                 | 1.1             |
| Architecture Records AR49–AR56       | Ergänzungen     |
| Native Structured Calibration        | CAL-Ergänzungen |
| R05 Closure                          | 12.12.2026      |
| Work Package Definitions             | WP1–WP5         |

[Architekturdokumente im gepinnten VCLP-Stand](https://github.com/Riddick-ulous/DataLogger/tree/0596f14038644ca0fb6f1b427fb6bc21c2343f5e/VCLP/architecture)

Besonders relevant sind bereits existierende Work Packages:

| WP     | Relevanz                  |
| ------ | ------------------------- |
| WP1.12 | Function Library          |
| WP3.04 | MDF-basierte Aufzeichnung |
| WP4.08 | SysInspect Acquisition    |
| WP4.09 | SysInspect Data Engine    |
| WP4.10 | SysInspect Analysis       |
| WP5.03 | Virtual ECU               |
| WP5.05 | FMI Integration           |

Das gewünschte Vehicle Performance Engineering ist somit keine völlig unabhängige neue Produktentwicklung. Es erweitert mehrere bereits definierte Architekturziele.

Eine neue, konkurrierende Datenanalyse- oder Telemetriearchitektur wäre nicht erforderlich.

---

## 12.2 SysInspect Data Engine

Die zentrale Offline-Implementierung befindet sich in:

[`VCLP/engineering/sysinspect/offline.py`](https://github.com/Riddick-ulous/DataLogger/blob/0596f14038644ca0fb6f1b427fb6bc21c2343f5e/VCLP/engineering/sysinspect/offline.py)

Der vorhandene MDF-Reader nutzt `asammdf` und verarbeitet Messwerte blockweise.

| Capability                                  | Implementierungsstand          |
| ------------------------------------------- | ------------------------------ |
| MDF4 öffnen                                 | Implementiert                  |
| Skalare Kanäle lesen                        | Implementiert                  |
| Blockweises Lesen                           | Implementiert                  |
| Exakte Integer-Zeitwerte                    | Implementiert                  |
| Lineare Integer-Konvertierung               | Implementiert                  |
| Signalqualität                              | Implementiert                  |
| Invalidation                                | Implementiert                  |
| Capture Gaps                                | Implementiert                  |
| Rohdatenanalyse                             | Implementiert                  |
| Display Decimation                          | Implementiert                  |
| Extrema-Erhaltung                           | Implementiert                  |
| Cursor Sampling                             | Implementiert                  |
| Range Statistics                            | Implementiert                  |
| Persistenter, allgemeiner Mehrstunden-Index | Nicht vollständig nachgewiesen |
| Generische Math-Channel-Engine              | Nicht nachgewiesen             |

Die visuelle Reduktion der Daten arbeitet mit Zeit-Buckets und erhält die jeweiligen Extrema.

Besonders wichtig ist, dass sich die Analyse nicht einfach auf die reduzierten Display-Daten beschränkt.

Das ist eine hervorragende Grundlage für spätere Fahrzeugperformance-Auswertungen, bei denen Peaks, kurze Bremsereignisse und Transienten relevant sind.

### Konsequenz für die Integration

Simulationsergebnisse sollten nicht über eine separate, ausschließlich für Simulationen vorgesehene Chart- und Analyse-Engine visualisiert werden.

Die vorhandenen Daten- und Darstellungsfunktionen sollten sowohl auf Messdaten als auch auf Simulationsergebnisse angewendet werden können.

---

## 12.3 Session Library

Relevante Quelldateien:

`VCLP/services/session/library.py`

`VCLP/engineering/sysinspect/session_recording.py`

Die vorhandene Implementierung unterstützt:

| Funktion                      | Status        |
| ----------------------------- | ------------- |
| Session Discovery             | Implementiert |
| Manifest-Auswertung           | Implementiert |
| SHA256-Integritätsprüfung     | Implementiert |
| Erkennung fehlender Segmente  | Implementiert |
| Session Completeness          | Implementiert |
| Mehrere Aufzeichnungssegmente | Implementiert |
| Clock Context                 | Implementiert |
| Event Records                 | Implementiert |
| Calibration Dataset Revisions | Implementiert |
| Lookup Records                | Implementiert |

Das ist besonders relevant für Simulationen, weil ein Simulationslauf ebenfalls ein reproduzierbares, eindeutig identifizierbares Ergebnisartefakt sein sollte.

Die existierende Session Library ist dafür eine sehr gute infrastrukturelle Referenz.

Allerdings muss zwischen einer realen Measurement Session und einem Simulation Run unterschieden werden. Eine Simulation darf nicht lediglich als angeblich reale Fahrzeugaufzeichnung erscheinen.

---

## 12.4 Acquisition Manager und Live Sources

Die relevanten Implementierungen befinden sich in:

| Datei                                 | Aufgabe                         |
| ------------------------------------- | ------------------------------- |
| `services/measurement/acquisition.py` | Acquisition Manager             |
| `engineering/sysinspect/sources.py`   | Live Recording und Datenquellen |
| `engineering/sysinspect/relay.py`     | Vehicle Stream und LAN Relay    |
| `engineering/sysinspect/download.py`  | Downloadbezogene Funktionen     |
| `engineering/sysinspect/export.py`    | Export                          |

Die Acquisition Infrastructure beinhaltet bereits Subscriptions, unterschiedliche Abtastraten, begrenzte Warteschlangen, Session-Verwaltung, Authentifizierung und das Erkennen von Verbindungsinkarnationen.

Die Live- und Offline-Datenquellen besitzen bereits ähnliche Beobachtungs- und Zeitfenstersemantiken.

Das ermöglicht perspektivisch eine gemeinsame Behandlung unterschiedlicher Quellen:

| Quelle                   | Beispiel                                       |
| ------------------------ | ---------------------------------------------- |
| Live Vehicle             | Reales Fahrzeug auf der Strecke                |
| Onboard Recording        | MDF4 vom Logger                                |
| Host Telemetry Recording | Aufzeichnung des empfangenen Telemetriestreams |
| Offline Simulation       | Lap-Time-Simulation                            |
| Dynamic Simulation       | Zeitbasierte Plant Simulation                  |
| SIL Measurement          | Native Virtual-ECU-Ausführung                  |
| Derived Data             | Math Channels und Rekonstruktionen             |

Die letzten vier Kategorien sind hier Erweiterungsvorschläge, keine bereits vollständig implementierten Source Types.

---

## 12.5 Displays und Workspaces

In `engineering/ui/qt_inspect.py`, `workspace.py`, `chart_analysis.py`, `chart_format.py` und `time_window.py` existiert bereits eine erhebliche Grundlage für die Engineering-GUI.

| Feature                     | Status                          |
| --------------------------- | ------------------------------- |
| PySide6-/Qt-Anwendung       | Implementiert                   |
| Workspaces                  | Implementiert                   |
| Display-Konfiguration       | Implementiert                   |
| Persistente Layouts         | Implementiert                   |
| Zeitfenster                 | Implementiert                   |
| Mehrere ausgewählte Signale | Implementiert                   |
| Verknüpfte Zeitfenster      | Implementiert                   |
| Live/Local Source Selection | Implementiert                   |
| Pinning einzelner Displays  | Implementiert                   |
| Signalstatistik             | Implementiert                   |
| Cursor                      | Implementiert                   |
| CSV-Export                  | Implementiert                   |
| Condition Lights            | Im Architekturumfang vorgesehen |
| Generische Custom Displays  | Teilweise                       |
| Track Map Display           | Nicht nachgewiesen              |
| GGV Display                 | Nicht nachgewiesen              |
| Reifenkennfeld-Display      | Nicht nachgewiesen              |
| Setup Comparison Display    | Nicht nachgewiesen              |
| Parameter Study Display     | Nicht nachgewiesen              |

WP4.10 sieht bereits Scatterplots, Histogramme, Math Channels, Lap-/Distance-Darstellung, Video, Reports sowie Calibration- und Algorithm-Replay vor.

[WP4.10 – SysInspect Analysis](https://github.com/Riddick-ulous/DataLogger/blob/0596f14038644ca0fb6f1b427fb6bc21c2343f5e/VCLP/architecture/work_packages/WP4.10.json)

Diese geplanten Funktionen sollten mit der Vehicle Engineering Workbench konsolidiert werden, statt sie in beiden Entwicklungssträngen unabhängig zu entwickeln.

---

# 13. Function Library FL01–FL07

Die vorhandene Function Library ist für den neuen Entwicklungsstrang besonders relevant.

Sie bietet bereits eigenständige C11-Funktionen, die unabhängig von GUI, Runtime, Hardware und Application ABI verwendet werden können.

| Package | Funktionsumfang                           | Nutzen für Vehicle Engineering              |
| ------- | ----------------------------------------- | ------------------------------------------- |
| FL01    | Mathematische Grundfunktionen             | Sehr hoch                                   |
| FL02    | Statistik und Window Functions            | Sehr hoch                                   |
| FL03    | DSP, Filter, Integration, Differentiation | Sehr hoch                                   |
| FL04    | PID und Anti-Windup                       | Driver Models und Regelungsentwicklung      |
| FL05    | State Estimation, KF, Quaternionen        | Modellrekonstruktion und Sensor Fusion      |
| FL06    | Automotive Engineering Functions          | Direkte physikalische Wiederverwendung      |
| FL07    | Conditioning, Lookup, Quality, Fallback   | Sensoren, Aktuatoren und Datenqualität      |
| FL08    | Integration und Qualification             | Voraussetzung für qualifizierte Integration |

## 13.1 FL06 – Direkter physikalischer Abgleich

Die Datei:

[`VCLP/sdk/functions/src/engineering_impl.inc`](https://github.com/Riddick-ulous/DataLogger/blob/a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493/VCLP/sdk/functions/src/engineering_impl.inc)

enthält bereits mehrere Funktionen, die bei einer Portierung der LTS sonst erneut entwickelt würden.

| Funktion                 | FL06                              | Baltic LTS                   | Empfehlung                       |
| ------------------------ | --------------------------------- | ---------------------------- | -------------------------------- |
| Longitudinal Slip Ratio  | Implementiert                     | Eigener Ansatz               | FL06-Konvention bevorzugt prüfen |
| Slip Angle               | Implementiert                     | Geometrische Berechnung      | FL06 wiederverwenden             |
| Wheel Frame              | Implementiert                     | Teilweise enthalten          | FL06 wiederverwenden             |
| Coordinate Rotation      | Implementiert                     | MATLAB-Hilfsoperationen      | FL06 wiederverwenden             |
| Wheel Speed              | Implementiert                     | Implementiert                | Konsolidieren                    |
| Wheel Radius             | Implementiert als Rechenprimitive | Lastabhängiges Modell        | Kombinieren                      |
| Yaw Rate                 | Implementiert                     | Implementiert                | Anwendungsgrenzen unterscheiden  |
| Kinematic Bicycle Model  | Implementiert                     | Geometrische Näherung        | FL06 für geeignete Fälle         |
| Mechanical Power         | Implementiert                     | Implementiert                | FL06                             |
| Gear Conversion          | Implementiert                     | Umfangreiches Getriebemodell | Kombinieren                      |
| Efficiency Conversion    | Implementiert                     | Kennfelder                   | Kombinieren                      |
| Energy Integration       | Implementiert                     | Rechteckintegration          | FL06 als neuer Kandidat          |
| Coulomb Counting         | Implementiert                     | Implementiert                | FL06                             |
| Battery Resistance Model | Implementiert                     | Kennfeldbasiert              | Kombinieren                      |
| Battery Power Limits     | Implementiert                     | Teilweise                    | FL06                             |
| Thermal RC               | Implementiert                     | Nicht nachgewiesen           | FL06                             |
| Brake Functions          | Implementiert                     | Bremskraftverteilung         | Kombinieren                      |
| Torque Limit             | Implementiert                     | Implementiert                | FL06                             |

FL06 verwendet bereits eine definierte Fahrzeugkonvention mit x nach vorne, y nach links, z nach oben und SI-Einheiten.

Der vorzeichenbehaftete Integrator für Energie und Ladung ist für den Motorsport-Kontext besonders nützlich, weil damit Traktions- und Rekuperationsanteile sauber getrennt werden können.

## 13.2 Wichtige Einschränkung von FL07

FL07 unterstützt lokale Kennfelder bis 64 × 64.

Das vorhandene EMRAX-Kennfeld enthält dagegen 6001 × 161 Werte.

Eine direkte Verwendung dieses historischen Kennfelds in der FL07-Lookup-Funktion ist daher nicht möglich, ohne entweder das Kennfeld zu verändern oder eine separate geeignete Modell-Kennfeldverwaltung vorzusehen.

Die eingefrorene Function Library sollte hierfür nicht unkontrolliert erweitert werden.

Für ECU-Kalibrierkennfelder ist außerdem weiterhin der vorhandene native Calibration-Lookup-Pfad maßgeblich. Physikalische Plant-Kennfelder und ECU-Kalibrierparameter sind getrennte Verantwortungsbereiche.

## 13.3 Verifikation

Der vorhandene FL07-Evidence-Report dokumentiert:

| Größe                   | Historisch aufgezeichnet |
| ----------------------- | ------------------------ |
| Testkonfigurationen     | 4                        |
| Tests pro Konfiguration | 53                       |
| PASS                    | 212                      |
| FAIL                    | 0                        |
| SKIP                    | 0                        |

Der Report bezieht sich auf isolierte direkte CMake-/CTest-Ausführungen. Der vollständige Wrapper-Prozess war dabei laut Evidence nicht end-to-end ausgeführt worden.

Diese Zahlen sind **historische Repository-Evidence**, keine in diesem Chat erneut ausgeführten Tests.

Quelle: [`FL07-host-summary.json`](https://github.com/Riddick-ulous/DataLogger/blob/a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493/VCLP/sdk/functions/evidence/FL07-host-summary.json)

FL08 wird in diesem Entwicklungsstrang weder verändert noch als bereits abgeschlossen bewertet.

---

# 14. Virtual ECU und dynamische Plant Simulation

## 14.1 Vorhandene Virtual ECU

Die vorhandene Virtual ECU besitzt bereits eine deterministische Infrastruktur für virtuelle Ausführung.

Wesentliche Implementierungen:

| Datei                                      | Inhalt                                       |
| ------------------------------------------ | -------------------------------------------- |
| `simulation/virtual_ecu/model.py`          | Virtuelle Uhr, Events, Nodes und Lifecycle   |
| `simulation/virtual_ecu/connected_sil.py`  | Anbindung an native Host Runtime             |
| `simulation/virtual_ecu/runtime_replay.py` | Replay von Runtime- und Transportereignissen |
| `simulation/transports/virtual_can.py`     | Virtueller CAN-Bus                           |
| `simulation/transports/network.py`         | Virtuelles Netzwerk                          |

Die Virtual ECU erzeugt reproduzierbare Events, Kommunikationsabläufe, Reset- und Fehlerereignisse.

In `connected_sil.py` werden native Host-Anwendungen und virtuelle CAN-Kommunikation tatsächlich miteinander verbunden.

Das ist entscheidend: Die vorhandene Infrastruktur ist nicht bloß eine Python-Nachbildung des erwarteten ECU-Ausgangs.

Die teilweise vorhandenen synthetischen Testquellen sind als Fixture-Eingänge zu verstehen, nicht als Ersatz für eine vollständige physikalische Plant Simulation.

## 14.2 Reference Vehicle Project

[`VCLP/projects/reference_vehicle/interfaces.json`](https://github.com/Riddick-ulous/DataLogger/blob/0596f14038644ca0fb6f1b427fb6bc21c2343f5e/VCLP/projects/reference_vehicle/interfaces.json)

definiert bereits die vier Referenzanwendungen und ihre initialen Schnittstellen.

| Anwendung | Core | Zykluszeit | Input-Beispiel      | Output-Beispiel |
| --------- | ---- | ---------- | ------------------- | --------------- |
| Dynamics  | 0    | 10 ms      | Yaw Rate            | Sideslip        |
| Traction  | 1    | 5 ms       | Wheel Speed         | Torque Limit    |
| Thermal   | 2    | 100 ms     | Coolant Temperature | Cooling Request |
| Energy    | 3    | 50 ms      | Bus Voltage         | Power Limit     |

Dazu existieren definierte CAN-IDs und separate Signalbindungen.

Diese sind eine gute Integrationsgrundlage, stellen aber noch kein vollständiges physikalisches Fahrzeuginterface dar.

Die aktuellen Reference-Vehicle-Dokumente sind als Host Interface Draft zu bewerten. Der vollständige Reifegrad der vier nativen Applikationen über alle Entwicklungsbranches muss noch separat nachvollzogen werden.

## 14.3 Spätere Nutzung für Closed-Loop-SIL

Die physikalische Plant Simulation und die nativen ECU-Applikationen sollen unterschiedliche Aufgaben haben:

```
PHYSICAL VEHICLE PLANT

Vehicle Dynamics
Tires
Powertrain
Battery
Thermal
Sensor Models
        │
        │  Physikalische Sensorsignale
        ▼
VIRTUAL CAN / NETWORK
        │
        ▼
VCLP NATIVE HOST RUNTIME

Dynamics Application
Traction Application
Thermal Application
Energy Application
        │
        │  Native ECU Outputs
        ▼
VIRTUAL CAN / NETWORK
        │
        ▼
ACTUATOR MODELS
        │
        ▼
PHYSICAL VEHICLE PLANT
```

Das ist noch keine freigegebene Zielarchitektur, sondern die aus der Bestandsaufnahme unmittelbar ableitbare Systemgrenze.

Die Physiksimulation darf insbesondere nicht selbst die erwarteten ECU-Torque-Limits oder andere nativen Referenzausgänge erzeugen und diese anschließend als erfolgreiche ECU-Ausführung ausgeben.

## 14.4 FMI

WP5.05 sieht bereits die Integration von FMI 2/3 für Co-Simulation beziehungsweise Model Exchange vor.

Der Work Package Contract enthält entsprechende Anforderungen an Zeit, Parameter, Einheiten, Lizenz und Toleranzen.

Eine vollständige FMI-Implementierung wurde im betrachteten zentralen Source Tree noch nicht nachgewiesen.

[WP5.05 – FMI Integration](https://github.com/Riddick-ulous/DataLogger/blob/0596f14038644ca0fb6f1b427fb6bc21c2343f5e/VCLP/architecture/work_packages/WP5.05.json)

Damit besteht kein Grund, in diesem Entwicklungsstrang vorzeitig einen zweiten, konkurrierenden FMI-Adapter zu entwickeln.

---

# 15. Historische DataLogger-Versionen und ClusterManager

## 15.1 Historischer DataLogger

In `MCU_Sim` und `main` befinden sich ältere SysInspect-Funktionen unter `SoftwareV2/sysinspect/`.

Die geprüften Legacy-Funktionen umfassen lokale Log-Auswahl, Metadatenimport, Parameterwahl und Log-Visualisierung.

Interessant ist die dortige Bezeichnung `laplist`.

Die tatsächliche Implementierung in `laplist_utils.py` verwaltet Log-Dateien mit Dateipfad, Log Counter und Dateigröße.

**Es handelt sich nicht um eine fahrdynamische Rundenerkennung oder Lap-/Sector-Analysis.**

Damit sollte diese Funktion nicht fälschlich als bereits implementierte Motorsport-Rundenanalyse in den Feature-Abgleich eingehen.

Der historische DLG2-Reader sollte ebenfalls nicht zur Grundlage einer konkurrierenden aktuellen Datenarchitektur werden, da die VCLP-Baseline bereits MDF4 vorsieht.

## 15.2 ClusterManager

Im ClusterManager existieren ebenfalls Chart-, Workspace-, Acquisition- und Time-Window-Funktionen.

Ich habe drei entsprechende Dateien direkt mit den aktuellen VCLP-Varianten verglichen:

| Datei               | ClusterManager | VCLP      | Identisch? |
| ------------------- | -------------- | --------- | ---------- |
| `chart_analysis.py` | 36 Zeilen      | 88 Zeilen | Nein       |
| `chart_format.py`   | 125 Zeilen     | 37 Zeilen | Nein       |
| `time_window.py`    | 62 Zeilen      | 84 Zeilen | Nein       |

Die konzeptionellen Überschneidungen sind vorhanden, aber die Implementierungen haben sich unterschiedlich entwickelt.

Für Vehicle Engineering sollte daher zunächst die aktuelle VCLP-Variante maßgeblich bleiben. ClusterManager ist eine zusätzliche Design- und Implementierungsreferenz, kein Grund für eine erneute Parallelentwicklung der Engineering-GUI.

---

# 16. Konsolidierte Feature-Matrix – Revision 0.1

Die folgende Matrix erfasst die bisher identifizierten wesentlichen Funktionsgruppen. Sie ist noch keine endgültig vollständige Feature-Baseline, weil nicht sämtliche GUI-Callbacks, historischen Dateien und FL08-Integrationsartefakte tiefgehend geprüft wurden.

**Statusdefinition:** I = implementierter Quellcode; T = teilweise implementiert; E = experimentell; G = geplant; — = im geprüften Umfang nicht nachgewiesen.

**Prioritäten:** P0 = Voraussetzung beziehungsweise architekturrelevant; P1 = Kernfunktion; P2 = Erweiterung; P3 = fortgeschrittene Optimierung.

## 16.1 Datenbasis und Analyse

| ID     | Feature             | LTS | VCLP | Quelle / vorhandene Prüfung         | Wiederverwendung und Anpassung           | Prio |
| ------ | ------------------- | --- | ---- | ----------------------------------- | ---------------------------------------- | ---- |
| VE-D01 | MDF4 Measurement    | —   | I    | `offline.py`, Reader-Tests          | VCLP direkt                              | P0   |
| VE-D02 | Live Telemetry      | —   | I    | `sources.py`, `acquisition.py`      | VCLP direkt                              | P0   |
| VE-D03 | Session Library     | T   | I    | MAT Results, `session_recording.py` | VCLP erweitern                           | P0   |
| VE-D04 | Result Provenance   | T   | I/T  | MAT Setup, Session Manifest         | Gemeinsamer Herkunftsvertrag             | P0   |
| VE-D05 | Math Channels       | T   | G    | MATLAB-Funktionen, WP4.10, FL01–06  | Gemeinsame Analysis Engine               | P1   |
| VE-D06 | Signal Statistics   | T   | I    | `chart_analysis.py`, FL02           | Bestehende Semantik konsolidieren        | P1   |
| VE-D07 | Filtering           | T   | I    | FL03                                | FL03 verwenden, Offline-Profile ergänzen | P1   |
| VE-D08 | Measurement Quality | T   | I    | MDF Quality, FL07                   | VCLP direkt                              | P0   |
| VE-D09 | CSV Import/Export   | I   | T    | TelemetryConverter, VCLP Export     | Gemeinsame Importadapter                 | P1   |
| VE-D10 | MAT Import          | I   | —    | MAT-Dateien und MATLAB Loader       | Interoperabler Importadapter             | P0   |
| VE-D11 | Workspaces          | T   | I    | Qt Workspace                        | VCLP direkt                              | P1   |
| VE-D12 | Custom Displays     | T   | T/G  | MATLAB GUIs, AR56                   | Vorhandene Display-Infrastruktur         | P1   |
| VE-D13 | Calibration Replay  | —   | T    | Dataset-/Lookup Records             | VCLP erweitern                           | P1   |
| VE-D14 | Algorithm Replay    | —   | T/G  | Runtime Replay, WP4.10              | Native Ausführung erhalten               | P1   |
| VE-D15 | Automated Reports   | E   | G    | `createReport.m`, WP4.10            | Neue gemeinsame Report Engine            | P2   |

## 16.2 Fahrzeug- und Reifenmodelle

| ID     | Feature                    | LTS | VCLP | Quelle / vorhandene Prüfung     | Wiederverwendung und Anpassung         | Prio |
| ------ | -------------------------- | --- | ---- | ------------------------------- | -------------------------------------- | ---- |
| VE-V01 | Vehicle Parameter Model    | I   | T    | Presets, Catalog                | Gemeinsames Modell mit Import          | P0   |
| VE-V02 | Setup Management           | I   | T    | MAT Setups, Calibration         | Setup und ECU Dataset trennen          | P0   |
| VE-V03 | Mass / CoG Model           | I   | —    | Setup, Hauptsolver              | Parameter und Ableitungen übernehmen   | P1   |
| VE-V04 | Static Wheel Loads         | I   | —    | Hauptsolver                     | Physikalischen Kernel extrahieren      | P1   |
| VE-V05 | Longitudinal Load Transfer | I   | —    | `calculateWheelloadLongDisp.m`  | Portieren und analytisch prüfen        | P1   |
| VE-V06 | Lateral Load Transfer      | I/T | —    | `calculateWheelloadLatDisp.m`   | Wanksteifigkeitsmodell ergänzen        | P1   |
| VE-V07 | Tire Slip Kinematics       | T   | I    | FL06                            | FL06 priorisieren                      | P1   |
| VE-V08 | MF5.2 Pure Slip            | I   | —    | `MF52_*_ps.m`                   | Portieren und unabhängig qualifizieren | P1   |
| VE-V09 | MF5.2 Combined Slip        | I/T | —    | `MF52_*_cs.m`                   | Gemeinsames Modell                     | P1   |
| VE-V10 | Tire Vertical Stiffness    | I   | —    | MAT und `calculateVtirestiff.m` | Übernehmen                             | P1   |
| VE-V11 | Tire Radius                | I   | I/T  | `calculateDynRadii.m`, FL06     | Begriffe und Modelle konsolidieren     | P1   |
| VE-V12 | TIR Import                 | I   | —    | `loadTIR.m`                     | Robuster Import mit Rechteprüfung      | P0   |
| VE-V13 | GGV Diagram                | T   | —    | Kraftgrenzen im Solver          | Separaten Solver darauf aufbauen       | P1   |
| VE-V14 | Tire Relaxation            | —   | —    | Kein Nachweis                   | Dynamisches Modell ergänzen            | P2   |
| VE-V15 | Tire Thermal Model         | —   | T    | FL06 Thermal Primitives         | Physikalisches Modell ergänzen         | P2   |
| VE-V16 | Steering Geometry          | I   | I/T  | `calculateSteeringData.m`, FL06 | Konsolidieren                          | P1   |
| VE-V17 | Suspension Hardpoints      | I   | —    | `Suspension.mlapp`              | Geometriemodell extrahieren            | P1   |
| VE-V18 | Suspension Kinematics      | E/T | —    | `SuspensionKinematicsTest.mlx`  | Weiterentwickeln                       | P2   |
| VE-V19 | Roll Center                | I   | —    | Suspension GUI                  | Portieren und prüfen                   | P1   |
| VE-V20 | Roll Dynamics              | T   | —    | `calculateRollMoment.m`         | Quasistatik und Dynamik trennen        | P2   |
| VE-V21 | Aerodynamics               | I   | —    | `calculateAeroforce.m`          | Gemeinsames Aeromodell                 | P1   |
| VE-V22 | DRS                        | I   | —    | Aero und Hauptsolver            | Physik und ECU-Logik trennen           | P1   |
| VE-V23 | Aero Maps                  | T   | —    | Aero-Daten und Parameter        | Mehrdimensionale Maps ergänzen         | P2   |

## 16.3 Powertrain, Battery und Energy

| ID     | Feature                | LTS | VCLP | Quelle / vorhandene Prüfung     | Wiederverwendung und Anpassung     | Prio |
| ------ | ---------------------- | --- | ---- | ------------------------------- | ---------------------------------- | ---- |
| VE-P01 | Engine Torque Curve    | I   | T    | Motor-MAT, FL07 Lookup          | Gemeinsames Kennfeldmodell         | P1   |
| VE-P02 | Motor Efficiency Map   | I   | T    | EMRAX-MAT, FL06                 | Daten plus FL06-Primitiven         | P1   |
| VE-P03 | Gearbox                | I   | T    | Hauptsolver, FL06               | Ganglogik und Übersetzung trennen  | P1   |
| VE-P04 | Shift Dynamics         | T   | —    | Diskreter Schaltzustand         | Aktuatormodell erweitern           | P2   |
| VE-P05 | Multi-Motor Powertrain | T   | —    | Hauptsolver                     | Drehmomentpfade generalisieren     | P1   |
| VE-P06 | Brake Distribution     | I/T | T    | `calculateDeceleration.m`, FL06 | Fehler prüfen und konsolidieren    | P1   |
| VE-P07 | Regeneration           | T   | I/T  | Hauptsolver, FL06               | Physikalische Leistungsgrenzen     | P1   |
| VE-P08 | Energy Integration     | I   | I    | LTS Energie, FL06               | FL06 für qualifizierten neuen Pfad | P1   |
| VE-P09 | SOC Calculation        | I   | I    | Batteriepfad, FL06              | FL06 plus Kennfelder               | P1   |
| VE-P10 | Cell Voltage Model     | I/T | T    | `Voltage_inter`, FL06           | Modell konsolidieren               | P1   |
| VE-P11 | Pack Topology          | T   | T    | 131 Gruppen, FL06               | Parametrisierbares Ns/Np-Modell    | P1   |
| VE-P12 | Battery Power Limits   | T   | I    | FL06                            | Wiederverwenden                    | P1   |
| VE-P13 | Battery ECM            | —   | T    | FL06 algebraisches R-Modell     | Dynamische RC-Zustände ergänzen    | P2   |
| VE-P14 | Thermal Simulation     | —   | T    | FL06 Thermal RC                 | Netzwerkmodell entwickeln          | P2   |

## 16.4 Track und Performance Analysis

| ID     | Feature                  | LTS | VCLP | Quelle / vorhandene Prüfung | Wiederverwendung und Anpassung | Prio |
| ------ | ------------------------ | --- | ---- | --------------------------- | ------------------------------ | ---- |
| VE-T01 | Track Model              | I   | —    | `loadTrack.m`               | Allgemeines Track Model        | P0   |
| VE-T02 | Track Library            | I   | —    | TrackManager                | Portieren                      | P1   |
| VE-T03 | GPS Track Generation     | I/T | —    | `TrackGeneration.mlx`       | GUI-unabhängig extrahieren     | P1   |
| VE-T04 | Curvature Calculation    | I   | —    | TelemetryConverter          | Portieren, numerisch prüfen    | P1   |
| VE-T05 | Track Resampling         | I/T | —    | `loadTrack.m`               | Endpunkt- und Closure-Semantik | P1   |
| VE-T06 | Apex Detection           | I   | —    | `Apexes.m`                  | Distanzbasierte Parameter      | P1   |
| VE-T07 | Brake Point Detection    | I   | —    | `calculateBrakepoints.m`    | Physikalische Prüfung          | P1   |
| VE-T08 | Track Visualization      | I   | G    | TrackAnalyzer, WP4.10       | SysInspect Display             | P1   |
| VE-T09 | Lap Detection            | T   | G    | Messdatenauswahl, WP4.10    | Neuer gemeinsamer Algorithmus  | P1   |
| VE-T10 | Sector Analysis          | T   | G    | Track Analysis, WP4.10      | Gemeinsame Lap Engine          | P1   |
| VE-T11 | Lap Delta                | T   | G    | Vorhandene Zeitauswertung   | Distanzsynchronisierung        | P1   |
| VE-T12 | Racing Line Comparison   | T   | —    | GPS und Track               | Map Matching ergänzen          | P2   |
| VE-T13 | Racing Line Optimization | —   | —    | Kein Nachweis               | Track-Korridor erforderlich    | P3   |
| VE-T14 | Track Grip Map           | —   | —    | Kein Nachweis               | Parameteridentifikation        | P3   |

## 16.5 Simulation und Optimierung

| ID     | Feature                      | LTS | VCLP | Quelle / vorhandene Prüfung  | Wiederverwendung und Anpassung     | Prio |
| ------ | ---------------------------- | --- | ---- | ---------------------------- | ---------------------------------- | ---- |
| VE-S01 | Spatial Lap-Time-Solver      | I   | —    | Hauptsolver, Smoke Tests     | Erhalten und portieren             | P0   |
| VE-S02 | Time-Domain Solver           | E   | —    | SLX-Prototyp                 | Gemeinsame Modelle verwenden       | P1   |
| VE-S03 | Kinematic Vehicle            | T   | I    | FL06                         | FL06                               | P1   |
| VE-S04 | Dynamic Single Track         | E   | —    | SLX-Blöcke                   | Modell vervollständigen            | P1   |
| VE-S05 | Dynamic Dual Track           | E   | —    | SLX-Prototyp                 | Eigenständige Plant-Komponente     | P2   |
| VE-S06 | Driver Model                 | E/T | T    | SLX Driver, FL04             | Solverabhängige Strategien         | P1   |
| VE-S07 | Sensor Models                | —   | T    | FL05/07, virtuelle Quellen   | Physik und Messfehler ergänzen     | P1   |
| VE-S08 | Actuator Models              | T   | T    | LTS Limits, FL04             | Gemeinsame Plant-Komponenten       | P1   |
| VE-S09 | Virtual ECU                  | —   | I/T  | Native Connected SIL         | Bestehenden Pfad verwenden         | P0   |
| VE-S10 | Virtual CAN                  | —   | I    | Native SIL Tests             | VCLP direkt                        | P0   |
| VE-S11 | FMI                          | —   | G    | WP5.05                       | Bestehendes WP koordinieren        | P1   |
| VE-S12 | Simulation Replay            | I   | T    | LTS Replay, VCLP Replay      | Gemeinsame Displays                | P1   |
| VE-S13 | Sensitivity 1D               | I   | —    | Simulation Manager           | Sweep Engine                       | P1   |
| VE-S14 | Sensitivity 2D               | I   | —    | Simulation Manager           | Sweep Engine                       | P1   |
| VE-S15 | Model Validation             | T   | T    | Reale Daten, VCLP Tests      | Quantitative Validation Engine     | P0   |
| VE-S16 | Parameter Identification     | —   | T    | FL05 als Grundlage           | Identifikationsalgorithmen         | P2   |
| VE-S17 | Setup Optimization           | T   | —    | Rasterstudien                | Optimierungsverfahren ergänzen     | P2   |
| VE-S18 | Energy Strategy Optimization | T   | —    | Energie-/Rekuperationsmodell | Constraints und Optimierung        | P2   |
| VE-S19 | Multi-Objective Optimization | —   | —    | Kein Nachweis                | Pareto-Verfahren                   | P3   |
| VE-S20 | Uncertainty Analysis         | —   | T    | Statistische Grundlagen      | Monte Carlo und Modellunsicherheit | P3   |

**Aktueller Umfang der Matrix: 86 Funktionsgruppen.**

Die wesentlichen Abhängigkeiten ergeben sich bereits aus der funktionalen Struktur: Vehicle Parameter Model und Track Model sind Voraussetzungen für den Lap-Time-Solver; physikalische Modelle sind Voraussetzung für den zeitbasierten Solver; Data Engine und Signalprovenance sind Voraussetzung für Validation und Replay. Die entsprechenden detaillierten Dependency-IDs sollten nach Abschluss der Bestandsaufnahme auf Ebene einzelner Work Packages festgelegt werden.

---

# 17. Dateninventar und reale Validierungsdaten

## 17.1 Fahrzeug-Setups

Die vorhandenen Presets umfassen mindestens:

| Fahrzeug | Aero-Varianten                  |
| -------- | ------------------------------- |
| TY19     | High, Medium, Low, No Downforce |
| TY20     | High, Medium, Low, No Downforce |
| TY22     | High, Medium, Low, No Downforce |

Damit existieren zwölf historische Fahrzeug-/Aero-Kombinationen.

Zusätzlich befindet sich unter `Setups and Results/DEFAULT.mat` ein neuerer Parametersatz von Dezember 2024.

Die ausgelesenen Parameter umfassen Masse, Fahrer, Ballast, Schwerpunktposition, Trägheitsmomente, Spurweiten, Reifenparameter, Hardpoints, Antrieb, Getriebe, Aerodynamik, Batterie und Umgebungsbedingungen.

Die historischen Presets besitzen teilweise eine ältere Struktur. Beispielsweise wird dort noch `track` verwendet, während der neuere Parametersatz getrennte Vorder- und Hinterachs-Spurweiten enthält.

Es wird daher ein versionierter Import mit expliziter Schema-Migration benötigt.

## 17.2 Track-Daten

Im Track-Verzeichnis befinden sich unter anderem folgende Datensätze:

| Track              | Nachgewiesene Matrixdimension, soweit geprüft |
| ------------------ | --------------------------------------------- |
| AutoXTrack         | 4400 × 5                                      |
| FSA_EnduranceTrack | 1000 × 5                                      |
| HockenheimGP       | 5897 × 5                                      |
| TrackAccel         | 301 × 5                                       |
| Ottobiano          | Vorhanden                                     |
| Silverstone        | Vorhanden                                     |
| SkidPad            | Vorhanden                                     |
| QuarterMile        | Vorhanden                                     |
| EnduranceTrack     | Vorhanden                                     |
| Average15FSA       | Vorhanden                                     |
| FSA_higherAccTest  | Vorhanden                                     |
| TestTrack 1–5      | Vorhanden                                     |

Für die Regression sind insbesondere Acceleration, Skidpad, einfache TestTracks und eine vollständige Rennstrecke interessant. Sie erlauben eine schrittweise Erhöhung der physikalischen Komplexität.

## 17.3 Motor- und Reifenkennfelder

| Datensatz               | Verwendung                            |
| ----------------------- | ------------------------------------- |
| EMRAX 188 Peak          | Drehmomentkennlinie, 100 × 1 je Achse |
| EMRAX 188 Continuous    | Dauerleistungskennlinie               |
| EMRAX 208 Peak          | Alternative Motorcharakteristik       |
| EMRAX Efficiency        | Wirkungsgradkennfelder                |
| Rotax Motorvarianten    | Verbrennerreferenzen                  |
| Triumph D67LD           | Verbrennerreferenz                    |
| Dynojet Momentenverlauf | Prüfstandscharakteristik              |
| Vertical Stiffness      | 12 Radlast-/Steifigkeitspunkte        |
| Cornering Stiffness     | 8 Radlast-/Steifigkeitspunkte         |
| Continental MF5.2 TIR   | Reifenmodellparameter                 |

Teilweise existieren gleichnamige MAT-Dateien in unterschiedlichen Verzeichnissen mit unterschiedlichen Dateigrößen. Diese dürfen nicht ohne Inhalts- und Provenance-Prüfung als identisch angenommen werden.

### Rechte und Datenprovenance

Die geprüfte Continental-TIR-Datei enthält einen ausdrücklichen Vertraulichkeits- und Weitergabevermerk des Herstellers.

Hier besteht ein konkreter Rechteklärungsbedarf, unabhängig von den Nutzungsrechten an eurem eigenen LTS-Quellcode.

Die MF5.2-Implementierung und das zugehörige proprietäre Reifenkennfeld sollten deshalb getrennt behandelt werden. Für öffentliche oder frei verteilbare Regression Fixtures können später synthetische, unabhängig definierte Reifenparameter verwendet werden.

---

# 18. Tatsächlich vorhandene Messdaten

Das Repository enthält reale, für Fahrzeugdynamik-Validierung interessante Daten.

Ich habe bei mehreren CSV-Dateien die tatsächlichen Header und Messwerte gelesen.

## 18.1 Übersicht

| Datensatz                                                    | Signale                                                       | Potenzial                           |
| ------------------------------------------------------------ | ------------------------------------------------------------- | ----------------------------------- |
| `Gorkow_AutoX_TY17.csv`                                      | Radgeschwindigkeiten, Bremse, IMU, Gierrate, RPM, GPS         | Hoch                                |
| `Eric Gorkow_TY17_Autocross_DistanceMode.csv`                | Weitere Kanäle desselben offenbar zugrunde liegenden Runs     | Hoch, aber nicht unabhängig         |
| `leo_ty19_autocrossa_0913.csv`                               | Beschleunigung, Gierrate, RPM, Gang, TPS                      | Mittel                              |
| `Bartschat_Pinkowsky_TY20_FSA 2021 Endurance_Racea_2368.csv` | GPS, IMU, Lenkwinkel, Bremse, APPS, Radgeschwindigkeiten, RPM | Sehr hoch                           |
| `loggedData.csv`                                             | Umfangreiche Fahrzeugtelemetrie                               | Hoch, Provenance offen              |
| `loggedDataTest.csv`                                         | Möglicherweise verwandter Datensatz                           | Noch nicht geprüft                  |
| `FSG_AutoX.mat`                                              | MATLAB-Objektdaten                                            | Potenziell hoch, noch zu dekodieren |
| `Daytona.csv`                                                | AIM Porsche 997, GPS, Radgeschwindigkeiten, IMU               | Gut für Import-/Track-Tests         |
| Weitere AIM-Beispiele                                        | Unterschiedliche Fahrzeuge und Strecken                       | Import- und Robustheitstests        |

Die TY17- und TY20-CSV-Dateien besitzen in den geprüften Ausschnitten ein Zeitraster von 0,01 s. Das entspricht einem Exportzeitgitter von 100 Hz, beweist aber nicht automatisch eine unabhängige physische Sensorabtastrate von 100 Hz.

## 18.2 Der besonders interessante TY20-Endurance-Datensatz

Der TY20-Endurance-Datensatz ist für die erste fahrdynamische Validierung besonders geeignet.

Enthalten sind beispielsweise:

| Signal                      | Validierungsmöglichkeit             |
| --------------------------- | ----------------------------------- |
| GPS Speed                   | Geschwindigkeitsprofil              |
| GPS Latitude / Longitude    | Track Reconstruction                |
| GPS Altitude                | Höhenprofil                         |
| InlineAcc                   | Längsbeschleunigung                 |
| LateralAcc                  | Querbeschleunigung                  |
| VerticalAcc                 | IMU- und vertikale Dynamik          |
| YawRate                     | Gierbewegung                        |
| Steering Angle              | Lenkungsmodell                      |
| Brake Pressure Front / Rear | Bremsmodell                         |
| Wheel Speeds                | Schlupf und Fahrzeuggeschwindigkeit |
| RPM                         | Antriebs- und Getriebemodell        |
| Gear                        | Gangwahl                            |
| APPS / TPS                  | Driver Inputs                       |

Damit wäre bereits eine datengetriebene Weiterentwicklung des Fahrdynamikmodells möglich.

Allerdings müssen die Signaldefinitionen, Radzuordnungen, Vorzeichen, Skalierungen und das zugehörige Fahrzeug-Setup verifiziert werden.

Insbesondere gleich oder ähnlich bezeichnete Wheel-Speed-Kanäle benötigen eine eindeutige Zuordnung.

## 18.3 Fehlende oder noch nicht nachgewiesene Referenzdaten

| Zielgröße                  | Aktueller Befund               |
| -------------------------- | ------------------------------ |
| HV-Batteriespannung        | Nicht explizit nachgewiesen    |
| HV-Batteriestrom           | Nicht explizit nachgewiesen    |
| Elektrische Motorleistung  | Nicht explizit nachgewiesen    |
| Gemessenes Motordrehmoment | Nicht explizit nachgewiesen    |
| Einzelradkräfte            | Nicht nachgewiesen             |
| Radlasten                  | Nicht nachgewiesen             |
| Reifentemperaturen         | Nicht ausreichend nachgewiesen |
| Federwege                  | Nicht ausreichend nachgewiesen |
| Ride Height                | Nicht nachgewiesen             |

Die vorhandenen `External Voltage`- und `BATT`-Kanäle weisen in den geprüften Ausschnitten Größenordnungen um 14 V auf. Daraus kann keine Validierung eines HV-Batteriemodells abgeleitet werden.

Für die Energie- und Batteriemodelle sind daher wahrscheinlich zusätzliche unabhängige Messdaten erforderlich.

---

# 19. Quantitativer Validierungsrahmen

Ich würde vier unterschiedliche Nachweisarten verbindlich voneinander trennen.

| Stufe                        | Bedeutung                                                       |
| ---------------------------- | --------------------------------------------------------------- |
| V1 – Analytical Verification | Prüfung gegen physikalisch oder analytisch bekannte Lösungen    |
| V2 – Numerical Regression    | Übereinstimmung mit einem definierten numerischen Referenzstand |
| V3 – Historical Validation   | Dokumentierte frühere Übereinstimmung mit realen Daten          |
| V4 – New Physical Validation | Neue reproduzierbare Prüfung anhand unabhängiger Messdaten      |

Eine Übereinstimmung des portierten Solvers mit dem historischen MATLAB-Solver ist ausschließlich V2. Sie beweist nicht automatisch die physikalische Richtigkeit des Modells.

## 19.1 Vorgeschlagene quantitative Kriterien

Die folgenden Grenzwerte sind **Vorschläge für eine initiale Validierungsbaseline**, keine bereits gemessenen Ergebnisse oder freigegebenen Requirements.

Sie setzen vergleichbare Fahrzeug-Setups, Umgebungsbedingungen und klar definierte Signale voraus.

| Größe                    | Primäre Metrik                    | Initiales Ziel                 |
| ------------------------ | --------------------------------- | ------------------------------ |
| Rundenzeit               | Relative Abweichung               | ≤ 2–3 %                        |
| Sektorzeit               | Relative Abweichung               | ≤ 5 %                          |
| Geschwindigkeitsprofil   | RMSE                              | ≤ 2 m/s                        |
| Geschwindigkeitsprofil   | P95 absoluter Fehler              | ≤ 4 m/s                        |
| Apex Speed               | Absoluter Fehler                  | ≤ 2 m/s                        |
| Längsbeschleunigung      | RMSE                              | ≤ 1 m/s²                       |
| Querbeschleunigung       | RMSE                              | ≤ 1 m/s²                       |
| Gierrate                 | RMSE                              | ≤ 0,15 rad/s                   |
| Einzelrad-Lenkwinkel     | RMSE                              | ≤ 0,035 rad                    |
| Bremspunkt               | Distanzabweichung                 | ≤ 5 m                          |
| Motorleistung            | Normalisierter RMSE               | ≤ 5–10 %                       |
| Nettoenergie pro Runde   | Relative Abweichung               | ≤ 5 %                          |
| Rekuperierte Energie     | Relative Abweichung               | ≤ 10 %                         |
| Batteriespannung         | Normalisierter Fehler             | ≤ 2 %                          |
| Batteriestrom            | Normalisierter RMSE               | ≤ 5–10 %                       |
| SOC                      | Absoluter Fehler                  | ≤ 2 Prozentpunkte              |
| Reifenkräfte             | Normalisiert auf nominale Radlast | ≤ 10 %                         |
| Numerische Energiebilanz | Residuum                          | ≤ 0,5 % des Energiedurchsatzes |

Die Grenzwerte für Gierrate, Kräfte und Leistung müssen später pro Anwendung und Modellfidelity konkretisiert werden. Eine pauschale Rundenzeitgrenze reicht beispielsweise nicht aus, um einen dynamischen Solver für Traction-Control-Entwicklung zu qualifizieren.

Außerdem ist ein Performance-Solver, der idealisierte Fahrereingaben annimmt, nicht ohne Weiteres direkt gegen eine beliebige real gefahrene Runde zu bewerten.

## 19.2 Messdatenaufbereitung

Für eine belastbare Validierung wird eine feste Verarbeitungskette benötigt:

```
Raw Measurement
       │
       ▼
Signal Identity / Units / Quality
       │
       ▼
Time Synchronization
       │
       ▼
Sensor Coordinate Transformation
       │
       ▼
Calibration / Offset Correction
       │
       ▼
Track Projection / Lap Alignment
       │
       ▼
Common Comparison Domain
       │
       ▼
Validation Metrics
       │
       ▼
Evidence Report
```

Die VCLP-Infrastruktur deckt Teile dieser Kette bereits ab. Die fahrzeugspezifischen Schritte wie Track Projection, Lap Alignment und Validation Metrics fehlen dagegen noch weitgehend.

## 19.3 Unabhängigkeit der Validierungsdaten

Es darf beispielsweise nicht die aus einer GPS-Linie berechnete Krümmung zusammen mit der gemessenen Geschwindigkeit zur Rekonstruktion einer Querbeschleunigung verwendet werden, um anschließend genau denselben mathematischen Zusammenhang als unabhängige Modellvalidierung auszugeben.

Eine unabhängige IMU-Messung wäre hierfür deutlich besser geeignet.

Ebenso sind die beiden offensichtlich verwandten TY17-Dateien nicht als zwei unabhängige Validierungsfahrten zu behandeln.

Parameterschätzung und Validierung sollten über getrennte Runs beziehungsweise Sessions erfolgen.

---

# 20. Priorisierte Findings der Bestandsaufnahme

Die bisher identifizierten Risiken lassen sich in drei Gruppen einordnen.

| ID    | Finding                                                                                      | Priorität |
| ----- | -------------------------------------------------------------------------------------------- | --------- |
| F-001 | Historisches LTS-Verhalten noch nicht reproduzierbar eingefroren                             | P0        |
| F-002 | Teilweise uneinheitliche physikalische Einheiten                                             | P0        |
| F-003 | Unterschiede in Koordinaten- und Vorzeichenkonventionen                                      | P0        |
| F-004 | Drittanbieterrechte an Reifen- und Kennfelddaten                                             | P0        |
| F-005 | MAT-Setup-Schemata historisch unterschiedlich                                                | P0        |
| F-006 | Kein vollständig verschaltetes zeitbasiertes SLX-Modell                                      | P0        |
| F-007 | Keine umfassende quantitative historische Validation Evidence gefunden                       | P0        |
| F-008 | Doppelte Pure-/Combined-Slip-Gleichungen                                                     | P1        |
| F-009 | Teilweise nicht konsequente Combined-Slip-Kopplung im LTS                                    | P1        |
| F-010 | Radlast-Indexierung im finalen Forward Pass fraglich                                         | P1        |
| F-011 | Wankmoment-Einheiten und laterale Lastverteilung                                             | P1        |
| F-012 | Brake-Bias-Prozentdefinition                                                                 | P1        |
| F-013 | Energie- und Leistungsbilanz bei Mehrmotorantrieb und Rekuperation                           | P1        |
| F-014 | Batterie-Kennfeldgrenzen und Zustandsindizes                                                 | P1        |
| F-015 | Sensitivitätsparameter und abgeleitete Fahrzeuggrößen                                        | P1        |
| F-016 | Track Resampling und Lap Closure                                                             | P1        |
| F-017 | Zeit und Distanz werden teilweise als austauschbare Darstellungsachsen behandelt             | P1        |
| F-018 | Kein gemeinsames Simulationsresultatmodell                                                   | P1        |
| F-019 | Native Reference Vehicle Applications noch nicht vollständig über alle Branches qualifiziert | P0        |
| F-020 | Teilweise experimentelle oder nicht ausgeführte MATLAB-Tests                                 | P0        |

Keines dieser Findings ist ein Auftrag zur unmittelbaren Änderung der bestehenden Software.

Insbesondere sollten die historischen Modellgleichungen nicht bereits während der Migration stillschweigend korrigiert werden. Sonst wäre im Anschluss nicht mehr nachvollziehbar, ob eine Abweichung durch die Portierung oder die physikalische Modelländerung entstanden ist.

---

# 21. Vorläufige Bewertung des Wiederverwendungspotenzials

Aus der bisherigen Untersuchung ergeben sich drei sehr klar unterschiedliche Kategorien.

| Modul                       | Herkunft     | Wiederverwendung                 |
| --------------------------- | ------------ | -------------------------------- |
| MDF4 Reader                 | VCLP         | Direkt                           |
| Session Library             | VCLP         | Direkt, ergänzen                 |
| Acquisition Manager         | VCLP         | Direkt                           |
| Engineering Common          | VCLP         | Direkt                           |
| Workspace Infrastructure    | VCLP         | Direkt                           |
| Native Runtime              | VCLP         | Unverändert                      |
| Virtual ECU                 | VCLP         | Direkt                           |
| Virtual CAN                 | VCLP         | Direkt                           |
| FL01–FL07                   | VCLP         | Als eingefrorene Library         |
| Lap-Time-Solver             | LTS          | Refaktorieren und portieren      |
| MF5.2                       | LTS          | Portieren und qualifizieren      |
| Track Generation            | LTS          | Extrahieren und weiterentwickeln |
| Apex-/Brake-Point-Solver    | LTS          | Portieren und verbessern         |
| Suspension Geometry         | LTS          | Extrahieren                      |
| Battery Maps                | LTS          | Importieren, Rechte prüfen       |
| Motor Maps                  | LTS          | Importieren, Rechte prüfen       |
| Setup Presets               | LTS          | Versioniert migrieren            |
| Sensitivity Analysis        | LTS          | Generalisieren                   |
| Replay Displays             | LTS/VCLP     | Funktional konsolidieren         |
| Dynamische Plant Simulation | SLX/LTS/FL06 | Neu komponieren                  |
| Model Validation Engine     | LTS/VCLP     | Neu auf vorhandenen Grundlagen   |
| Optimization Engine         | LTS/VCLP     | Neu auf vorhandenen Grundlagen   |

**Der größte Entwicklungsaufwand dürfte nicht darin liegen, die gesamte vorhandene Funktionalität neu zu programmieren, sondern darin, Modelle, Daten, Einheiten, Schnittstellen und numerische Semantiken sauber zu vereinheitlichen.**

---

# 22. Das daraus entstehende Produktpotenzial

Aus den beiden Repositories ergibt sich ein deutlich größerer möglicher Funktionsumfang als bei einer klassischen Lap-Time-Simulation.

| Engineering Workbench   | Möglicher Schwerpunkt                                     |
| ----------------------- | --------------------------------------------------------- |
| Measurement Workbench   | Live/Offline-Messdaten, Math Channels, Filter             |
| Track Workbench         | GPS, Strecken, Sektoren, Racing Lines                     |
| Vehicle Setup Workbench | Fahrzeugvarianten, Parameter, Setup-Vergleich             |
| Tire Workbench          | MF-Modelle, Kraftkennfelder, GGV, Parameteridentifikation |
| Suspension Workbench    | Hardpoints, Kinematik, Rollcenter, Motion Ratios          |
| Aerodynamics Workbench  | Aero Maps, Balance, Ride Height, DRS                      |
| Powertrain Workbench    | Drehmoment, Übersetzung, Wirkungsgrad, Leistungsgrenzen   |
| Energy Workbench        | Energiebilanz, Batterie, Rekuperation                     |
| Simulation Workbench    | Lap-Time- und Dynamic Simulation                          |
| SIL Workbench           | Native VCLP-Applikationen mit physikalischer Plant        |
| Validation Workbench    | Simulation gegen reale Messdaten                          |
| Optimization Workbench  | Parameterstudien, Setup- und Strategieoptimierung         |
| Reporting Workbench     | Automatisierte Engineering-Reports                        |

Diese Workbenches müssen nicht jeweils separate Anwendungen darstellen. Im Gegenteil: Sie könnten später auf derselben SysInspect-Anwendung, demselben Datenzugriff, derselben Workspace-Infrastruktur und denselben physikalischen Modellkomponenten aufbauen.

Das wäre eine wesentliche Differenzierung gegenüber einer reinen Telemetrie- oder Laptime-Anwendung.

---

# 23. Empfohlener weiterer Ablauf innerhalb Phase 1

Bevor wir Phase 2 mit verbindlichen Architekturentscheidungen beginnen, würde ich die Bestandsaufnahme in folgende Review-Pakete unterteilen.

| Review-Paket | Inhalt                                           | Status                             |
| ------------ | ------------------------------------------------ | ---------------------------------- |
| VE-A01       | Repository Baseline und File Inventory           | Weitgehend abgeschlossen           |
| VE-A02       | LTS Solver und Model Equation Inventory          | Weitgehend analysiert              |
| VE-A03       | Tire Model Deep Review                           | Erste Analyse abgeschlossen        |
| VE-A04       | Simulink Model Inspection                        | Strukturelle Analyse abgeschlossen |
| VE-A05       | Vollständiger GUI-/Feature-Audit                 | Teilweise abgeschlossen            |
| VE-A06       | Vehicle Setup und MAT Data Inventory             | Teilweise abgeschlossen            |
| VE-A07       | Measurement Data und Validation Inventory        | Teilweise abgeschlossen            |
| VE-A08       | VCLP Data Engine und GUI Review                  | Weitgehend analysiert              |
| VE-A09       | Function Library Reuse Review                    | Weitgehend analysiert              |
| VE-A10       | Native Reference Applications und SIL Review     | Teilweise abgeschlossen            |
| VE-A11       | Historische Implementierungen und ClusterManager | Teilweise abgeschlossen            |
| VE-A12       | Vollständige Feature- und Dependency-Matrix      | Revision 0.1 vorhanden             |
| VE-A13       | Independent Verification Strategy                | Entwurf vorhanden                  |
| VE-A14       | Phase 1 Consolidation Review                     | Offen                              |

Als nächsten fachlichen Schwerpunkt würde ich **VE-A02, VE-A03, VE-A05 und VE-A06 vollständig abschließen**. Insbesondere sollten alle existierenden LTS-Berechnungsfunktionen mit ihrem tatsächlichen Aufrufpfad, ihren Gleichungen, Einheiten, Inputs, Outputs und Abhängigkeiten in einem Model Inventory erfasst werden.

Dadurch könnten wir später beispielsweise eine einzelne Pacejka-Funktion, die Radlastberechnung oder das Track-Resampling unabhängig migrieren und qualifizieren, ohne bereits die gesamte Engineering Workbench aufbauen zu müssen.

---

# 24. Review-Status und Guardrails

| Guardrail                                                      | Status      |
| -------------------------------------------------------------- | ----------- |
| Keine Implementierung begonnen                                 | Eingehalten |
| Keine Branch-Erstellung                                        | Eingehalten |
| Keine Repository-Änderungen                                    | Eingehalten |
| Keine Änderungen an `main`                                     | Eingehalten |
| Keine Änderungen an `MCU_Sim`                                  | Eingehalten |
| Baltic Racing LTS unverändert erhalten                         | Eingehalten |
| FL01–FL07 unverändert                                          | Eingehalten |
| FL08 nicht beeinflusst                                         | Eingehalten |
| R05 bleibt geschlossen                                         | Eingehalten |
| Python bleibt Standardrecorder                                 | Eingehalten |
| Keine Änderung an ABI oder Calibration Authority               | Eingehalten |
| Keine synthetischen Ersatzoutputs für native ECU-Applikationen | Eingehalten |
| Drittanbieterrechte separat betrachtet                         | Eingehalten |
| Keine neuen Tests als bestanden ausgegeben                     | Eingehalten |

Die wesentliche Einschränkung dieses Reviews ist, dass ein vollständiger lokaler Git-Checkout in der verfügbaren Umgebung nicht möglich war. Der GitHub-Zugriff funktionierte jedoch, einschließlich der gezielten binären Untersuchung von SLX- und MAT-Dateien.

MATLAB-Objektserialisierungen, sämtliche historischen Messdateien, alle GUI-Callbacks und der vollständige FL08-Integrationsstand wurden noch nicht abschließend untersucht. Es wurde keine neue MATLAB-, Simulink-, C++- oder Python-Regression ausgeführt.

**Phase 1 ist damit substanziell begonnen, aber noch nicht freigabefähig abgeschlossen. Phase 2 bleibt offen.**

Meine vorläufige technische Schlussfolgerung ist, dass SysInspect langfristig tatsächlich zu einer integrierten Vehicle Performance Engineering Workbench ausgebaut werden kann, ohne große Teile der bestehenden Arbeit zu verwerfen. Die Baltic-Racing-LTS liefert die physikalische und motorsportspezifische Grundlage; VCLP liefert bereits einen erheblichen Teil der dafür benötigten Daten-, Ausführungs-, Measurement-, Calibration- und Engineering-Infrastruktur.
