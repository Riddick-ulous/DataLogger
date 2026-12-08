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
