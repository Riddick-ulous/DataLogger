# BUILD-011C-04 physical result and 05B CAN vector acceptance

Operator console evidence 2026-12-17, fixed trial directory
011C-04-RT-A, runner commit 43fd1456099019a436b45ea4d2140703e1048d42.
Coordinator RAM_VERIFIED, active/previous_good null, same owner at activation
and verification. RT-A reported fresh nonzero matching transaction and boot
epoch 77472795 (old 145383684), source=1 and reviewed canonical FIT
90c3b8f2c9803fe649776403c9df647da47d20540766dfac03baeedb2abc5fe8.
At uptime 4304 ms, core heartbeats 36/37/37, progressing=true, healthy=7,
fatal/core errors=0. op5 returned live_mask=3, latest=0, oldest=1,
counts=0/0/0/0, invalid=0, errors=0/0, sticky IRQ=0/0, no gap.
Physical RAM activation and initial passive CAN controller initialization
PASS on operator console evidence; raw journal/receipt/UART not independently
reviewed. Project activation false, generation null. The management can=0
field does not represent the new op5 live mask. Physical frame reception
not yet tested. No new reboot, transfer or flash required.

05B runner ibn_011c05.py uses the verified RAM journal, exact image and
existing Link with boot/FIT checks. Local lock; read-only on target.
Run on the isolated bench with only one DUT CAN channel connected at a
time, normal active external ACK participant and a CAN-FD-capable generator
at 1 Mbit/s nominal, 4 Mbit/s data. Wait for READY; send the four listed
vectors individually at low rate. Repeat with bus=1. It checks matching
classical/FD and standard/extended ID, payload, DLC, BRS, local timestamp
order, health and no observed diagnostic gaps/error increments. This is
not a throughput, FIFO losslessness, timing, TX or production application
qualification. Capture external generator trace for independent comparison.
Use a fresh JSONL evidence filename for each test. No activation API called.

Executed 8 new unittest methods (both buses, timeout, wrong payload,
wrong bus, overwrite, fault, boot change, timestamp regression) on
Python 3.13.5 Linux with scripted fixtures, 8/8 PASS. Original scoped
64-test regression not rerun this turn. Native Windows and physical
CAN vectors pending. No new SDK build or CI run.
