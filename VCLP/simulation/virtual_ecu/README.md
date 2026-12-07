# WP5.03 Virtual ECU foundation

`model.py` is a deterministic Linux/Windows host model of three logical nodes,
four reserved user-core identities per node, a virtual nanosecond clock and a
mock packet transport. Event ordering at equal timestamps is
`(time, node, core, task, insertion sequence)`. Fault events have core `-1`,
so they run before transport and tasks on the same node. A packet from an old
boot or across a down link/stopped node is recorded as `stale_boot` or `gap`.
Stopping one node skips its scheduled tasks without stopping healthy peers.
Source values
are keyed by seed, node, producer and event index once, independent of client
subscriptions. No wall clock, network or target WCET is involved.

Run `python -m unittest discover -s tests/virtual_ecu -v` from `VCLP/`.
The suite covers the host foundation of SIL-001/002/003. Native host SDK apps,
real Catalog/wire adapters, scheduler semantics, CAN, Engineering handshake,
dataset control and full SIL acceptance remain dependent on WP1.07 and other
runtime integrations. This model does not emulate ARM binaries or claim target
timing.
