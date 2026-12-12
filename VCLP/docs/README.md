# VCLP-Wissensbasis: Boards und MPUs

Stand: 12.12.2026. Die P1-Architektur sieht zwei RK3506B-RT-Nodes und einen
RK3576-Linux-Node vor. SN#00 nutzt zwei Luckfox Lyra Pi A als reale
Entwicklungsboards; der Linux-Node ist noch nicht vorhanden. Core3506 und
Core3576 bleiben Modulreferenzen. Das NanoPi M5
ist ein **nicht freigegebener** RK3576-Alternativkandidat. Konkrete Bestellnummern,
Boardrevisionen und Pinbelegungen für den Prüfaufbau sind noch offen; siehe
[Hardware-Blocker](../hardware/p1/BLOCKERS.md).

- [Lokale Datenblätter, Schaltpläne und Herkunft](hardware/QUELLEN.md)
- [Handbücher, SDKs und Beispielprojekte](hardware/BEISPIELCODE.md)
- [Luckfox Lyra Wiki – Engineering-Auswertung, AMP, SDK, Recovery und Peripherie](hardware/LUCKFOX_LYRA_WIKI.md)
- [SN#00 – physische IBN-Evidenz](../hardware/p1/SN00-IBN01-02.md)

## Wegweiser

| Rolle | Modul/Board | Lokale Unterlagen | Hersteller-Handbuch |
| --- | --- | --- | --- |
| RT A und RT B | Lyra Pi A (SN#00), Core3506 als Modulreferenz | [RK3506B-Datenblatt](hardware/datasheets/RK3506B_Luckfox.pdf); [Lyra-Pi-Referenzschaltplan](hardware/schematics/Luckfox_Lyra_Pi_reference.pdf) | [Core3506](https://wiki.luckfox.com/Core3506/) und [Lyra-Dokumentation](https://wiki.luckfox.com/Luckfox-Lyra/) |
| Linux | Core3576, RK3576 | [RK3576-Datenblatt](hardware/datasheets/RK3576_Luckfox_V1.6.pdf); [Hardware Design Guide](hardware/guides/Core3576_Hardware_Design_Guide.pdf); [Pinout](hardware/pinouts/Core3576_Pinout.xlsx); [Omni3576-Referenzschaltplan](hardware/schematics/Luckfox_Omni3576_reference.pdf) | [Omni3576-Dokumentation](https://wiki.luckfox.com/Luckfox-Omni3576/Luckfox-Omni3576-quick-start/) |
| Alternative | NanoPi M5, RK3576 | [LPDDR4X-Schaltplan](hardware/schematics/NanoPi_M5_LP4X_2411.pdf); [LPDDR5-Schaltplan](hardware/schematics/NanoPi_M5_LP5_2411.pdf) | [NanoPi-M5-Handbuch](https://wiki.friendlyelec.com/wiki/index.php/NanoPi_M5) |

Die Lyra-Pi- und Omni3576-Schaltpläne zeigen **Entwicklungsboards**, nicht den
endgültigen VCLP-Carrier oder die verbindliche Belegung der Core-Module. Auch
ein SoC-Datenblatt bestätigt nicht, dass eine Schnittstelle auf dem konkreten
Board herausgeführt und gleichzeitig nutzbar ist. Für WP2.01 sind daher exakte
SKU, Revision, Carrier-Schaltplan, Pinmux und BSP-Stand separat zu erfassen.

Die lokalen Herstellerdateien dienen als Arbeitskopien. Vor Hardware-Freigabe
Revision und Prüfsumme mit der gewählten SKU abgleichen; sie sind kein Ersatz
für Bench-Messungen oder einen Hardware-Pass.
