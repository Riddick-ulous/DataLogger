# Handbücher, SDKs und Beispielprojekte

Stand: 12.12.2026. Diese Links sind Einstiegspunkte, **keine gepinnten oder
validierten BSP-Abhängigkeiten**. Vor Übernahme in VCLP Commit, Lizenz,
Toolchain und Boardrevision prüfen. Beispielcode für ein Entwicklungsboard
ist nicht automatisch auf dem Core-Modul oder dem VCLP-Carrier lauffähig.

## Core3506 / RK3506B

Die vertiefte, quellenbezogene [Luckfox-Lyra-Wiki-Auswertung](LUCKFOX_LYRA_WIKI.md)
enthält die AMP-Referenz, konkrete Board-Konfigurationsnamen, Build-/Recovery-
Hinweise und offene Nachweise für SN#00. Sie ersetzt keinen BSP-Audit.

| Thema | Link | Nutzen |
| --- | --- | --- |
| Modulhandbuch | [Luckfox Core3506](https://wiki.luckfox.com/Core3506/) | Varianten, Modul-Pinout und Basisdaten. |
| Downloads | [Luckfox Lyra](https://wiki.luckfox.com/Luckfox-Lyra/Download/) | Datenblätter, Board-Schaltpläne und SDK-Downloadpfad. |
| SDK-Image-Build | [SDK Image Compilation](https://wiki.luckfox.com/Luckfox-Lyra/SDK-Image-Compilation/) | Build- und Boardkonfiguration als Ausgangspunkt. |
| Device Tree | [SDK Device Tree Overview](https://wiki.luckfox.com/Luckfox-Lyra/Device-Tree/) | Board-Dateien und Pinmux-Einstieg. |
| AMP | [Multi-Core Architecture](https://wiki.luckfox.com/Luckfox-Lyra/Multi-Core-Architecture-Introduction/) | dokumentierte AMP-Konfigurationen. |
| RTOS | [RT-Thread Development](https://wiki.luckfox.com/Luckfox-Lyra/RT-Thread/) | RT-Thread-Beispiel und Build-Ablauf. |
| CAN-Beispiel | [Luckfox Lyra Plus CAN](https://wiki.luckfox.com/Luckfox-Lyra/Luckfox-Lyra-Plus/CAN/) | Linux-/Device-Tree-Beispiel; **nicht** Nachweis für Core3506-Pins oder VCLP-Latenz. |
| SDK-Kandidat | [ArmSoM rk3506-rkr4.2-sdk](https://github.com/ArmSoM/rk3506-rkr4.2-sdk) | Vergleichsquelle aus Architekturplanung; kein bestätigtes Luckfox-BSP. |

## Core3576 / RK3576

| Thema | Link | Nutzen |
| --- | --- | --- |
| Modul und Board | [Luckfox Omni3576](https://wiki.luckfox.com/Luckfox-Omni3576/Luckfox-Omni3576-quick-start/) | Einstieg für Core3576 und Omni3576. |
| Downloads | [Luckfox Omni3576](https://wiki.luckfox.com/Luckfox-Omni3576/Download/) | Hardwaredateien, Images, SDK und Tools. |
| SDK-Aufbau | [SDK Environment Deployment](https://wiki.luckfox.com/Luckfox-Omni3576/Luckfox-Omni3576-SDK/) | Build-Umgebung und Boardkonfiguration. |
| CAN-Beispiel | [Omni3576 CAN](https://wiki.luckfox.com/Luckfox-Omni3576/Debian12/Omni3576-pinout/CAN/) | Device-Tree- und SocketCAN-Beispiel des Entwicklungsboards. |
| GPIO-Beispiel | [Omni3576 GPIO](https://wiki.luckfox.com/Luckfox-Omni3576/Debian12/Omni3576-pinout/GPIO/) | GPIO-Zugriff und Pinbeispiele des Entwicklungsboards. |

## NanoPi M5 (Alternative, noch nicht ausgewählt)

| Thema | Link | Nutzen |
| --- | --- | --- |
| Gesamthandbuch | [FriendlyElec NanoPi M5](https://wiki.friendlyelec.com/wiki/index.php/NanoPi_M5) | Pinout, Boot, Betriebssysteme, Build und Peripherie. |
| Image-Build | [friendlyarm/sd-fuse_rk3576](https://github.com/friendlyarm/sd-fuse_rk3576/tree/kernel-6.1.y) | SD-/eMMC-Images und Build-Skripte. |
| BSP-Kernel | [friendlyarm/kernel-rockchip](https://github.com/friendlyarm/kernel-rockchip/tree/nanopi6-v6.1.y) | Hersteller-Kernel, Board-DTS und Treiber. |
| U-Boot | [friendlyarm/uboot-rockchip](https://github.com/friendlyarm/uboot-rockchip/tree/nanopi5-v2017.09) | Hersteller-Bootloader-Zweig laut NanoPi-M5-Handbuch. |
| Automatisierter Image-Build | [Actions-FriendlyWrt](https://github.com/friendlyarm/Actions-FriendlyWrt) | Beispiel für reproduzierbare FriendlyWrt-Images. |

## Auswahl- und Nachweisfragen

Für WP2.01 und WP2.04 müssen die realen Boards insbesondere 2 × CAN und
2 × Ethernet je RK3506B, den direkten RT-Link, PPS/Timer/Debug sowie
gleichzeitige Pinmux-/IRQ-/DMA-Nutzung belegen. Für den RK3576-Pfad sind
Dual-GbE, NVMe, Kameras, PTP/PHC und die konkrete Linux-/BSP-Version zu
prüfen. Die offenen Punkte stehen in [P1 evidence and blockers](../../hardware/p1/BLOCKERS.md).
