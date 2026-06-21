# SPI Communication Layer

This package contains the internal Raspberry-to-STM communication layer for the
PICU_A100 simulated device. It is not a second device runtime and it is not part
of the PC-facing network receiver. The PC-facing tool chain already exists above
this layer.

```text
PC tool
  <-> simulated device / Raspberry logger runtime
      <-> spi_comm
          <-> STM32 simulator or real STM32
              <-> virtual CAN or real CAN
```

## Boundaries

- `power_on.py` owns device startup and creates the SPI communication context.
- `factory.py` creates either the simulated or real multi-SPI transport stack.
- `manager.py` owns startup, STM readiness, and the periodic STM heartbeat.
- `traffic_monitor.py` records SPI traffic from the transport boundary.
- `status_store.py` writes the latest STM status snapshot into device state.
- `multi_spi_transport.py` is the local simulated transport for the three SPI buses.
- `real_multi_spi_transport.py` is the hardware-facing placeholder for the real
  `/dev/spidevX.Y` implementation.
- `stm_multi_spi_simulator.py` owns simulated STM state and command handling.
- `stm_control_client.py`, `stm_data_client.py`, and `stm_service_client.py` are
  the Raspberry-side clients. Runtime code should use these clients instead of
  building SPI frames directly.
- `spi_protocol.py` is the Python reference for the current simulation frame
  format. The later C core must stay aligned with this protocol.

## Bus Model

```text
SPI0_CONTROL
  Status, heartbeat, logging control, CAN filter setup, GPIO, ADC, errors.

SPI1_DATA
  STM telemetry batches, CAN/CAN-FD RX batches, CAN/CAN-FD TX batches, queue status, later high-rate data.

SPI2_SERVICE
  Bootloader and service commands, firmware update stubs, recovery actions.
```

Commands are intentionally routed to one bus only. If a command is sent on the
wrong bus, the STM side responds with `ResponseStatus.WRONG_BUS`.

## Startup

The layer is configured through `projects/PICU_A100/project.toml`:

```toml
[spi_comm]
enabled = true
simulation_mode = true
can_channel = "vcan0"
timeout_s = 1.0
heartbeat_interval_s = 1.0
boot_timeout_s = 2.0
monitor_enabled = true
monitor_log_lines = 1000
monitor_log_files = 10
monitor_log_max_bytes = 1048576
monitor_clear_on_start = true
spi0_speed_hz = 1000000
spi1_speed_hz = 8000000
spi2_speed_hz = 1000000
spi0_device = "/dev/spidev0.0"
spi1_device = "/dev/spidev0.1"
spi2_device = "/dev/spidev0.2"
spi_mode = 0
spi_bits_per_word = 8
spi_bit_order = "msb"
spi_cs_polarity = "active_low"
```

STM signal and CAN routing are not configured in `project.toml`. They are a
deployed runtime artefact:

```text
projects/PICU_A100/artefacts/stm_io_config.toml
devices/<device>/artefacts/active/stm_io_config.toml
```

The artefact maps STM-side inputs to logger parameters and defines the STM
internal sample rate. It also configures the STM-edge virtual CAN/CAN-FD bus:

```toml
[stm.telemetry]
enabled = true
drain_interval_s = 0.1
batch_size = 128

[[stm.telemetry.channels]]
channel = "adc0"
parameter = "pBrakeFront"
scale = 50.0
offset = 0.0
rate_hz = 50.0

[stm.can]
enabled = true
mode = "virtual"
channel = "vcan0"
frame_format = "can_fd"
allow_classic_can = true
allow_can_fd = true
rx_queue_size = 256
tx_queue_size = 256
overflow_policy_rx = "drop_oldest"
overflow_policy_tx = "drop_newest"
loopback_enabled = false
```

Run the simulated device with the STM simulator enabled:

```bash
python projects/PICU_A100/firmware/runtime/power_on.py --spi-comm --stm-sim
```

Disable this layer for a plain device runtime:

```bash
python projects/PICU_A100/firmware/runtime/power_on.py --no-spi-comm
```

## vcan0 Setup

On Linux, the later SocketCAN path can use `vcan0`:

```bash
sudo modprobe vcan
sudo ip link add dev vcan0 type vcan
sudo ip link set vcan0 up
```

