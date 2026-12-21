# WP5.03 Virtual ECU foundation

`model.py` is a deterministic Linux/Windows host model of three logical nodes:
Linux node 0 has no user core, RT node 1 owns cores 0–1 and RT node 2 owns
cores 2–3. It includes a virtual nanosecond clock and a
mock packet transport. Event ordering at equal timestamps is
`(time, node, core, task, insertion sequence)`. Fault events have core `-1`,
so they run before transport and tasks on the same node. A packet from an old
boot or across a down link/stopped node is recorded as `stale_boot` or `gap`.
Stopping one node skips its scheduled tasks without stopping healthy peers.
Source values
are keyed by seed, node, producer and event index once, independent of client
subscriptions. No wall clock, network or target WCET is involved.
`clock_step` faults set a node-local source-clock offset at a deterministic
virtual time and record both sides of the discontinuity. The virtual event
clock remains monotonic; reboot clears the node offset. This is a fault input
for later time-quality integration, not an implementation of PPS/PTP or the
Signal Store's quality propagation.

An optional wire port installs the existing ICD-04 `Receiver` only after a
caller-supplied session and snapshot sequence. It checks virtual-node identity,
CRC, Catalog slot types and sequence gaps through the shared codec. Invalid
or duplicate packets produce explicit `wire_reject` trace entries. This is a
host adapter; reboot or stop invalidates installed wire sessions until the
caller explicitly installs a new snapshot. HELLO negotiation and live
transport are still absent.

Run `python -m unittest discover -s tests/virtual_ecu -v` from `VCLP/`.
Run the checked-in fault scenario with
`python simulation/virtual_ecu/run_scenario.py simulation/virtual_ecu/scenarios/peer_fault.json --seed 42 --out out/sil/peer-fault.json`.
The JSON report contains the manifest hash, seed, ordered trace and trace
SHA-256; a repeated run with the same seed must match exactly.
The suite covers the host foundation of SIL-001/002/003. Native host SDK apps,
real Catalog/wire adapters, scheduler semantics, CAN, Engineering handshake,
dataset control and full SIL acceptance remain dependent on WP1.07 and other
runtime integrations. This model does not emulate ARM binaries or claim target
timing.

## Connected native CAN and stimulation

From `VCLP/`, after the pinned host build and MDF dependency setup in
[CI instructions](../../ci/README.md):

```sh
python -m unittest discover -s tests/sil -v
run=$(mktemp -d)
python -m simulation.virtual_ecu.connected_sil --build build/host --seed 42 --root "$run" > "$run/trace.json"
```

The run publishes the JSON trace and a Python-recorder session in `$run/run`.
The scenario sends Intel/mux and Motorola DBC frames into two logical buses.
The native executable decodes them into its Signal Store and runs the existing
C application. A host TX adapter encodes the committed publication as CAN FD
with BRS. Measurement and telemetry read the same native publication through
the shared Acquisition Manager. Two Engineering sessions compete for a typed
input override while the gain changes through a calibration transaction.

Seed 42 yields `[5, 4, 10, 8.5, 4, 13]` and commits 1 through 6. The readback
checks six unmodified decoded originals, six effective native outputs, twelve
directed Raw CAN frames, both calibration revisions and the exact bus-off
and recovery event times. Loopback Engineering stimulation is opt-in through
`--enable-stimulation`; disconnect and TTL remove session ownership.

### Model boundaries and admission

- The CAN engine admits up to eight logical buses, 256 outstanding frames
  per bus, 64 cyclic definitions and 64 scheduled controller transitions.
  The connected native bridge admits four fixture ports. Arbitration occurs
  at bus idle. The lower 11-bit base ID wins. At an equal base ID, standard
  format wins over extended. The extension and RTR break later ties, with
  local priority and insertion order resolving otherwise identical requests.
- Classical duration uses a fixed frame bit allowance, a worst-case
  dynamic stuffing allowance in the stuffable region and interframe space.
  FD uses separate nominal and data-phase allowances with a 17- or 21-bit
  CRC allowance. BRS enables the configured data bitrate for the latter.
  This models an upper allowance, not a bit-accurate ISO controller trace.
  Simulated delay changes ready time. Receiver loss and corruption are
  outcomes separate from a successful simulated send. Detected corruption
  drops delivery. The model has no physical retransmission, oscillator
  drift, error-counter transition or bus-off recovery-time guarantee.
- The configured virtual network uses seed, direction and send ordinal for
  deterministic loss and jitter. Each link has a bounded datagram queue.
  Rejoin retires packets queued in an earlier link incarnation. The existing
  ICD-04 receiver remains responsible for Catalog, sequence and wire integrity.
- Stimulation in this fixture is limited to one admitted Float64 input, eight
  owners, 64 piecewise-constant points per owner and a 60-second maximum
  TTL. Native task snapshots preserve the decoded original and mark effective
  quality as substituted. MDF retains selected IDs and original samples for
  decoded frames. Full owner/command audit history, multi-signal overrides
  and a deployed native TX API are open.

### Independent Reference Vehicle owners

The native reference executable accepts a Linux SIL node number (`1`
for RT-A or `2` for RT-B) and a logical start timestamp in nanoseconds.
It admits only that node's two User Cores. The no-argument executable
continues to support the original four-app qualification. Use the existing
Python `open_native_node` adapter for transport and lifecycle.

The split cold-start Deployment test runs the existing authenticated,
loopback Engineering service in a System process. A Host supervisor
keeps the native RT owners alive across System failures and hands the
replacement System process their local pipe endpoints. Only one System
process uses those endpoints at a time. Verification reads the native
participants and their executable, task, Dataset and first-commit
identities. The separate peer test drives logical time and existing
ICD-04 recovery while killing and recreating an RT owner.

Run under the pinned Host MDF environment after building the host preset.

```sh
python -m unittest discover -s tests/sil -p 'test_independent_reference_owners.py' -v
python -m unittest discover -s tests/sil -p 'test_split_reference_deployment.py' -v
```

Set `VCLP_REFERENCE_BUILD` to an alternate CMake build directory when
needed. The tests can write machine-readable evidence to the paths in
`VCLP_SPLIT_OWNER_EVIDENCE` and `VCLP_SPLIT_DEPLOY_EVIDENCE`.
