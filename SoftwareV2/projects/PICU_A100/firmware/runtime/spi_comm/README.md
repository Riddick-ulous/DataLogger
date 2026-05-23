# SPI Communication Layer

Die bestehende Top-Level-Kette im Repository bleibt:

```text
PC-Tool <-> simuliertes Device
```

Dieser Baustein lebt **innerhalb** des simulierten Devices. Beim `power_on` kann das Device optional den internen STM32-Simulator starten und die SPI-Kommunikationsschicht initialisieren.

```text
simuliertes Device / Raspberry-Logger-Runtime
  -> spi_comm
     -> StmTransport
     -> STM32 oder STM32Simulator
     -> CanTransport
     -> vcan0 / echter CAN-Bus
```

## Struktur

```text
projects/PICU_A100/firmware/runtime/spi_comm/
  spi_protocol.py
  can_types.py
  multi_spi_transport.py
  real_multi_spi_transport.py
  stm_multi_spi_simulator.py
  gpio_sim.py
  bootloader_sim.py
  stm_control_client.py
  stm_data_client.py
  stm_service_client.py
  factory.py
  stm_core/
```

## vcan0 Setup

```bash
sudo modprobe vcan
sudo ip link add dev vcan0 type vcan
sudo ip link set vcan0 up
```

## Simulationsstart

Der normale Device-Pfad bleibt unverändert. `PICU_A100` startet den `spi_comm`-Layer jetzt standardmäßig über die Projektkonfiguration in `projects/PICU_A100/project.toml`:

```toml
[spi_comm]
enabled = true
simulation_mode = true
can_channel = "vcan0"
timeout_s = 1.0
```

Für die interne STM-Simulation explizit per CLI:

```bash
python projects/PICU_A100/firmware/runtime/power_on.py --spi-comm --stm-sim
```

Optional mit explizitem CAN-Kanal:

```bash
python projects/PICU_A100/firmware/runtime/power_on.py --spi-comm --stm-sim --stm-can-channel vcan0
```

Zum Deaktivieren trotz Projektdefault:

```bash
python projects/PICU_A100/firmware/runtime/power_on.py --no-spi-comm
```

## Platzhalter heute

- `SimSpiTransport` ist die erste lauffähige Simulationsschicht.
- `RealMultiSpiTransport` ist bewusst nur ein Stub für die späteren 3 realen SPI-Busse.
- Das Protokoll ist jetzt als robuste Simulationsbasis mit 3 Bussen, Sequenznummern und CRC angelegt, aber noch nicht als finales Produktivprotokoll abgeschlossen.
- Unter `stm_core/` liegt die minimale portable C-Core-Struktur, die später sowohl nativ als Simulator-Basis als auch auf dem STM32 genutzt werden soll.