The current simulation does not require `python-can` unless SocketCAN is actively
used.

## Runtime Lifecycle

When `power_on.py` enables this layer, `SpiCommManager` creates the transport
stack, resets the simulated STM when available, waits for the STM application to
become ready, then starts a heartbeat loop on `SPI0_CONTROL`.

At application startup the Raspberry side sends the STM telemetry configuration
from `artefacts/active/stm_io_config.toml` once over `SPI0_CONTROL`
(`SET_TELEMETRY_CONFIG`). The STM simulator then samples its configured inputs
internally and buffers telemetry records. The Raspberry side drains those records
as batches over `SPI1_DATA` (`READ_TELEMETRY_BATCH`).

`READ_ADC` remains a low-rate diagnostic/control command. It is not the regular
high-rate measurement path.

## Phase 4 Raw CAN/CAN-FD

CAN sits at the STM boundary. The Raspberry side does not access simulator
objects directly in the normal path:

```text
Raspberry runtime
  <-> SPI1_DATA raw CAN batches
      <-> STM32MultiSpiSimulator
          <-> VirtualCanBus
              <-> VirtualCanNode(s)
```

Implemented phase-4 commands:

```text
SPI0_CONTROL  GET_CAN_STATUS
SPI0_CONTROL  APPLY_CAN_ROUTING_CONFIG
SPI0_CONTROL  GET_CAN_ROUTING_STATUS
SPI1_DATA     READ_CAN_RX_BATCH
SPI1_DATA     WRITE_CAN_TX_BATCH
```

`READ_CAN_RX_BATCH` and `WRITE_CAN_TX_BATCH` carry a compact explicit CAN batch
encoding in the SPI payload (`batch_hex`). The batch contains raw CAN/CAN-FD
frames only. There is no DBC decoding, signal mapping, or live-parameter binding
in phase 4; that belongs to phase 5 (`config CAN`).

## Phase 5 Artefact Boundary

Phase 5 keeps DBC and signal semantics above `spi_comm`.

```text
SysAdmin DBC import
  -> can_signal_catalog.toml
  -> can_config.toml
  -> can_routing_config.toml
  -> deploy to artefacts/active
  -> Raspberry runtime loads artefacts
  -> STM gets reduced routing config only
```

Current scaffold files:

```text
projects/PICU_A100/artefacts/can_signal_catalog.toml
projects/PICU_A100/artefacts/can_config.toml
projects/PICU_A100/artefacts/can_routing_config.toml
devices/<device>/artefacts/active/can_signal_catalog.toml
devices/<device>/artefacts/active/can_config.toml
devices/<device>/artefacts/active/can_routing_config.toml
```

The STM side still does not know DBC signal names, scaling, or GUI layout. It
continues to operate as a raw CAN/CAN-FD router at the SPI boundary.

## Phase 5B2 Routing Apply

The reduced routing artefact is now actively pushed into the STM layer during
startup:

```text
artefacts/active/can_routing_config.toml
  -> Raspberry runtime normalizes routing
  -> SPI0_CONTROL / APPLY_CAN_ROUTING_CONFIG
  -> STM activates routing atomically
```

Routing effects stay strictly raw-frame based:

- RX: only matching bus frames are queued for STM/Raspberry consumption
- TX: only matching STM-originated frames are accepted for bus egress
- status: `GET_CAN_STATUS` and manager snapshots expose `active_routing_config_hash`

This is still not DBC logic. The STM does not know signals, scaling, or
parameter names.

## Phase 5B3/C1 TX and RX-Simulation Layer

Above the raw STM boundary, the runtime now adds:

- TX signal control:
  - normalized CAN catalog lookup
  - signal encoding
  - TX message state with defaults / keep-last
  - controlled send over `SPI1_DATA`
- DBC-based RX simulation:
  - normalized catalog lookup
  - generated physical values
  - the same raw signal encoder
  - injection toward VirtualCanBus / STM RX

The STM still only sees raw frames. No DBC details cross this boundary.

## Phase 5B1 Runtime Decode Layer

Above the raw phase-4 SPI/CAN transport, the Raspberry runtime now has a
separate decode layer:

