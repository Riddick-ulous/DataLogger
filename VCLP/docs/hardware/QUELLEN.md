# Lokale Herstellerunterlagen

Abgerufen am 06.12.2026. Dateien aus den Luckfox-Repositories sind auf die
angegebenen Git-Commits gepinnt. SHA-256 ermöglicht den späteren Vergleich
mit der hier abgelegten Arbeitskopie. Rechte und aktuelle Revisionen liegen
bei den jeweiligen Herausgebern.

| Lokale Datei | Typ / Geltung | Originalquelle | SHA-256 |
| --- | --- | --- | --- |
| [RK3506B_Luckfox.pdf](datasheets/RK3506B_Luckfox.pdf) | SoC-Datenblatt RK3506B | [Luckfox Lyra docs](https://github.com/LuckfoxTECH/Luckfox-Lyra-docs/blob/323469ae311b79d6b6624a7ce3e805c3147b2a2c/Docs/datasheets/Rockchip-RK3506B-Datasheet.pdf) | `f5d39c3a1a5c7fb6705263f006f7bbea73e018ed8be982edcd403f435de0bf6a` |
| [RK3576_Luckfox_V1.6.pdf](datasheets/RK3576_Luckfox_V1.6.pdf) | SoC-Datenblatt RK3576, Rev. 1.6 | [Luckfox Omni3576 docs](https://github.com/LuckfoxTECH/Luckfox-Omni3576-docs/blob/017f063c263ffb0ec94b7b0ecacb03beeee21291/Docs/datasheets/Rockchip_RK3576_Datasheet_V1.6-20250930.pdf) | `6191ff75b016517107bc5932dac66b0630b3091c3c52044cd2e7f940e8d551a3` |
| [Core3576_Hardware_Design_Guide.pdf](guides/Core3576_Hardware_Design_Guide.pdf) | Core3576-Modul, Hardwareentwurf | [Luckfox Omni3576 docs](https://github.com/LuckfoxTECH/Luckfox-Omni3576-docs/blob/017f063c263ffb0ec94b7b0ecacb03beeee21291/Hardware/Core3576_Hardware_Design_Guide.pdf) | `2f5ab1a1927a719d7a59534df06de1cc32fb8055ef865c215167f7d44d295094` |
| [Core3576_Pinout.xlsx](pinouts/Core3576_Pinout.xlsx) | Core3576-Modul, Pinbelegung | [Luckfox Omni3576 docs](https://github.com/LuckfoxTECH/Luckfox-Omni3576-docs/blob/017f063c263ffb0ec94b7b0ecacb03beeee21291/Hardware/Core3576-Pinout.xlsx) | `db6d818c512ef2411bbc3c6802a2c45e9ebb18af4d67de4bfefa6e7359194689` |
| [Luckfox_Lyra_Pi_reference.pdf](schematics/Luckfox_Lyra_Pi_reference.pdf) | RK3506B-Entwicklungsboard, **Referenz** | [Luckfox Lyra docs](https://github.com/LuckfoxTECH/Luckfox-Lyra-docs/blob/323469ae311b79d6b6624a7ce3e805c3147b2a2c/Hardware/Schematic/Luckfox-Lyra-Pi.pdf) | `f84b0e7fded5128291f51482d6b31943859eff9d9c5a6f53faf4ebdd82f1229f` |
| [Luckfox_Omni3576_reference.pdf](schematics/Luckfox_Omni3576_reference.pdf) | RK3576-Entwicklungsboard, **Referenz** | [Luckfox Omni3576 docs](https://github.com/LuckfoxTECH/Luckfox-Omni3576-docs/blob/017f063c263ffb0ec94b7b0ecacb03beeee21291/Hardware/Schematic/Omni3576.pdf) | `6e402fced210e38a9f1606341d05962d3e2a1ee419c48292d6778ae62abc3af9` |
| [NanoPi_M5_LP4X_2411.pdf](schematics/NanoPi_M5_LP4X_2411.pdf) | NanoPi M5, LPDDR4X, Revision 2411 | [FriendlyElec Wiki](https://wiki.friendlyelec.com/wiki/images/1/10/NanoPi_M5_LP4X_2411_SCH.PDF) | `c202b242c8a5797a2ad6eaaded3a0d2a298776a01890d09a7c503fb863a13d02` |
| [NanoPi_M5_LP5_2411.pdf](schematics/NanoPi_M5_LP5_2411.pdf) | NanoPi M5, LPDDR5, Revision 2411 | [FriendlyElec Wiki](https://wiki.friendlyelec.com/wiki/images/9/97/NanoPi_M5_LP5_2411_SCH.pdf) | `7c97c362ea28976abf530c57c4f53710a2775c4207855026095b18e0c07e3519` |

## Noch zu beschaffen oder zu bestätigen

- Exakte Core3506-/Core3576-SKU, Boardrevision und Carrier-Schaltplan des realen P1-Aufbaus.
- Core3506-Modul-Pindefinition: Die [Luckfox-Downloadseite](https://wiki.luckfox.com/Luckfox-Lyra/Download/) verweist auf `Core3506.xls`; die Datei war im angegebenen GitHub-Repository beim Abruf nicht vorhanden. Bis zur Beschaffung keine Pinzuordnung daraus ableiten.
- BSP-Commit, passende Images, Flash-/Recovery-Werkzeuge und Lizenzstand je tatsächlich beschafftem Board.
- Für NanoPi M5: konkrete RAM-/Speichervariante und Abgleich mit dem zugehörigen Schaltplan.
