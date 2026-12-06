# RK3576_NANOPI_M5 – möglicher P1-Board-Kandidat

Status: **Kandidat / nicht freigegeben oder validiert**. Ergänzung nach ARCH Rev. 1.6; keine Änderung an AR01–AR56 oder am P2-Freeze. FriendlyElec NanoPi M5 als Alternative zum Luckfox-RK3576-Entwicklungsboard; konkrete SKU, RAM-Größe und Lieferumfang beim Einkauf festlegen. RK3576 bleibt die SoC-Basis. Keine Änderung der zwei RK3506B-Runtimes oder der vier dedizierten User-Kerne.

## Vor Auswahl nachweisen (WP2.01, WP2.12, WP2.13, TP08, TP15)

- Beide Gigabit-Ethernet-Schnittstellen gleichzeitig; Zuordnung intern/extern und PTP/Hardware-Timestamping prüfen.
- NVMe, Bootmedium, Hersteller-BSP/Device Tree und reproduzierbares Image.
- Zwei MIPI-Kameras gleichzeitig mit Ziel 1080p60; Trigger/Zeitsynchronisation, ISP/VPU/NPU, GNSS/IMU, Audio, Funk und thermische Dauerlast.
- Board-spezifische Pinouts, Treiber und Stromversorgung; Unterschiede zum späteren Luckfox-Carrier kapseln.

Herstellerreferenz: https://wiki.friendlyelec.com/wiki/index.php/NanoPi_M5 . Diese Notiz ist keine verifizierte BOM und keine Bestätigung der Bestellbarkeit.