```text
SPI1_DATA raw CAN batch
  -> CanRuntimeBridge
  -> CanMessageLookup
  -> signal_decoder
  -> CanParameterStore
  -> logger/live provider
```

This layer reads normalized artefacts only. It does not parse DBC files at
runtime and it does not change the raw CAN monitor behavior.

CAN FD is supported in the frame model (`fd_format`, `brs`, `esi`, DLC 0..15,
payload up to 64 bytes). Classic CAN remains supported when
`allow_classic_can = true`.

Loopback is off by default. STM TX frames do not automatically re-enter STM RX
unless `loopback_enabled = true`. Simulated external nodes can still observe STM
TX frames and generate responses.

Overflow policies:

```text
drop_oldest  remove the oldest queued frame and accept the new one
drop_newest  reject the new frame and keep queue order stable
```

RX defaults to `drop_oldest` so the STM sees recent bus data. TX defaults to
`drop_newest` so already accepted transmit order remains stable.

The STM simulator reports a compact lifecycle state through `GET_STATUS`:

```text
reset -> boot_rom -> app_init -> app_running
```

If the service request GPIO is set during reset, the simulator enters
`bootloader` instead of `app_running`.

## Monitoring

SPI traffic is recorded at the transport boundary. This keeps the monitor useful
for both simulation and the later real SPI implementation.

Runtime files:

```text
devices/<device>/state/stm_status.json
devices/<device>/state/stm_telemetry.json
devices/<device>/state/system_logs/spi0_control.log
devices/<device>/state/system_logs/spi1_data.log
devices/<device>/state/system_logs/spi2_service.log
devices/<device>/state/system_logs/can0.log
```

Each SPI log is JSONL and FIFO-limited by `monitor_log_lines`; rotated archives
are limited by `monitor_log_files`.

The monitor status includes per-bus settings and a theoretical rolling bus load:

```text
bus_load_percent = recorded tx/rx frame bits over the rolling window / configured speed_hz
```

This is intended as an early overload indicator. It does not yet include chip
select gaps, driver overhead, DMA setup time, or later protocol-level wait
states.

FindSys receives a compact flattened STM summary:

```text
stm_enabled
stm_simulation_mode
stm_state
stm_app_running
stm_boot_mode
stm_logging_active
stm_heartbeat_count
stm_last_heartbeat_age_s
stm_last_error
```

Detailed traffic counters and the full STM status are available through the
device `status` command and in `stm_status.json`.

For a Textual live monitor over the normal PC-to-device network API:

```bash
python sysadmin/scripts/spi_monitor.py --device local-sim
```

For the CAN/CAN-FD monitor over the same network/session boundary:

```bash
python sysadmin/scripts/can_monitor.py --device local-sim
python sysadmin/scripts/can_monitor.py --device local-sim --once
```

The CAN monitor reads CAN traffic events (`can0.log` / event tap). It does not
consume productive CAN RX batches. Direct file mode exists only for local debug:

```bash
python sysadmin/scripts/can_monitor.py --local-files --device-root devices/local-sim
```

This requires an active SysAdmin session. The monitor can switch buses at runtime:

```text
0 SPI0_CONTROL
1 SPI1_DATA
2 SPI2_SERVICE
a all
p pause/resume
r raw frame hex
e errors only
l clear device monitor logs
q quit
```

For a one-shot network dump:

```bash
python sysadmin/scripts/spi_monitor.py --device local-sim --once
```

For local debug-only access to the device sandbox files:

```bash
python sysadmin/scripts/spi_monitor.py --local-files --device-root devices/local-sim
```

Direct file access is intentionally not the default path; real hardware access
must go through the network/session boundary.

Accepted and rejected TX attempts are visible in the CAN event log:

- `rpi_to_stm` with `status=tx_allowed`
- `rpi_to_stm` with `status=tx_rejected`
- `stm_to_bus` when the STM actually emitted the frame

## Portable STM Core

`stm_core/` contains the initial portable C skeleton. It must not depend on the
STM32 HAL or Linux APIs. Hardware access will go through a platform interface so
the same core can later be compiled for:

- native PC simulation
- STM32 firmware with HAL-backed platform functions

The Python simulator remains the executable reference while the protocol and
state-machine shape are still evolving.
