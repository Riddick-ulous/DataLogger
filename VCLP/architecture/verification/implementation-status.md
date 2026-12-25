# Implementation status — Run 001

## VCLP-INT-001 — Native Measurement and Telemetry bridge

**Focused Linux x86-64 Host integration: PASS.** On tested source
`30133205215e00caa24bae41b6e1ce5b5c973726`, an actual authored native commit
now crosses the existing `StoreReceiver` callback into a per-`ProjectRuntime`
VCPB v1 binary FIFO adapter. The adapter uses its own preallocated
`HostRecordBlocks` pool; NativeSession/HostProfileB Recording keeps its
separate transport. The Python receiver decodes bounded blocks on the existing
HostService cycle and calls the existing AcquisitionManager. Measurement and
Telemetry selection is deduplicated and updated through the existing control
strand. Native publication generation is fenced separately from deployment
generation.

The focused connected tests exercised a freshly compiled authored primary
application and an additional native task output, overlapping Measurement and
Telemetry clients, a depth-one Measurement queue under saturation, a disjoint
Telemetry output, concurrent native HostProfileB Capture, lease expiry and
release of the bridge. The observed default Publication pool was 16 × 2160
bytes (34,560 bytes); the connected run observed a one-block high-water mark.
The closed-reader test reports transport failure/loss and does not terminate
the native process with SIGPIPE. Native-only releases use a bounded `tick`
acknowledgement instead of output text rows, so bridge-delivered outputs do
not also enter Measurement through the legacy text route.

The independent T01 vectors cover all scalar codes, slot 65535, exact bits,
timestamps, sequence, epoch, quality and parameter revision, partial reads,
malformed lengths/version/count/types, stale owner generation and closed-reader
failure. `python -m unittest tests.measurement.test_acquisition -v` passed 4
tests. The new native-publication suite passed 4 tests; its import-only
`asammdf` stub was needed because no MDF APIs are used by those vectors. The
two connected authored regressions passed using import-only `asammdf` and
`mdfreader` stubs for test-module loading; both compiled and executed actual
native project code. Project Builder compilation, Python compile checks,
`git diff --check` and `python validate_plan.py` passed.
The existing paced native Capture and authored native commit-block tests also
passed (2 tests). The non-Linux adapter guard was added and verified: its
legacy text Measurement route remains active where the Linux-only bridge is
unavailable. Native publication status/control is not queried on those hosts.

**Still partial:** concurrent `NativeSession`/MDF writer readback (T04), full
existing LocalProjectDevice and multi-task suites, all pinned Telemetry tests,
full 16-client WP3.11 and eight-stream WP3.10 profiles, sustained slow-reader
stress and Q3 were not run. The current environment lacks pinned `asammdf`
and `mdfreader`, and `cmake` is unavailable; no MDF readback or full Q3 pass
is claimed. Unsupported native producer-loss counts are marked unavailable in
the block rather than inferred from the Recording Capture counter. Python
remains the default recorder. WP3.11, WP3.10 and G5 remain open.

Evidence: [native publication integration report](native-publications-measurement-telemetry-linux.json) ·
[current WP review](current-wp-review.json)

## Authored product-path capacity — MDF-001 and MDF-002

The full requests on `2855f76721edd59455d35ac71233359ff4d2ccae`
were rejected by authored output-count admission. The compiler now
uses the existing Catalog bounds and the approved 32,768-channel and
2,048,000-value/s Logging Table caps. The authored owner receives
committed values inline, so the legacy native measurement selector cap
is separate from its Catalog. Native publish attempts are bounded by
the size of the already allocated commit ring. The Python Capture path
uses a bounded window sized for a wide release or a 20 ms sustained
block. The existing independent user, System Core and calibration
lanes remain in use. The queue payload reservation is enforced during
bundle verification. Actual Python object, metadata and packing memory
remain measured separately.

The Linux Host workload builds real native C tasks through Project
Builder. It publishes deterministic UInt32 values and records through
the ordinary authored Host owner, Logging Table, Capture and Python
SegmentWriter. It also exercises four passive RX inputs via Classic
CAN and CAN FD, periodic System Core and the calibration checkpoint.
The run requests the original 60-second profiles. It stops on the first
terminal observation loss or at the 60-second acquisition deadline.
The independent reader verifies the values, source timestamps, source
sequences and quality of the retained native observations and checks
Raw CAN fields. The benchmark runs on tmpfs.

| Original criterion | Offered user values | Admitted user values/s | Observed native values transported | Recorded and independently verified | Result |
|---|---:|---:|---:|---:|---|
| MDF-001, 32,768 channels × 1 Hz × 60 s | 1,966,080 | 32,768 | 98,304 | 65,536 on 32,768 channels | FAIL. Writer queue loss after 2 logical seconds |
| MDF-002, 1,024 channels × 2 kHz × 60 s | 122,880,000 | 2,048,000 | 2,241,536 | 2,241,536 on 1,024 channels | FAIL. 60.02 wall seconds advanced 1.094 logical seconds |

MDF-001 committed 371,328,800 bytes. It spent 16.91 s in MDF block
append and 10.49 s in save across the retained prefix. The writer
queue peaked at ten windows, and lost 32,768 user observations, 1,000
raw frames and one Core window. End-to-end acquisition and drain
delivered about 1,772 verified user values/s. Peak System process RSS
including independent readback was 1,575,196 KiB.

MDF-002 committed 602,821,488 bytes. It transported about 37,349 user
values/s before drain and verified 35,680/s through drain. The text
sample request/reply path took 31.37 s and transferred 356,992,004
bytes. System CPU during acquisition was 59.95 s, of which 24.95 s
was on the dispatch thread. Native task process CPU was 6.08 s and
measured native RSS was 2,632 KiB. The writer's queue peaked at five
windows with zero queue loss over the short logical span. Independent
readback checked 1,096 Raw CAN frames, two periodic Core snapshots and
one calibration checkpoint. Its session is COMPLETE for that captured
span. The original paced qualification failed.

**Decision needed for the capacity path.** Use the existing native
Capture block pool and coherent Profile A writer as the opt-in
production data path for these two profiles, with the authored
deployment, admission and Engineering services shared. The earlier
R05 native user-only path independently reconstructed 122,880,000
values in 60.615 s through segment commitment. WP5.03's grouped
Python path carried roughly 111,094 values/s through finalization
over its separate validated 60-second workload. The current authored
path adds per-value text transport and repeats accompanying MDF
metadata for each channel. Approve an integration of the native
blocks and coherent writer before treating that earlier throughput
as product evidence. Acceptance still requires the unchanged full
workloads, independently reconstructable context and Dataset
references, mandatory streams, and writer-failure accounting.
Python remains the default. ARM/AMP, physical CAN, WCET and SSD
qualification remain open.

Reproduce from `VCLP/` in the pinned MDF environment with a fresh
destination per case:

```sh
PYTHONPATH=. python tests/sil/authored_capacity.py MDF-001 --out /dev/shm/mdf-001
PYTHONPATH=. python tests/sil/authored_capacity.py MDF-002 --out /dev/shm/mdf-002
```

Pinned Q3 passed on `88ee6e05f4f45476257ef94dd72706047dc868dc` in
287.70 wall seconds. It ran 26 CTest
cases with the Function Library and 21
without, 53 frozen library cases, and
337 Python cases including 88
Support tests. Plan, policy, structured Calibration, selective REG-14,
all REG-16 paths, and resource admission passed in the unchanged runner.

[Machine-readable capacity and Q3 evidence](authored-production-capacity-linux.json) ·
[Original Work Package review](current-wp-review.json)

## SN01 Sprint 16 — Integrated capacity and operational robustness

**CONNECTED HOST PASS — authored full-window workload.** The Q4 harness
runs actual compiled tasks on four logical cores, with native RX on
all four virtual CAN-FD buses, per-bus transmit ownership, bidirectional
peer streams, stimulation, scheduled Calibration, Measurement, Telemetry
and the existing Python MDF recorder. Three additional DBC RX routes
are consumed by native tasks on their owning RT node. The harness
verifies the selected native RX values and their timestamps as input
views. Independent MDF verification checks captured values, provenance,
CAN fields, immutable Dataset revisions, segment hashes and the
manifest's exact trigger bounds. The 121-logical-second workload
completed its authored 60-second pre-trigger and 60-second post-trigger
window with no Capture queue loss.

**PARTIAL — scalable authored acquisition.** The bounded Host
authoring profile now admits up to 31 additional outputs per
application and an explicit rate budget up to 4,096 observations per
logical second. Its independent selection ceiling is 160 channels
across the admitted RX and application output slots. The paced 500 µs profile
exercised an independent native producer and a peer stream at that
logical cadence, with thirty additional native channels at a slower
rate, concurrent Engineering subscriptions and MDF. The native
profile and the one-second offline MDF fixtures for 32,768 × 1 Hz and
1,024 × 2 kHz are separate evidence. End-to-end operation at the full
product channel counts and sustained rates remains open.

**CONNECTED HOST PASS — supervisor cold recovery.** An actual
supervisor process was killed after starting candidate RT processes and
before acknowledging activation. The existing coordinator retained
IN_DOUBT when reopening the pending transaction. Explicit authorized
cold recovery takes an exclusive supervisor lease, checks durable
manifest and boot provenance, and confirms that the recorded Linux
process incarnations have exited. Missing process evidence leaves the
transaction IN_DOUBT. On successful recovery the last verified bundle
runs in a new deployment generation with fresh RT boots and verified
native outputs. The recovery path uses a trusted local control channel.
Unrestricted remote executable activation stays fail-closed.

**CONNECTED HOST PASS — local XCP calibration adapter.** The candidate
adapter converts complete typed scalar and structured cell input into
the existing authorized Working Calibration staging service. A test
staged seven edits and used the existing scheduled distributed
coordinator to apply them. Incomplete transfers, disconnects, invalid
addresses and coordinates, stale Working Calibration and unauthorized
sessions were rejected. Qualified external XCP remains read-only. The
protocol and security mapping still requires approval. See the [XCP
transaction proposal](../../services/standards/README.md).

**CONNECTED HOST PASS — combined fault containment.** The fault workload
partitions peer traffic, subjects one RT consumer to explicit invalidity,
and verifies recovery after rejoin. Telemetry continues while Measurement
reconnects. Injected ENOSPC leaves a pending segment outside the committed
recording, preserves independently readable prior segments, reports an
INCOMPLETE session and accounts for observations the writer could not
commit. Native execution continues after storage failure. Actual
supervisor process replacement is covered by the separate native
deployment recovery scenario.

Engineering consumes the existing authored diagnostics endpoint. It now
reports accumulated logical CAN occupancy and modeled utilization,
queue depth and deadline outcomes, recording bytes and logical write
rate, retention capacity, loss and Calibration transaction state.
Unbound deployment diagnostics remain unavailable. Existing project
Restbus save, reopen, build and authoring remain covered by the pinned
Engineering suite. A combined GUI workflow for configuring and executing
all expanded profiles remains open.

### Measured Q4 envelope

The Q4 results below were measured on Linux with MDF output on tmpfs.
Wall time covers acquisition. The full trigger writer drained in 16.3 ms
and the paced fast writer in 30.2 ms. Independent readback follows drain.
Unfinished trigger windows in three short workload screens remain
explicitly INCOMPLETE.

| Screen | Logical / wall seconds | Native outputs processed | Writer-admitted observations (including RX views) | Native observations / CAN frames independently read back | Outcome |
|---|---:|---:|---:|---:|---|
| Full trigger | 121 / 17.94 | 24,200 | 54,450 | 54,450 / 139,133 | COMPLETE, 606 verified segments |
| Paced fast, 35 selected outputs | 4 / 4.02 | 14,600 | 15,600 | 15,600 / 4,403 | 8,000 native commits from the 500 µs task, no recorder queue loss |
| Paced Restbus at 750 µs | 8 / 8.00 | 1,600 | 3,600 | 3,600 / 43,697 | 66 expiry events on bus 3 after enqueue |
| Logical Restbus at 180 µs | 8 / 5.17 | 1,600 | 3,600 | 3,600 / 89,334 | 88,668 requests could not meet the deadline at enqueue, 537 expired waiting for the bus |
| Partition, reconnect and ENOSPC | 4 / 0.45 | 800 | 1,800 | 900 / 2,272 | INCOMPLETE, ten verified segments, 900 observations and 2,303 CAN frames failed at the writer |

The full trigger retained logical timestamps 0.020 through 120.020 s
around the trigger at 60.020 s. All 120,980 offered Restbus frames and all
18,153 ECU transmissions reached the recorder. Its queue peaked at one
window. The full workload used 16.79 System Owner CPU seconds with
about 129 MiB peak process RSS including verification. The RT processes
used 1.16 and 0.87 CPU seconds and had about 2.2 MiB peak sampled RSS
each. The paced fast screen offered, admitted, committed and independently
verified 3,900 recorder observations per logical second including 250
RX input views per second. It achieved about 3,885 such observations
per acquisition wall second, with peak pacing lateness of 90.6 ms. These
are aggregate rates. The wall-clock 500 µs deadline bound remains open.

At 750 µs, 42,560 Restbus frames were offered and enqueued, and 42,494
transmitted. All 66 expiries were caused by arbitration or bus wait
under the existing virtual CAN timing model. At 180 µs, the modeled
duration of 64-byte FD traffic on buses 2 and 3 already exceeded the
deadline at enqueue. This is the first limit observed when increasing
CAN load in this screen. The authored logging admission profile remains
a separate limit when scaling native outputs. The synthetic Python MDF
checks independently verified each observation in the 32,768-channel
1 Hz and 1,024-channel 2 kHz one-second files. They exercised neither
native producers nor sustained integrated Capture.

Reproduce the two main Q4 profiles from `VCLP/` in the pinned MDF
environment. Choose new output paths with sufficient capacity:

```sh
PYTHONPATH=.:tests/virtual_ecu python tests/sil/authored_q4.py \
  --out /dev/shm/vclp-q4-full --duration-s 121 --interval-us 4000 --mode logical
PYTHONPATH=.:tests/virtual_ecu python tests/sil/authored_q4.py \
  --out /dev/shm/vclp-q4-fast --duration-s 4 --interval-us 4000 --mode paced \
  --cadence-us 500 --extra-outputs 30
```

### Q2 and Q3 verification

The qualified software revision is
`2562eefdd0f5a044817664928dbf8601723eb9ea`. Q2 passed 39 targeted tests
across authored SIL, CAN, the Virtual ECU, authored Engineering logging
and Calibration. The clean pinned Q3 run passed 26 CTest cases with the
Function Library, 21 without it, 53 frozen-library cases and 199 Python
tests, including 53 Engineering cases with pinned Qt. No required suite
was skipped. All three REG-16 paths, both link probes, selective REG-14
with independent MDF readback, resource admission, the plan and policy
validators and structured Calibration checks passed. The selective
REG-14 run verified 483 native observations, a complete trigger window
and a Capture queue high-water mark of two windows. The 88 frozen Function
Library blobs match their source freeze, and the scoped XCPlite shared
library matches the qualified binary hash.

The Q3 runner took 316.35 wall seconds after 22.24 seconds of dependency
preparation. Engineering and SIL dominated at 114.11 and 80.02 seconds.
The two Central builds spent 34.99 seconds compiling and 25.25 seconds
in CTest. The evidence generation step took 4 ms. These timings support
Q1/Q2 during development and clean Q3 at the integration boundary.

REG-14 remains **PARTIAL**. REG-16 remains **HOST PASS**, FL01–FL07
remain frozen and FL08 remains **HOST INTEGRATION COMPLETE**. R05 remains
closed and Python remains the standard recorder. Physical CAN,
ARM/AMP, WCET, storage durability and full sustained product-load
qualification remain open.

The next capacity increment should increase admitted typed native
production and the Python Capture handoff independently and measure
their queue and copy costs under simultaneous recording and peer
traffic. Device qualification still requires measured physical bus,
timing and storage evidence.

[Sprint 16 evidence](sn01-mvp-sprint16-linux.json) ·
[REG-14 matrix](sn01-mvp-readiness.md)

## SN01 Sprint 15 — Stimulation, Restbus and Engineering integration

**CONNECTED HOST PASS — System Owner recovery (MVP-R19 Host scope).**
The trusted split SIL supervisor keeps the RT control endpoints alive
while the System process is killed. The coordinator persists the pending
deployment and manifest digest, and the supervisor persists the intended
generation, participant boots and artifact identities before replacement.
After lost acknowledgement, a new coordinator verifies both native
executable identities, Dataset revisions and task publication snapshots.
A generation advances only after successful readback. A subsequent
participant replacement leaves the transaction IN_DOUBT. Previous-good
rollback verifies the original native result in a new generation.
RT-B's native commit sequence advances from 2 to 3 while System is
absent and the SIL peer link remains active. An open, deployment-bound
recording retains an independently readable committed MDF segment
across SIGKILL. Supervisor loss, isolated remote
execution and physical power-loss qualification remain open.

**CONNECTED HOST PASS — distributed stimulation and Restbus.** A Catalog
profile admits typed input overrides with bounded point counts and
independent consumers on both RT owners. Task-snapshot selection leaves
original Store values intact. The loopback workflow exercises TTL,
priorities, session disconnect, RT restart, Float64 ramps and UInt32
piecewise values. Native applications consume the selected values and
emit actual CAN TX. Existing MDF channels retain both native input
views and override provenance. Existing Virtual CAN arbitration carries
separate DBC-generated cyclic, event and replay traffic on four logical
buses, including Classical CAN and CAN FD. Recorded traffic was replayed
from independent MDF readback. An override requires an observed source
with an admitted generation in this Host profile.

**CONNECTED HOST PASS — distributed scoped XCP.** The pinned loopback
XCPlite adapter serves Catalog- and binding-derived A2L and real commits
from both native RT processes. XCP DAQ results match independent MDF
readback across a scheduled scalar/curve/map Dataset activation. The
existing authorized distributed coordinator handles the calibration
transaction. Protocol write operations remain denied by the qualified
scoped library. Retiring one RT owner revokes its measurements while the
other owner's measurements remain available. Native XCP calibration
writes remain blocked by the approved read-only profile.

**HOST PASS — Engineering workflow.** SysAdmin edits and validates
authored TX routes, saves and reopens the project, and builds the
explicit split Host bundle. An offscreen acceptance builds the project
and runs an actual native CAN transmission from the saved route.
SysAdmin exposes Restbus profile validation, a session-owned stimulation
control and authored SIL diagnostics. Diagnostic observations use
actual native publications, process state and existing Virtual CAN,
transport and writer counters. The CDF workflow exports Working or
named Datasets and imports a bounded complete Dataset into the existing
named store, with authorization, Catalog and base revision checks.
Imported Datasets follow the existing stage-and-activate lifecycle.

### Q4 combined SIL workload

The dedicated fixture runs five actual native tasks on four logical
User Cores, two RT processes, bidirectional peers, four virtual
1/4-Mbit/s CAN buses, stimulation, scheduled Calibration, concurrent
Measurement and Telemetry, and the same bounded Python MDF writer. Each
profile covers eight logical seconds on tmpfs.

| Profile | Restbus period | External offered / sent | Independently verified raw MDF rows | Capture queue peak / lost windows |
| --- | ---: | ---: | ---: | ---: |
| Paced moderate | 4 ms | 7,980 / 7,980 | 9,183 | 1 / 0 |
| Paced higher | 750 µs | 42,560 / 42,494 | 43,697 | 1 / 0 |
| Accelerated logical deadline sweep | 180 µs | 177,336 / 88,131 | 89,334 | 1 / 0 |

All three runs independently verified 2,400 native observations with
exact value and companion metadata, both Dataset revisions and the raw
CAN fields in every retained segment. Both Engineering consumers
reported zero loss. The first observed constraint was virtual CAN
arbitration and deadlines at 750 µs. At 180 µs the configured deadline
was shorter than the modeled duration of the 64-byte FD traffic.
The paced higher run reached roughly 5,468 captured CAN frames per wall
second before drain. Its System-side process used 1.86 CPU seconds over
7.99 wall seconds. The harness peak RSS was about 123 MiB including
offline verification. Each RT process had about 2.2 MiB peak sampled RSS.
The logical sweep used 3.09 wall seconds and provides a separate
accelerated-host measurement.

The original 60-second pre/post-trigger reservation remains in force.
This intentionally short capture stops with its trigger still
collecting and reports INCOMPLETE. Selective prelinked REG-14 remains the
separate evidence for a complete logical 60/60-second trigger.

Reproduce from `VCLP/` with the pinned MDF Python environment and an
empty output path on a filesystem with sufficient free space:

```sh
PYTHONPATH=.:tests/virtual_ecu python tests/sil/authored_q4.py \
  --out /dev/shm/vclp-q4-higher --duration-s 8 --interval-us 750 --mode paced
```

REG-14 remains **PARTIAL**. R05 remains closed, Python remains the
standard recorder and unrestricted remote authored execution remains
fail-closed. Physical CAN, ARM/AMP, WCET, storage durability and full
physical-load qualification remain open.

### Q3 pinned Central regression

Q3 passed on `0e66ebb233640537221ff5932f97310eea756714`.
The full run executed 26 CTest cases with Function Library,
21 without it, 53 frozen-library tests and
198 Python tests, including
53 pinned Engineering/Qt cases.
Plan, policy, structured Calibration, admission, all three REG-16 paths
and selective REG-14 passed. Selective REG-14 independently checked
483 native observations and the
complete logical 60/60-second trigger. All 88 frozen Function Library
blobs and the qualified XCPlite artifact matched.

The runner used 288.6 s. Separate pinned environment
provisioning used 27.5 s.
Engineering took 104.2 s, the
two Central compile stages took 32.9 s in total, and the SIL
suite took 65.1 s. Q1/Q2 used the focused
authored, CAN Workspace, CDF and standards cases before the full run.
The combined workloads ran at the preceding revision
and share the final production code. The only intervening change is
the System-loss test driver.

The first Q3 run exposed that this test advanced RT releases while
leaving peer delivery frozen. The correction continues the same
admitted peer transport during System downtime. Fresh native commit,
incarnation, previous-good and MDF assertions remain in the test.
Both runs and their durations are recorded in the evidence.

[Sprint 15 evidence](sn01-mvp-sprint15-linux.json) ·
[REG-14 matrix](sn01-mvp-readiness.md)

## SN01 Sprint 14 — Distributed feature integration

**HOST PASS — authored CAN TX.** A newly compiled split C project
submitted cyclic and event-driven requests with the released Application
ABI on four logical buses. The project admits one owner per message,
bounds the request rate and queue, and retains passive operation as the
default. The deterministic SIL test exercised bus-off, recovery,
arbitration, full and expired queues, and retirement of queued requests
after owner replacement. Independent Raw CAN MDF readback matched the
directed frames, IDs, payloads, flags, DLC, and source and capture times.
The generated encoders accept typed raw DBC fields for non-multiplexed
TX messages.

**HOST PASS — scheduled authored Calibration.** The existing journalled
transaction service prepared separate native parameter banks. Both RT
owners fenced releases at an admitted common logical boundary. Tests
covered scalar, curve and map changes, loss of acknowledgement, a
partition, partial activation and RT-B process loss before arming and
after partial activation. Fresh native
revision readback allowed reconciliation on surviving matching owners
and previous Dataset restoration in a new transaction. Partial
activation with changed boot stayed IN_DOUBT. Independent MDF
readback verified 40 measurement observations and 25 lookup records
with both Dataset revisions. Durable
restart reconciliation of the calibration coordinator and physical
clock admission remain open.

**HOST PASS — independent typed peer groups.** Catalog-derived Store
bindings carry independent 20 ms UInt32 and 40 ms Float64 streams from
RT-A to RT-B, plus a 40 ms Float64 stream in the reverse direction. Both
directions use existing ICD-04 HELLO and resnapshot. A sequence gap
invalidated one stream and the unrelated streams stayed valid. Native
task results verified the reverse input. The combined workload and
physical throughput remain open.

**PARTIAL — REG-14 and authored owner recovery.** Active recording during
a System Owner SIGKILL of an authored deployment remains open (MVP-R19).
The existing deployment service journals the target and verified
manifest hashes. The authored adapter owns its participants' pipes and
startup observations in the System process. The next increment must
keep the RT control endpoints alive independently, persist the exact
pending artifact and expected participant incarnation before activation,
then reattach on restart and verify fresh native deployment generation,
Dataset and committed task publications on both endpoints. Missing or
conflicting readback retains IN_DOUBT. The prelinked System restart
regression remains separately applicable. Multi-signal
stimulation, distributed authored XCP/A2L and Q4 combined-load
qualification remain open. R05 remains closed, Python remains the
default recorder and remote authored activation remains fail-closed.

### Qualification cadence

| Level | Run when | What to keep |
| --- | --- | --- |
| Q1 | After each increment | Incremental build and directly affected functional tests, with source revision and elapsed times. |
| Q2 | Before calling an integrated feature verified | Affected subsystem, downstream tests and connected SIL scenarios. Reuse an identified build and verified dependency artifacts. Expand scope when impact is uncertain. |
| Q3 | At integration boundaries and before accepting changes to the ABI, scheduler, Store, core runtime, IPC or shared infrastructure | Run the existing clean pinned `ci/run_fl08.py` profile. Keep the two Python environments, both Central builds, the frozen Function Library and all existing suites. Record failures and unexecuted suites. |
| Q4 | At dedicated workload qualification boundaries | Combine services and faults, and measure sustained offered and achieved load, queues, losses and time separately for logical and paced Host tests. Apply the original target acceptance gates. |

`ci/run_host.py` records configure, build and CTest wall time separately.
`ci/run_fl08.py` records the stage durations, pin checks, evidence
generation, executed commands and omitted suites. Pin provisioning
outside the runner is timed separately. A Q1 or Q2 pass covers only the
tests executed. Run Q3 once per meaningful integration boundary and keep
Q4 for workload and fault campaigns.

From `VCLP/`, use the pinned MDF Python environment for the Q2 authored
integration profile:

```sh
python -m unittest discover -s tests/sil -p 'test_authored*.py' -v
python -m unittest discover -s tests/virtual_ecu -v
python -m unittest discover -s tests/engineering -p 'test_distributed_authored_plan.py' -v
```

For Q3, supply the existing separate pinned FL and MDF/Qt interpreters,
the pinned XCPlite checkout and the reference CDF DTD to
`ci/run_fl08.py --out <new-directory-outside-repository>`. Offscreen Qt
and both clean Central builds run under that profile.

The corrected Q3 run passed on `8bad688ae852937a721a7b266ae1c9b9224fcf50`.
It executed 26 CTest cases with Function Library, 21 without it,
53 frozen-library tests and 193 Python tests, including
52 pinned Engineering/Qt cases. Plan, policy,
structured Calibration, admission, all three REG-16 paths and selective
REG-14 passed. Selective REG-14 independently checked
483 native observations and the complete logical
60/60-second trigger window. The observed queue peak was 3 windows in
this run. It is an OS-dependent measurement. All 88 frozen Function Library
blobs matched and the XCPlite artifact matched the qualified hash.

The first Q3 run stopped at the structured Calibration fault-injection
test because its source match no longer found the activation statement.
The repaired fixture still forces failure after the primary swap. It
asserts IN_DOUBT, rejects reconciliation without native evidence and
independently checks the incomplete MDF checkpoint. Both attempts are
recorded in the evidence.

The corrected Q3 used 289.3 s in the runner and
23.0 s for separate dependency provisioning. Engineering
test execution took 110.3 s, the two Central compile stages took
36.2 s in total, and SIL took 49.8 s. Both Q3 attempts,
including provisioning, used 534.9 s against 820.6 s of elapsed
development windows (including Q1/Q2 and excluding work before the first
commit). That comparison uses elapsed windows as a proxy for development
effort. Apply Q1/Q2 between Q3 boundaries, with the full pinned Q3
mandatory for shared runtime, ABI and IPC changes.

[Sprint 14 evidence](sn01-mvp-sprint14-linux.json) ·
[REG-14 matrix](sn01-mvp-readiness.md)

## SN01 Sprint 13 — Distributed authored execution

**CONNECTED HOST PASS — initial split authored profile.** The Host build
validated the compiler-independent placement digest and source identities
for `examples/sn01_distributed`. Its trusted executable started two
independent native RT owners on all four logical User Cores. The five
tasks ran through the existing scheduler, StaticLoader and application
ABI. The placement admits one coincident cross-node publication group.
Catalog slots and scalar types are generated at build time. The
existing ICD-04 HELLO, snapshot, epoch and stale-boot checks guard the
native Store imports. The cross-node group enters the Store atomically.

Both RT owners were killed and recreated across logical release
boundaries. RT-B continued committing while RT-A was unavailable, with
invalid dependent outputs until recovery. RT-A continued after RT-B
stopped. After recovery the authored consumer published 11 again.
Authenticated loopback Measurement and Telemetry agreed, and independent
MDF readback matched the per-release source time, validity, commit,
boot and Dataset digest. Metadata staging accepted the actual authored
bundle, and the network activation path rejected it. Execution came
from the verified trusted local artifact. The functional workload
offered 50 task releases over 260 ms of logical time and observed all 50
over 74.9 ms of Host wall time between first step and last reply.
The three committed windows reached a queue peak of one with zero
declared capture loss. The wall interval excludes build, staging and
finalization. Sustained throughput and physical timing remain open.

**Qt stability.** The Engineering Shell no longer uses Qt reply
objects emitted by auto-deleted worker runnables. Each window owns its
serialized Python workers and delivers completions on its GUI thread.
Close drains both worker lanes, suppresses stale callbacks, stops the
completion timer and joins the workers. SysInspect retains one pending
foreground query while a live poll is in flight. The new test closes
the window with normal and transfer work active. Existing offscreen
workflow assertions are preserved.

**HOST PASS — trusted authored Previous-Good.** The existing ICD-09
coordinator staged two explicitly provisioned split bundles describing
both RT groups. It activated A, activated B and restored A at deployment
generations 1, 2 and 3. Fresh native readback confirmed the executable,
participant boot, deployment generation, Dataset and commits. The
consumer returned 11, 12 and 11. A lost acknowledgement after a later
activation reconciled at generation 4 using both surviving native owners.
A failure before preparation left the committed generation active.
Starting only RT-A left the pending transaction IN_DOUBT, and
reconciliation preserved the last committed manifest. Authored boot
replacement starts a fresh task generation within each boot.

**PARTIAL — production acceptance.** The split deployment is a trusted
local Host profile. The System process interruption tests remain
prelinked regression evidence. A combined authored System restart and
deployment with active recording, cross-node scheduled calibration and
authored CAN TX remain open. The scheduled
calibration helper currently validates pre-arm receipts and has no
participant arming or activation transport. REG-14 remains PARTIAL.
Remote authored executable activation stays fail-closed. R05 remains
closed, Python remains the default recorder and physical qualification
remains open.

The complete pinned central runner passed at
`0fa9b89b5231f0cb38a04e580900ce975e415558`: 26 CTest cases
with Function Library, 21 without it, 53 frozen-library tests and 189
Python tests, including all 52 Engineering cases with pinned Qt. Plan,
policy, structured Calibration, admission, all three REG-16 paths and
selective REG-14 passed. Selective REG-14 verified 483 observations and
the logical 60/60-second trigger window. All 88 frozen Function Library
blobs matched. The Sprint 12 baseline Engineering run also passed on
this attempt. Its earlier offscreen SIGSEGV was intermittent and its root
cause could not be confirmed, so the report records the specific worker
ownership changes and both full-suite outcomes.

[REG-14 matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint13-linux.json) ·
[Authored fixture](../../examples/sn01_distributed/README.md)

## SN01 Sprint 12 — Independent SIL owners

**CONNECTED HOST PASS — split prelinked Reference Vehicle.** The System
Engineering owner and the two native RT owners ran as separate Linux
processes. The native RT owners admit two cores each. In a connected
peer test RT-A was killed and restarted at a defined logical boundary.
RT-B retained its process and boot identity and committed all seven
Energy releases. Remote-dependent output became invalid and later
recovered. ICD-04 HELLO and resnapshot recovered the group and the
transport rejected a delayed packet from the retired boot. Independent
MDF readback joined the committed segments and preserved both RT-A
boot identities, RT-B commit continuity and output quality. A second
native restart case stopped RT-B while RT-A continued. Its replacement
aligned to the configured task phase after a non-aligned restart.

**CONNECTED HOST PASS — cold deployment and reconciliation.** The
existing Engineering network service transferred and validated the
prelinked package using existing component admission and deployment
journaling. The System process was killed before starting either
participant, after starting RT-A, and after starting both participants
before acknowledgement. The restarted System process reused persisted
identity and verified fresh lifecycle, generation, executable, Dataset
and native publication readback. Full activation with the same RT
incarnations reconciled to COMMITTED without reapplying. No/partial
activation and an RT restart after full activation remained IN_DOUBT.
Surviving participants continued committing while System was absent.
The split deployment profile admits only cold start. Distributed
previous-good activation and rollback remain open.

**HOST PASS — authored compiler handoff and timing.** A new fixture
compiles four C applications and five tasks, with placement on all four
logical User Cores and two Catalog-derived cross-RT dependencies. The
optional export adds a digest-bound placement graph. Native execution
and MDF proof use the trusted local single-process authored runtime.
A scalar edit changed the consumer from 11 to 12, and independent MDF
verified both revisions and the unchanged upstream values.
Binding the generated peer edges to independently restartable authored
owners remains open. The separate 500 µs logical Host test verified
nine native fast-task release pairs and three coincident primary
releases. A period combination requiring a tighter owner cadence
rejected before execution. This is separate from target timing and
sustained logging capacity.

REG-14 remains PARTIAL. The next dependencies are authored per-node
binding/admission, previous-good deployment across the split owners,
scheduled calibration using fresh participant and clock receipts, and
authored native CAN TX admission. The current scheduled calibration
helper validates pre-arm receipts and has no participant arming or
activation transport. The authored manifest continues to declare passive
CAN. Own-process tests use trusted local fixtures and loopback Engineering. Remote authored executable activation
remains fail-closed. R05 remains closed, Python remains the default
recorder and physical qualification remains open.

The full pinned runner passed at
`79870f95436362747fc37ddb0135fd236b6152db` with 26 CTest cases
with Function Library, 21 without it, 53 frozen-library tests and 186
Python tests including Qt. Plan, policy, structured Calibration,
resource admission, selective REG-14 and all three REG-16 paths passed.
The subsequent participant placement fence and short logical storage
boundary passed the 13-case Reference SIL suite. A full rerun at
`371095da628a019c9d78f99c714ba43079b963d3` passed both native build suites,
then hit an intermittent SIGSEGV in the existing authored desktop Qt
test during QApplication event processing. The full qualification
result for that exact revision remains failed. The same pinned Qt case
passed in isolation. The evidence records both runs separately.

[REG-14 matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint12-linux.json) ·
[Authored fixture](../../examples/sn01_distributed/README.md)

## SN01 hardware-independent tranche

**CONNECTED HOST PASS — MVP-R16 authored multi-task profile.** A compiled
application with a single init/start lifecycle ran at 40 and 15 ms on the
same admitted User Core. Its tasks shared native application state, used
separate binding contexts and published distinct outputs. At each fast
release the two outputs carried the same native commit and release
identity. A live calibration change took effect at the boundary, and
independent MDF readback matched all six fast samples, their timestamps,
publication sequences and Dataset revisions. Engineering received
consecutive fast samples without loss. Curve Active Cell data from both
tasks was visible through Engineering and independently matched MDF cells,
weights, outputs and revisions. Admission rejected duplicate writers and
a CPU budget overrun. The Sprint 10 reference project remains a separate
qualified regression.

The portable project plan exports the additional task descriptors, binding
assignments, budgets and owner cadence. The authored Host owner caps this
increment at eight additional tasks, reserves a separate task ID range
starting at 32, schedules tasks on the parent application's admitted core,
and requires a scheduling cadence of at least 1 ms. The same-core rule
serializes access to application-owned mutable state. Physical task
scheduling and ARM export/loader qualification remain open.

**CONNECTED HOST PASS — Distributed SIL fault increments.** The networked
four-app reference uses one System boot and two distinct RT boots, with
native tasks on all four logical User Cores. A seed-42 campaign exercised
loss, duplication and jitter over the existing peer path. Independent MDF
readback found invalid remote-dependent Energy output during disruption
and valid output after recovery. A connected native peer clock step
invalidated the receive baseline, exchanged HELLO and a fresh snapshot,
and rejected an old epoch. Independent MDF readback preserved epoch and
source timestamps across the discontinuity while local dispatch time
advanced monotonically. A separate live authored-owner fault test injected
ENOSPC after segment rename and before manifest publication. The native
application continued committing valid values, the writer reported failed
observations and an INCOMPLETE session, and recovery retained the verified
MDF history without promoting the orphan.

**PARTIAL — REG-14 and authored deployment.** The existing connected
selective Reference Vehicle workflow transfers prelinked components,
verifies actual publication after activation and restoration, reports
IN_DOUBT when evidence is unavailable, preserves unaffected application
commits, and records across logical deployment boundaries. It covers an
active download and a complete 60/60-second logical trigger window. A
newly compiled authored bundle can be staged and validated over the
network and started through the trusted local owner. Candidate
activation/reconciliation for that same bundle via the network remains
gated by the separate executable trust and isolation profile. The
reference simulator models node incarnations inside a Host scenario.
Independent System/RT owner-process restarts and cross-node authored
deployment and recovery remain open.

Next dependencies are independent owner-process fault campaigns,
cross-node authored scheduling and deployment, and paced integrated
workloads at all admitted rates. The current evidence leaves physical
ARM/AMP, CAN-FD 1/4 Mbit/s, 500 µs, WCET, storage and power-loss gates
open. R05 remains closed. Python remains the default recorder.

The pinned central runner passed at
`b49d8f790e0a19cda1d7a4e0b14fbc58501a3b65`: 26 CTest cases with the
Function Library, 21 without it, 53 frozen-library tests, and 180
Python regressions including offscreen Qt. Plan, policy, structured
calibration, admission, the qualified XCPlite binary and all three
REG-16 paths passed. Selective REG-14 independently checked 483 native
observations and valid Dynamics samples in all six recorded
generations. The OS-dependent Capture peak in this run was three
windows. The separate test-only storage increment
`916010407336f7c10ee744ca2f36bb3cdd91d166` passed with the pinned MDF
environment. All 88 frozen Function Library blobs matched the frozen
revision. The hardware branch was observed at
`b1bfc51f19d43fba2130c25b946326feaa8d2370`.

[SN01 readiness and REG-14 criteria](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint11-linux.json)

## SN01 MVP Sprint 10

Authored curve and map Active Cell evidence is connected to the existing
SysAdmin Calibration editor. The Host runtime independently associated
native cells, weights, result and release with the active Dataset. The
admitted optional MDF recording was read independently after Calibration
changes. Project Calibration preferences and display bindings were
restored after both SysAdmin and the Owner restarted.

The checked-in SN01 reference uses two native applications at 40 and
80 ms, four passive CAN buses, two DBC files and Classic/FD vectors.
The connected qualification performed discovery, authenticated
metadata staging, trusted local start, Measurement, Working
Calibration, named Datasets, Live Telemetry, automatic recording,
a native trigger, download, independent MDF inspection and verified
restart. The rapid capture correctly closed with an incomplete
post-trigger window. The separate retention regression verified a
complete 60-second pre/post window in logical time.

The Builder can stop after producing source and token headers, Catalog,
Dataset, canonical CAN selections, bindings, Logging Table and resource
records. The compiler-independent plan is deterministic and does not
invoke the Host compiler. Host and portable plan agree on the shared
artifact bytes. The RK3506 handoff reviewed Hardware branch
`b1bfc51f19d43fba2130c25b946326feaa8d2370`. That revision documents a
build-only one-shot Core1 probe. The reference project still requires
pinned ARMv7-A hard-float compilation, static Core1/2 admission and
FIT integration via WP2.09, physical passive CAN and timestamp validation,
IPC, dual-node startup and restoration, ECU-side coordination and
target storage verification. WP2.10 is the separate ELF loading step.

MVP-R11 advanced to independently bounded 32 decoded inputs, 48 logging
channel slots and 1,024 values/s of configuration admission. The wider
fixture checked 33 admitted channels at 660 values/s of declared demand,
beyond both earlier limits. The ordinary Measurement quota rejected a
second subscription while MDF retained the 31 wide FD inputs. Sustained
capture capacity and physical throughput remain unqualified.

At the Sprint 10 baseline MVP-R16 remained open. The authored lifecycle
owned one task context per application and its sample pipe was coupled
to the primary release. The hardware-independent tranche above records
the later Host resolution. REG-14 remains PARTIAL. Remote authored
activation remains fail-closed. Python remains the default recorder.
R05 and the FL01–FL07 freeze remain in effect. FL08 remains HOST
INTEGRATION COMPLETE.

The full pinned runner passed on `4a3021bb276e67589b2b259eb7c275c69d912b73`.
It executed 176 Python tests including 47 Engineering tests and Qt,
26 CTests with the Function Library, 21 without it, and all 53 frozen
FL01–FL07 tests. The pinned XCPlite check, all three REG-16 paths and
independent MDF readback, selective REG-14 Host, plan and policy,
structured Calibration and resource-admission checks passed.

[Readiness matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint10-linux.json) ·
[Reproducible reference project](../../examples/sn01_reference/README.md)

## SN01 MVP Sprint 09

**CONNECTED HOST PASS** for the MVP-R13 and MVP-R14 cases in the trusted
local owner. The serialized native dispatcher fences releases until all
participating parameter banks have switched and verified the committed
revision. A truncated second-bank prepare leaves the original revision
active and permits a fresh preparation. A fault injected after the first
bank swap fences dispatch, returns unavailable revision readback and
records IN_DOUBT in the existing journal. The interrupted MDF session
retains its last confirmed checkpoint and is marked INCOMPLETE.

Working Calibration now boots from verified local deployment inputs
and the last verified journal outcome. The same lock protects journal and
candidate persistence. Candidate contents are checked by digest and
Catalog, and native banks verify the selected revision before application
init, start and HELLO. A real SIGKILL after commit was followed by a
successful owner restart, persistent named Dataset lookup, native output
of 20.0 and independent MDF verification of that value and its recovered
checkpoint. A corrupt Dataset, missing audit, mismatched deployment,
conflicting startup selection and IN_DOUBT journal each prevented
the owner from advertising a device. Existing Engineering transaction
ownership remains session-fenced.

MVP-R11 advanced with a separate bounded logging channel profile. An
unmodified 16-channel budget rejected a 17-channel build before compile.
Four compiled applications then recorded 16 native outputs and one CAN
input under the admitted configuration. The independent reader verified
all twelve ABI scalar types in native outputs, including an exact
UInt64 value above the Binary64 integral range. The existing recording
rate and shared connection ceiling still apply.

The project now carries a digest-bound initial Dataset selection and
startup recording, trigger and retention configuration. Two actual
owner boots automatically opened separate verified sessions. Logical
trigger qualification retains the existing 60-second pre- and
post-trigger requirements.

Multiple tasks within an authored application still need per-task source
identity and bindings under the shared lifecycle. Authored Active Cell
requires separate diagnostic admission and provenance. Calibration
workspace preferences and the complete four-bus physical handoff
project remain open. Next dependencies are the WP2 passive CAN and
timestamp path, target Application ABI and ELF admission in WP2.09
and WP2.10, and physical throughput, storage and power-loss
qualification. Remote executable activation remains fail-closed.
FL01–FL07 are frozen, FL08 remains HOST INTEGRATION COMPLETE, R05
is closed, Python remains the default recorder and REG-14 remains PARTIAL.

The nine targeted authored-project tests passed on
`321b37d9a77b5ab683b0050d1ca19e08b8dfaab2` with pinned Qt 6.8.3.

The full pinned runner passed 174 Python tests, including 45 Engineering
tests, and 26 CTests with the Function Library plus 21 without it. All 53
frozen FL01–FL07 tests, the XCPlite reference binary check, three REG-16
paths, independent REG-16 MDF readback and the selective REG-14 Host
scenario passed. Plan, policy, structured Calibration and resource
admission checks passed.

[Readiness matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint09-linux.json) ·
[Reproduction instructions](../../engineering/network/README.md)

## SN01 MVP Sprint 08

**CONNECTED HOST PASS** on `c60ee1278b70f153458de9a02b53542d0252892d` for two
newly compiled applications running at 40 and 80 ms, each publishing two
outputs in one atomic commit. Their separately defined scalar and structured
parameters use immutable, task-local banks. Native ABI reads verified the
axes and individual cells. A curve-cell edit and a map-cell edit changed the
native outputs without recompiling. Dataset comparison identified both
edits, named restore returned the outputs to their original values, and
stale and unauthorized edits were rejected.

An independent MDF reader reconstructed the recorded auxiliary output with
its exact revision and replayed the initial Dataset, both activations and
restoration from verified calibration events and artifacts. The authored
deployment identity in session metadata matches the verified bundle.

Pinned offscreen SysAdmin exercised the authored map editor and named
Dataset restore after the recorded workflow. It also reopened the
project, restored its saved layout and display binding, and rejected an
unavailable Catalog UUID while preserving the current workspace.
Measurement reached its admitted quota while a separately admitted
Telemetry stream continued to deliver and recording completed. An extra
Telemetry stream was independently rejected.

The standalone retention regression verified native rises at 61 and 66 s,
all 126 native observations within the logical 1–126 s event window, rejection
at the event reservation limit, and INCOMPLETE finalization after shutdown
with an unfinished event. The existing unattended startup is exercised by
the authored owner regression.

The complete pinned central regression passed 173 Python tests, including
44 Engineering tests and Qt 6.8.3, plus 26 CTests with the Function Library
and 21 without it. The frozen FL01–FL07 runner, qualified XCPlite binary
hash, all three REG-16 paths, selective REG-14 and its independent MDF
checks passed. Plan, policy, structured Calibration and resource-admission
checks passed. Eight targeted authored-project tests passed separately.

One cyclic task per application, fixed-shape calibration, and f64/Boolean
outputs delimit the Host profile. Authored Active Cell subscriptions,
Calibration workspace preferences and unified trigger configuration stay
open. Named Datasets use the existing disk-backed store. This sprint did
not qualify the authored Dataset workflow across owner restart.
Remote activation stays fail-closed. No target execution, physical CAN
timing, storage durability or power-loss evidence was produced. REG-14
remains PARTIAL. FL01–FL07 are frozen, FL08 remains HOST INTEGRATION
COMPLETE, R05 is closed and Python remains the default recorder.

The next host increments are restart verification for the disk-backed
Dataset store in WP3.06/WP3.07, and project-scoped Calibration preferences
and trigger selection in WP4.06/WP3.03. Native multi-task authoring requires
the runtime to bind each task's identity, outputs and scheduler reservation
within one application. Remote execution remains on the existing trust and
isolation review path.

[Readiness matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint08-linux.json) ·
[Reproduction instructions](../../engineering/network/README.md)

## SN01 MVP Sprint 07

**CONNECTED HOST PASS** on `cf2bc32a72ae6e9c102c79cf072631b550fda090` for
independent authored CAN ingress, aligned task snapshot quality and the
multi-application Host profile. The native owner recorded 48 frames over
two inter-release intervals at each of 20 ms and 100 ms. The decoded
Signal Store and independent raw MDF evidence retained the ingress
timestamp. Frames without a matching DBC route were verified in raw
Capture. Native task reads, Measurement and Capture used the admitted CAN
freshness policy. Independent MDF verified valid and invalid observations.

Three compiled native applications ran at 40, 80 and 120 ms on three
logical cores using separate StaticLoaders and StoreReceivers on the
central HostScheduler. The chain changed from 2, 20 and 23 to 6, 60 and
63 after a live scalar Gain edit. Independent MDF readback confirmed the
values and primary parameter revision digests. The builder rejected an
overbooked core before compiling.

A compiled Boolean application triggered a full logical 60-second
pre-trigger and 60-second post-trigger recording through the shared
retention service. All 121 retained observations were independently read.
An early trigger followed by shutdown produced INCOMPLETE. The Host
profile keeps the continuous recording startup check with no connected
Engineering session.

MVP-R11 remains partial because streaming session caps are shared.
Authored curves, maps and named Dataset workflows remain open. Remote
activation stays fail-closed. REG-14 remains partial and physical
qualification requirements remain in force.

The pinned qualification passed 26 CTests with the Function Library, 21
without it, 172 Python tests including 43 Engineering tests, and all 53
frozen Function Library tests. Plan, policy, structured Calibration,
XCPlite, resource admission, the three REG-16 paths and selective REG-14
passed in their respective Host scopes.

[Readiness matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint07-linux.json)

## SN01 MVP Sprint 06

**CONNECTED HOST PASS** for the expanded authored CAN logger on
`60a372a76bd69345a1ec77745b2088d87f7a9f2e`. A compiled native project
decoded six signals from multiple DBC files over all four logical buses.
The test covers Classic and FD, Standard and Extended identifiers, Intel
multiplexing, signed Motorola data, and 2, 8, 12 and 64 byte payloads.
Independent MDF readback confirmed decoded values, native output and raw
frame metadata and payloads.

The configurable RX budget is bounded by the current Host recorder
admission. The project controls how old input observations are marked stale
or invalid in Measurement and Capture. A configured startup recording
ran with no Engineering session, finished on SIGTERM and passed independent
MDF readback. A separate overflow case finished INCOMPLETE with one
terminal Capture loss. The project persisted its routes, generated
bindings and Logging Table.

The execution ADR remains under review. The added inert fixtures specify
review checks for byte identity and supervisor outcomes. No trust
provider or execution supervisor was enabled. Multiple native tasks and
inter-task exchange, structured authored calibration and named Dataset
workflows, persistent measurement and layouts, and authored trigger and
retention remain open. REG-14 remains partial and physical requirements
remain in force.

The pinned qualification passed 26 CTests with the Function Library, 21
without it, 169 Python tests including 40 Engineering tests, and all 53
frozen Function Library tests. Plan, policy, structured Calibration,
XCPlite, resource admission, the three REG-16 paths and selective REG-14
passed in their respective Host scopes.

[Readiness matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint06-linux.json)

## SN01 MVP Sprint 05

**CONNECTED HOST PASS** for the trusted local authored CAN profile on
`4f88bff18ff40011e5a9631cb73a7e84c896777d`. The expanded builder admits up
to four DBC RX selections. Two logical buses ran across the actual native
CAN decode, Signal Store, scheduler and application. The connected test
observed an Intel value of 6, a signed Motorola value of −2 and a native
output of 6. The owner reported never-received and stale input states with
source-time provenance. The capacity test rejected the seventeenth queued
frame and reported the loss. Independent MDF readback confirmed decoded
inputs, output and both raw payloads.

The existing Logging Table artifact persists the authored channel selection.
The deployment owner persists a metadata receipt with the exact manifest,
executable and verified component sizes. It revalidates the same identities
after restart. The connected test retains coverage of denied candidate
activation, local native startup and recording finalization.

**BLOCKED** for remote authored activation and previous-good recovery.
The proposed ADR defines provisioned build trust and supervised unprivileged
execution. GitHub Actions support execution is verified. Isolation has yet
to be qualified on an eligible runner or a dedicated Linux development
device. Candidate activation and authored recovery were not executed.
Multiple tasks/applications, curves and maps in authored bundles,
persistent measurement/dashboard configuration and physical qualification
remain open. REG-14 remains partial.

The pinned qualification passed 26 CTests with the Function Library, 21
without it, 169 Python tests including 40 Engineering tests, and all 53
frozen Function Library tests. Plan, policy, structured Calibration,
XCPlite, resource admission, the three REG-16 paths and selective REG-14
passed in their respective Host scopes.

[Execution ADR proposal](ADR-proposed-authored-host-execution.md) ·
[Readiness matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint05-linux.json)

## SN01 MVP Sprint 04

**CONNECTED HOST PASS** for authored bundle staging and metadata validation
on `d36c254309d99c49244cb2ba3d16f290c688fad7`. The running Virtual Device
accepts an operator's bounded, resumable transfer through the opt-in
loopback profile. SysAdmin created, compiled, uploaded and validated a new
native C project using the real service. Reconnect resumed a partial
128-byte transfer, and verified component status survived owner restart.
The tests rejected reader staging, an incompatible ABI, oversize admission,
early validation, conflicting bytes and a stale HELLO after restart.

The existing application kept publishing. A Gain change from 2 to 4
changed the output from 7 to 11, and recording remained open across a
client reconnect. The downloaded MDF contained both values and the passive
CAN payload `0204000000000000`. SysInspect opened the verified session.

**BLOCKED** for remote authored activation and previous-good recovery.
Validation reports `HOST_METADATA_ONLY` and `activation_available: false`.
The candidate was never started. The cloud probes found no usable user
namespace, systemd execution scope or Landlock backend. Connecting staged
bytes to the existing native process requires approval and verification of
an executable trust provider and OS execution profile. Previous-good
recovery must be verified against actual candidate and restored runtime
publications once that path is available. The approved target loader,
physical timing and storage gates remain open.

The pinned qualification passed 26 CTests with the Function Library, 21
without it, 168 Python tests including 39 Engineering tests, and all 53
frozen Function Library tests. Plan, policy, structured Calibration,
XCPlite artifact, resource admission, the three REG-16 paths and
selective REG-14 passed in their respective Host scopes.

REG-14 remains partial. FL01–FL07 remain frozen, FL08 remains host-complete
and R05 remains closed. Python remains the default recorder.
[Readiness matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint04-linux.json)

## SN01 MVP Sprint 03

**CONNECTED HOST PASS** for the trusted local authored-project profile. A
new project compiled actual C code with an edited formula, a 20 ms task
period and a 40 ms storage interval. The device served the built Catalog and
committed native output. An authorized Gain change from 2 to 4 changed the
live result from 7 to 11 without a rebuild. A separate reader received live
telemetry. The recording continued through disconnect and reconnect.
Independent MDF reconstruction confirmed both output values and the raw CAN
payload `0204000000000000`.

The pinned Qt check discovered the authored device in FindSys, displayed
the native result in SysAdmin and opened the downloaded session in
SysInspect. The test drove the Gain transaction and recording lifecycle
through the same Engineering client service. The existing Qt authoring
test covers the editor and build commands separately.

The pinned qualification passed on `53773db8b803a2626a082129c0282e3a24a31505`.
It ran 26 CTests with the Function Library, 21 without it, 168 Python
regressions including 39 Engineering tests, and all 53 frozen Function
Library tests. Plan, policy, structured Calibration, XCPlite artifact
verification and resource admission checks passed. The three REG-16 paths
and selective REG-14 passed in their existing host scopes.

The local owner verified the bundle artifacts and initial native revision.
Tests rejected modified executable bytes, a stale Catalog generation, a
reader's calibration write and staging through the authored profile.
Separate local probes rejected an over-budget stack declaration and a
compiled application returning `VCLP_FAULT` before HELLO. The
network activation, failed-candidate recovery and previous-good rollback of
newly authored projects remain **BLOCKED**. The prelinked owner admits
configured digests and selectors. The authored Host process currently
requires explicit local trust and runs with the owner's account privileges.
The host did not permit a user namespace for prospective process isolation.

The admitted profile has one passive CAN RX route, one task, one scalar
Gain and one live output. Target loader, provisioning, standalone startup,
physical timing and storage remain **TARGET QUALIFICATION OPEN**. REG-14
remains partial. FL01–FL07 remain frozen, FL08 remains host-complete and R05
remains closed. Python remains the default recorder.
[Readiness matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint03-linux.json)

## SN01 MVP Sprint 02

**HOST PASS** on code through `49f13b88925e8f83451a6fa4a6204520325246b3`.
SysAdmin now creates and edits a one-task passive Host project, builds its
actual SDK application and verifies the linked native output through the DBC
RX route and Store. C project tests observed output 4 and 8 after changing the
gain from 2 to 4. A separate C++ smoke observed output 6 with gain 3. The
prepared files carry a digest-verified ICD-09 manifest. The loopback device
still admits only configured manifest hashes and prelinked selectors, so
arbitrary connected project activation remains open.

The passive loopback profile publishes a bounded read-only raw CAN tap. The
network test checks authorization, full CAN FD payloads and recording
continuity after the observer disconnects. Independent MDF readback confirmed
the 64-byte payload. The separate SysInspect transfer worker let live commits
advance while the connected test held a historical download open.

The pinned run passed 21 CTests and 64 Python tests across Engineering,
Logging, Calibration and Deployment, including the connected Qt workflow.
Structured parameter authoring, broader project and dashboard profiles,
physical passive CAN and target startup, admission and storage remain open.
FL01–FL07 remain frozen, FL08 remains host-complete, R05 remains closed, and
Python remains the default recorder. REG-14 remains partial.
[Readiness matrix](sn01-mvp-readiness.md) ·
[Machine-readable evidence](sn01-mvp-sprint02-linux.json)

## SN01 MVP acceleration · 2026-12-15

**CONNECTED HOST PASS** on `9fc0f4f82ec3da97a00b27761a291b8fee050717`. The current
native Virtual ECU supplies discovery, Engineering sessions, Catalog, live
measurement, calibration and device-owned recording. The admitted prelinked
deployment owner runs in its existing separate failure domain.
[MVP readiness and legacy reuse](sn01-mvp-readiness.md)

- **WP4.07**. SysAdmin stages a prepared ICD-09 bundle, verifies and resumes
  components, and displays the authoritative validation result. The connected
  test rejected an incomplete local bundle, resumed a partial upload, activated
  the admitted prelinked variants and verified previous-good rollback.
- **WP3.03, WP4.05 and WP4.09**. SysAdmin builds a periodic Logging Table from
  Catalog selection and shows device status and loss counters. The test recorded
  two native signals across Engineering disconnect and reconnect. A reader
  downloaded an earlier closed recording without stopping the current run.
  SysInspect opened the verified local session, and an independent MDF reader
  confirmed the recorded values.
- **WP4.08 and WP4.10**. SysInspect queries the live Catalog and selects
  channels for one admitted telemetry profile. The connected test received two
  native origins and retained existing Local/Live and analysis behavior.
- **Regression**. Both central builds passed (26 CTests with the optional
  Function Library and 21 with it disabled). All 163 Python regressions and 53
  frozen Function Library tests passed. Plan, policy, structured Calibration,
  resource admission and the existing REG-16 and selective REG-14 checks
  passed in their respective host scopes. [Machine-readable evidence](sn01-mvp-linux.json)

Open product blockers include the project authoring and native build-to-bundle
workflow, a bounded live raw CAN tap and monitor, and target identity, Ethernet,
CAN FD, timing, scheduler, ABI, standalone storage and recovery qualification.
Synchronized GNSS, IMU and video remain a later product increment. The full
REG-14 remains **PARTIAL**. FL01–FL07 remain frozen, FL08 remains **HOST
INTEGRATION COMPLETE**, R05 remains closed and Python remains the default
recorder.

## WP1.12 / FL08 host integration closure · 2026-12-15

**HOST INTEGRATION COMPLETE.** Development Review approved the host integration
and the user authorized publication and merge. PR #1 merged at
`2078a260c2c22f5149d357d5c203ee3c17319e81` with both branch histories intact.
The reviewed integration was `993a1d6dc5a47e81fc594fa1a3b6270a99fa76ba`.
The published integration branch ends at
`86d64443a37451f31ac11972ac84c86e508fb8e6`, which includes the qualified runner
fixes and their review evidence. [PR #1](https://github.com/Riddick-ulous/DataLogger/pull/1)

- **FL01–FL07 CLOSED / FROZEN.** All 88 blobs match
  `a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493`. The merge preserves the
  parallel hardware changes.
- **FL08-R01 CLOSED.** The hardened runner executed independent clean central
  builds with and without the optional Function Library. All 26 and 21 CTests
  passed respectively. The frozen runner passed 53/53 tests, and all 163
  service tests passed, including 34 Engineering tests with pinned Qt. Plan,
  policy, structured Calibration and resource admission also passed.
- **FL08-R02 CLOSED.** The rebuilt XCPlite shared library matched the qualified
  SHA-256 on the admitted Linux x86-64 build profile. Other build profiles
  remain unqualified.
- **REG-16 HOST PASS.** All three paths passed on the merge commit. The
  independent MDF reader verified 35 samples from 13 native commits, three
  calibration checkpoints and 33 committed segments.
- **REG-14 PARTIAL.** Independent MDF readback verified all 483 sampled rows,
  including valid Dynamics outputs after the five affected generation changes.
  Energy had 115 valid and six expected invalid observations. Traction,
  Thermal and Energy stayed at generation 1 and committed at every scheduled
  release across the measured transitions. The logical 60/60-second trigger
  window remained available with zero Capture losses.

Windows/MSVC, ARM execution, physical WCET, G4, CAN and storage qualification
remain open. R05 remains closed and Python remains the default recorder.
[Merge readiness](function_library/merge-readiness.md) ·
[Post-merge machine-readable evidence](function_library/fl08-post-merge-qualification.json)

## WP1.12 / FL08 Integration Sprint 01 · 2026-12-14 (historical)

**HOST PASS. Ready for Development Review.** The qualified implementation is
`00a7064555c0c67c2a7c546457dd1a0843779bf2`. Both central and Function Library
integration histories, parallel hardware changes, all 81 reviewed source blobs
and seven historical evidence files are preserved. FL01–FL07 remain frozen.

- The published frozen runner passed 53/53 tests. Central passed 26/26 with the
  optional Function Library and 21/21 with it disabled. All 163 service tests
  passed, including 34 Engineering tests with pinned Qt. Plan, policy,
  structured specification and resource admission checks also passed.
- **CONNECTED HOST PASS** for `REG16.connected_mdf`. Independent MDF readback
  verified 35 samples, 13 native commits, three calibration checkpoints and 33
  committed segments. The native prefix and authorized Capture gates passed.
- **CONNECTED HOST PASS** for selective REG-14 validity recovery. The separate
  fix `ae8f359ef74f500b17bfca082f123aa33442360e` binds host task inputs to
  their admitted producer generation. All five affected Dynamics generations
  regained valid samples. Energy's invalid count fell from 92 to six while
  preserving expected cutover and fault gaps. Independent readback verified all
  483 rows and zero Capture losses. The observed queue peak was four windows on
  the integrated run and three on the baseline. Full REG-14 remains **PARTIAL**.
- The integration runner uses separate pinned reference and MDF Python
  environments. XCPlite builds from the approved patch even after Git checkout
  normalization, with the qualified shared-library hash reproduced.

Development Review was pending at the end of this sprint. See
[merge readiness](function_library/merge-readiness.md) and the
[machine-readable sprint evidence](function_library/fl08-integration-qualification.json).

## WP1.12 / FL08 Function Library Integration · 2026-12-13 (historical)

Partial host integration on `vclp-functionlibrary-integration`; **not merge-ready**. FL01–FL07 are frozen at `a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493`. The isolated published runner passed 212/212 test executions across GCC/Clang Release and ASan/UBSan. The optional central CMake module, C/C++ link probes, native REG-16 prefix through Capture and existing ABI reference passed isolated host tests. All 81 source blob identities match the reviewed library. Resource metadata, WP1.10 declared host budget example and generated function reference are available. WP5.06 handoff uses the existing draft interfaces without changing applications.

Full pinned root build, plan/policy and repository regression are blocked by checkout/toolchain availability. REG-16 remains open: the authorized Dataset → native Capture fixture now passes GCC/Clang Release and ASan/UBSan (13 commits, 35 rows, 3 checkpoints, identical evidence). The opt-in connected MDF test is implemented, but actual writer/independent reader execution is blocked by unavailable pinned dependencies. The isolated parent CMake test passes; full root qualification remains blocked. See [REG-16 qualification summary](function_library/reg16-qualification-summary.json). Windows/MSVC, ARM, Qt and physical G4 remain unqualified. No acceptance or gate status is promoted. See [FL08 merge-readiness](function_library/merge-readiness.md) and [machine-readable host summary](function_library/host-summary.json).

## Selective Dynamics deployment and recovery · 2026-12-14

Tested source revision `a4642390c7088186b11d4b6304e7d32b69019ecc`.
The branch includes parallel RK3506 bring-up through `486b0e4`.

| Scope | Status and evidence | Remaining gates |
|---|---|---|
| WP1.03 / WP3.12 | **CONNECTED HOST PASS** for the prelinked Dynamics slot. The existing Deployment Service admits the exact bundle and one staged context, revokes the old handle and TX ownership, and verifies the native app generation. A stale generation and incompatible state schema were rejected. Dynamics reached generation 7. Traction, Thermal and Energy stayed at generation 1 and committed at every scheduled release across the measured boundaries. The host CAN regression verifies revocation of queued requests and completion of an already handed-off frame. | Other replaceable slots, target ELF and physical CAN/AMP qualification remain open. |
| WP3.12 recovery | **CONNECTED HOST PASS** for failed-start previous-good recovery and a withheld post-start verification. Native readback resolved the surviving owner's uncertain transaction before rollback. A separate native process kill before verification retained `IN_DOUBT`; a new owner remained fenced even with the same SIL boot labels. Older uncertain records without an owner identity also remain unresolved. | Native owner loss remains **PARTIAL**. Authoritative target restart and physical recovery are open. |
| WP1.09 | **CONNECTED HOST PASS** for the 80-byte Dynamics checkpoint payload. It binds the release sequence to the app artifact, schema, owner incarnation, generation and logical time. The existing checkpoint store verifies persistence. The cyclic path only handles native RAM. The previous-good app restored release sequence 4,500 after a failed candidate start. The active calibration revision carried across cutovers. | Cross-owner warm restore, coordinated multi-app checkpoints and target storage qualification remain open. |
| WP5.06 / REG-14 | **PARTIAL**, with a connected host pass for the extended Engineering workflow. An independent MDF reader reconstructed all 483 sampled user rows with their generations and dataset revisions. A missing Dynamics publication at the failed-start boundary and the corresponding native invalid Energy row were verified. Deployment events matched their downloaded manifest hashes. The 60 s pre-trigger and 60 s post-trigger windows remained available. Capture reported zero dropped windows, observations, raw frames or Core rows. | The logical-time run uses a sparse logging profile. Sustained throughput, physical CAN timing, complete REG-14 acceptance and target qualification remain open. |
| WP3.05 / WP3.09 / WP4.09 | **CONNECTED HOST PASS** for same-snapshot download resume after two complete segments and rejection of an advanced snapshot in the existing destination. The host retention test also rejected reads after lease expiry and rejected re-admission of an evicted artifact. **HOST PASS** for read-only interrupted recording recovery after SIGKILL. It preserved the verified segment, reported the last verified end and left the tail's duration and loss count unknown. | WP3.09 remains **PARTIAL**. Continuing a closed or interrupted historical session would require an approved owner and continuation contract. |
| Calibration recovery | **HOST PASS** for owner loss after a rebased patch was prepared and after native activation before verified journal commit. The recovered journal preserved the authenticated request fingerprint and effective Dataset identity. It distinguished `PREPARED` from `IN_DOUBT`. | Cross-boot reconciliation requires authoritative native evidence. |

The selective run retained 271 MDF segments and 11,904,992 MDF bytes. The
reader resumed at the same snapshot at logical 61 seconds, and all four apps
and the writer advanced through logical 62 seconds while the transfer
was open. The measured capture queue peak was three windows.
See the [run evidence](WP5.06-selective-deployment-linux.json).

The central host regression passed 21/21. The separate suites passed SIL 19,
Logging 15, MDF/XCP 31, Engineering 34 with pinned Qt, Catalog/CDF 17,
Deployment 7, Virtual ECU 15, Calibration 5, Measurement 3, Application
State 2, Loader 2, Infrastructure 4, Runner 3, Wire 4 and Standards 2.
Plan structure, policy and the structured calibration specification passed.
The SHA-256 verified XCPlite library was reproduced byte-for-byte from pinned
source and the documented mixed-EOL patch. The clean checkout normalizes
that patch's line endings and could not apply it directly.

The released Application ABI and wire formats are unchanged. Python remains
the standard MDF recorder and R05 remains closed.

## Connected Reference Vehicle Deployment and REG-14 · 2026-12-13

Verified code through `135b1c1`. Parallel RK3506 bring-up through `c6d71f6`
is in the branch history. R05 is closed and Python is the default recorder.

| Work package / criterion | Verified host evidence | Open scope |
|---|---|---|
| WP3.12 / WP1.03 | The trusted host package pins the executable, four compiled application descriptors, Catalog, initial Dataset, Logging Table profile and resource demand. Engineering resumes an interrupted Catalog upload, validates hashes and admission, rejects an incompatible ABI and a stale expected generation, activates the initial four-app lifecycle and verifies running task IDs, Dataset and executable digest at generation 1. Killing the native owner after startup and before verification leaves persistent `IN_DOUBT`; a fresh owner cannot establish the previous outcome. | Per-app hot replacement and previous-good under the Reference Vehicle coordinator need separately admitted prelinked descriptors and generation-safe binding for the replaced origin while preserving unaffected peer routing and capture. The existing stand-alone native owner has rollback coverage. Target ELF and physical restart qualification remain open. |
| WP4.01 / WP4.02 | Existing UDP discovery and TCP HELLO over experimental loopback. Two independently admitted Engineering clients browse and subscribe to all four actual Catalog outputs. The read-only client is denied a scalar write; the operator activates the edit through the native bank and obtains `APPLIED`. A stalled display queue drops its own observations while recording and multicast relay continue. | Persistent Reference Vehicle service outside the scripted driver, broader management commands and production transport qualification. |
| WP3.05 / WP3.09, REG-20 | Up to two active reader leases per recorder, bounded by independently admitted storage and a 120-second monotonic TTL. Verified segment names and SHA-256 digests are fenced per connection. A network client disconnects after reading a prefix and resumes via an exact artifact digest. Reader release, expiry, quota rejection, overlap with trigger reservation, continued writer progress and eventual rolling eviction are exercised. Host session numbers are durable, uniquely reserved across restart and name collision, and may skip numbers. | Host-only scoped leases. A reconnect can resume only artifacts still advertised at the same digest. Retention and power-off on target storage remain open. |
| WP5.06, REG-14 | Build, remote stage/deploy, discover, connect, measure, calibrate, record, download while recording, independently verify and replay completed for the initial prelinked package. Available trigger range was 0–120 s with the trigger at logical 60 s. Four 1 Hz user channels gave **484 independently reconstructed rows**, including exact original values, source times, identities, quality, boot and revision. All four apps advanced during the active download. Capture lost zero windows, user observations, raw frames or Core samples. | REG-14 remains partial for replacement/rollback in this four-app flow, broader raw load, production performance and hardware qualification. The full window deliberately uses a sparse host recording profile. |
| WP4.07, REG-17 | SysAdmin exposes active/local artifact differences and a separate explicit Pull. The host regression pulls the verified active variant, confirms the local manifest is unchanged and rejects a stale generation after rollback. | Production approval, fleet and target deployment admission and Reference Vehicle hot replacement remain open. |
| WP3.07, CAL-C | Two connected clients stage edits against one revision. After one native activation, Prepare safely rebases a disjoint admitted patch, preserving both values. An overlapping staged patch is rejected. The journal recovers the applied rebased target from the original authenticated intent. | Recovery of in-flight sessions and requests across native owner or boot loss remains conservative. Full Reference Vehicle application-state integration and resumed recording discontinuities remain open under WP1.09/WP3.09. |

Seed 42 produced **39,603 native commits**, 256 retained MDF segments and
11,910,448 MDF bytes. The published JSON recorded a queue peak of three
windows. Three controlled repeats at source revision `135b1c1` observed
peaks of 3, 4 and 2, with identical MDF size and zero capture loss. The
active snapshot occupied 6,143,194 bytes including metadata and recorded
through logical 61 seconds. All four origins advanced and the writer published
through 62 seconds while the transfer was open. The accelerated run took
7.35 seconds with 154,924 KiB peak host RSS, including the independent replay.
The OS reported 115,512 KiB maximum child RSS for the run, including process
startup. The result is a tmpfs logical-time check with storage-boundary pacing
by the test driver. Physical CAN timing, sustained throughput, SSD power loss
and ARM/AMP acceptance remain unverified.

See the [machine-readable package and trace summary](WP5.06-reg14-connected-linux.json)
and [reproduction commands](../../projects/reference_vehicle/README.md).

The plan validator, policy and structured calibration specifications passed.
A fresh Release build passed Host CTest 21, SIL 16, Logging 14, Deployment 7,
Calibration 5, Measurement 3, Catalog/CDF 17, MDF/XCP 31, Application State 2,
Virtual ECU 15, Wire 4 and Standards 2. Engineering passed 33 tests with pinned
PySide6 6.8.3 in offscreen mode.

Next dependency-ready tasks are independent prelinked replacement with
generation-bound bindings under WP3.12, native per-app checkpoint and
restore under WP1.09, and host interrupted-session discontinuity and
retention recovery under WP3.09/WP3.05.

## Native CAN TX and four-application Reference Vehicle SIL · 2026-12-13

Verified implementation through `68387cc` and integrated parallel RK3506
bring-up at `f75fe9a`. R05 remains closed. Python remains the default recorder.
No ABI field, SDK function signature or wire format changed.

| Scope | New implementation and evidence | Remaining acceptance |
|---|---|---|
| WP1.07 / WP1.11, Native CAN TX (partial) | The existing SDK trampoline validates and copies the 96-byte ICD-05 request into an admitted native SPSC port. Per-context admission, exact bus/ID/format ownership, generation checks at attach/retirement and drain, state, deadline and queue validation are tested. The simulated transport independently models queue, send completion and receive disposition. A native request accepted before a hook fault remained queued. In the combined scenario one deadline-missed release discarded its staged output and still transmitted its accepted CAN request. | Target HAL binding, physical controller timing and admission, full target lifecycle/epoch verification and supported hardware formats. |
| WP5.03 / WP5.06, reference runtime (partial) | Four separately compiled C applications use Catalog/DBC generated bindings, native snapshots, exclusive logical cores, two Stores, native lifecycle and output commits. Thermal feeds Traction and Dynamics feeds Energy through validated ICD-04 EXT traffic. Seed 42 repeats the same 450 ms result: 151 commits, 80 native-originated CAN FD completions. A simulated bus-off produced eight native rejections. Sensor failure and peer partition yielded explicit invalid values and verified recovery. Admission checks declared budgets at 100,000 ppm per core, native TX peak one of four entries per App, virtual CAN peak two of four per bus. | Physical multicore execution and latency, target four-bus load, full deployment and reviewed Function Library integration. The scenario runs under one serialized host coordinator using scripted sensor values. |
| WP3.07 / WP3.09 / WP3.10 / WP4.09, Engineering and Capture (partial) | Two independently admitted in-process Engineering sessions observed the same native commits as the telemetry profiles. The connected replay also exercised actual multicast relay and receiver for both source boots. Online gain activation populated all four native snapshots and verified the effective revision. The triggered Python recording carried 15 verified segments and 434,144 bytes with zero Capture drops. Independent MDF CAN reading matched all 80 completions and the stopped-session download reconstructed both datasets and SysInspect statistics. | Remote four-app management endpoint and full-window/throughput qualification. The short run reports an incomplete post-trigger window, with the original requested duration retained. |
| WP1.08 / WP1.13, stimulation and diagnostics (partial) | Two Float64 input overrides ran simultaneously and expired by TTL. Native selected input bits, timestamp and quality and original Store values are available in MDF. Core records include authoritative simulated bus state, accepted transmit outcomes and native missed-release counters. | Persistent control-owner audit, broader scalar types and physical scheduler, clock and controller providers. |
| WP5.05, FMI preparation (partial) | Bounded fixed-step contract exercises monotonic logical times, explicit units and immutable parameter identities. An invalid backend result requires restart. | FMI 2/3 adapter, FMU qualification, tolerances/licensing and separate plant integration. |

Fresh Release Host CTest passed 21 tests. SIL passed 13 tests, Engineering offscreen
with pinned PySide6 passed all 33, MDF/XCP passed 31, Logging 11, Virtual ECU 15,
Calibration 5, Measurement 3, Catalog/CDF 17, Deployment 7, and Standards 2.
Plan, policy and structured specification checks passed. Physical timing remains
`UNKNOWN`. See [the reproduction and limit notes](../../projects/reference_vehicle/README.md).

## Virtual CAN, Signal Stimulation and Connected SIL · 2026-12-13

Verified implementation through `0bb58c1`. All timing here is logical host
time and all MDF evidence is from the existing Python recorder. R05 remains
closed. SDK, Application ABI and wire record formats are unchanged.

| Scope | New host evidence | Open acceptance / target dependencies |
|---|---|---|
| WP1.11 / ICD-05 (partial) | Shared DBC parser and TX encoder for Intel/Motorola, signed values, declared ranges, standard/extended IDs and single-level multiplexing. Static TX ownership and bounded per-bus queues separate request time, earliest time, readiness, transmit start, transmit completion and receive disposition. Raw, cyclic and event TX, deadline misses, overflow, acyclic rate-limited gateway and a configurable payload counter/CRC-8 check vector passed. Existing generated native RX remains in use. | Physical controller admission and HAL, generated target TX and application SDK dispatch, full multi-writer message state, project-specific CRC recipes, advanced DBC and gateway functions and four-bus physical load. |
| WP5.04 / WP5.03 (partial) | Deterministic independent CAN buses model arbitration, Classical and FD/BRS timing, delay, loss, corrupt delivery, overflow and bus-off/recovery. The virtual peer layer exercises bounded loss, jitter-driven reordering, partition/rejoin and stale packets. The connected scenario twice reproduced six commits and the same logical trace at seed 42. A host TX adapter consumes actual native commits. Measurement and telemetry observed the same outputs while calibration and MDF recording were active. The independent reader verified six outputs, six original inputs, twelve directed Raw CAN frames, revisions and two CAN state events. | Full ISO timing/retries, integration with the physical HAL, application-native TX invocation, complete combined four-app tests and physical latency qualification. |
| WP1.08 / AR39 (partial) | Authorized, opt-in Float64 constant/piecewise-constant overrides use session ownership, priority, equal-priority rejection, explicit cancellation, TTL and reset. Native task snapshot selection preserves Store originals and propagates `SUBSTITUTED`. Local and loopback tests cover distinct owners, denied mutation, disconnection, expiry and boot reset. MDF confirms original bits, selected source IDs, actual effective outputs and unchanged raw CAN. | General multi-signal recipes, selectable time domains, persistent owner/control audit and production topology and authorization qualification. |
| WP1.13 (partial) | Core readback uses the native RX provider, Capture drop/commit counts and, when explicitly attached, authoritative SIL TX/errors/drops/state. Bus-off and recovery are stored in the dedicated two-window critical Core event lane. Virtual transport diagnostics expose occupancy, high water, deadlines and disposition counts. Unavailable physical providers remain invalid. | Complete scheduler/time/physical CAN providers and target verification of the full Core profile. |
| WP5.06 (partial) | Initial host-only Dynamics, Traction, Thermal and Energy interface artifacts define stable Catalog UUIDs, units, one exclusive core per app, task periods, memory and declared execution budgets, and four logical DBCs. Validation compiles each DBC and each task's owned native bindings. | FMI plant and actual app integration, deployment, measured resource admission and acceptance. No Function Library merge or vehicle model included. |

Plan, policy, structured specification and LP64 ABI checks passed. Regression
results include Host CTest 20, SIL 9, Virtual ECU 15, MDF/XCP 31, Logging 11,
Calibration 5, Measurement 3, Catalog/CDF 17, Deployment 7, and Standards 2.
Engineering discovery passed 31 tests and skipped 2 Qt tests because PySide6
was absent. Reproduction, frame-duration assumptions and queue limits are in
[the Virtual ECU guide](../../simulation/virtual_ecu/README.md). Physical
500-microsecond CAN-to-Store and four-bus host/target load gates remain open.

## Connected Logging, Trigger Engine and Hybrid Storage · 2026-12-13

Verified implementation through `4cfdaf2`. Host policy enables hybrid eviction
only when a session explicitly requests a retention profile. Python remains the
default recorder. R05 stays closed. No Application ABI or wire changes.

| Scope | New host evidence | Open acceptance |
|---|---|---|
| WP3.02 / WP3.03, AC-3.02-01 / AC-3.03-01 (partial) | The admitted Logging Table determines storage independently of measurement and telemetry. Native Signal Store exports feed periodic, source-event, typed change and delta sampling. The sink preserves exact scheduled/capture/source/dispatch times, held flag, quality and original commit, release, epoch, source sequence and revision. An independent MDF reader verified four exact capture times, two held repeats across distinct commits and a missed periodic slot. Empty table evidence includes the 76-channel Core profile with native CAN counters and invalid unavailable providers. Boolean conditions, rising/level rules, debounce, holdoff and a faster periodic burst on confirmed trigger are admitted. A native Boolean edge triggered actual MDF capture; exact UInt64 delta and quality comparison were also tested. | Other ICD-08 trigger sources and edge directions, full target gate behavior, complete Core event and provider coverage, explicit synthetic never-published user rows and combined full-load target profiles. This connected host profile admits 16 user channels and 256 declared samples/s; the approved target limits are unchanged. |
| WP3.05 / WP3.09, AC-3.05-01 / SC-D03 (partial) | One existing MDF writer owns segment publication and eviction. A 145-second accelerated logical-time scenario committed two overlapping events. An independent reader verified all 121 one-Hz user samples in the second event from 22 s through 142 s. The first event was retriggered from 60 s to 65 s and then released; the second event's hash-verified files remained available. The final manifest contained 248 segments and 8,177,056 retained MDF bytes with 45 segments evicted and a writer queue peak of 2. Deliberate budget exhaustion, a blocked writer and a failure after rename before manifest commit produced explicit incomplete evidence. The recovery scan refused to list an orphan as a verified segment. A loopback operator triggered a session, a reader was denied mutation, and the reader downloaded the stopped incomplete session with its trigger and independently decoded calibration history. | Filesystem crash injection and verification were on tmpfs with accelerated logical time. Physical SSD throughput, wear, slow-storage qualification, full 60-second power-off and power-cut recovery remain open. No automatic append or online resume of interrupted sessions. Download pins for readers of an active rolling session, storage coordination across sessions, and compaction/reuse of the bounded event history are outstanding. |
| WP1.10 (partial) | A single writer queue has independent admission for 8 user windows, 2 Core windows, 2 calibration windows and 2 control requests, plus one worker window. User backlog did not consume Core or calibration capacity. Hybrid admission counts actual finalized MDF bytes against the per-second and retained segment budgets and reserves 2 MiB separately for immutable Catalog/dataset artifacts. Cancellation and rejected calibration artifact preparation released or preserved the reservation as appropriate. Measurement and telemetry share an actual 8,192-cell host delivery budget; multi-channel telemetry admission is atomic and closure/expiry releases cells. | The free-space check is advisory for the host profile. No physical reservation against other processes or unified platform-wide inventory. Target queue, filesystem and timing qualification remain open. |
| WP3.07 (carried forward) | Exercised scalar activation against saturated user recording using the independent calibration queue and the existing journal/native readback. | Staging-to-Prepare rebase, reconciliation without a retained native owner and restart-safe response replay remain open. |

The trigger manifest preserves requested and available bounds, retrigger times,
segment references and release state. Recording outcome includes bounded
aggregate Capture loss spans and periodic misses. A stopped post-trigger
window with uncovered time is incomplete. An accepted control request first
returns `QUEUED`; the sole writer applies byte/event admission before publishing
the trigger. The file segment budget excludes separately admitted artifacts and
manifest/pending-file headroom.

Reproduce from `VCLP/` using the host build and MDF environment described in
[CI instructions](../../ci/README.md). Run
`TMPDIR=/dev/shm PYTHONPATH=. python -m unittest discover -s tests/logging -v`.
The connected tests use the actual `vclp_virtual_runtime` executable. For
loopback authorization, trigger transfer and download, also run
`python -m unittest discover -s tests/engineering -p test_session_network.py`.

Validation passed for the plan, GA-002 policy, structured calibration
specification and host ABI layouts. Regression results include Host CTest 20,
MDF/XCP 31, Logging 11, Calibration 5, Measurement 3, Deployment 7, and
Catalog/CDF 17. The Engineering discovery run passed 29 tests with 2 Qt tests
skipped because PySide6 was absent. The subsequent session network run passed
3 tests including the new remote trigger and incomplete download.

Next dependency-ready tasks are active reader leases, interrupted-session
lifecycle and exact gap-range reporting, additional trigger providers and
cross-session storage admission. Follow with paced filesystem tests, full
approved mixed-rate load and physical qualification.

## Calibration reliability and platform admission · 2026-12-13

Verified implementation through `da5595a`; the documentation commit follows
that revision. All evidence below is for the host. R05 remains closed and
Python remains the default recorder.

| Scope | New implementation and evidence | Remaining acceptance |
|---|---|---|
| WP3.07 / CAL-C, SC-C01–04 (partial) | Authorized Engineering patches carry expected write and dependency object hashes plus boot, Catalog and deployment-generation evidence. For an older known base, re-materialization at staging requires all affected object hashes to match. Two authenticated clients activated disjoint stale edits on the native bank and read back both changes. Same-object writes, omitted dependency revisions, changed dependencies, obsolete boot evidence, a prepared legacy transaction after native deployment and rollback, altered requests and use by another session were rejected. A repeated patch or activation in the same live session did not reapply the transaction. The journal stores the canonical request digest and both requested and effective bases. | Once staged, the effective base still must match at Prepare. Automatic rebase after an intervening activation, recipe-derived read dependencies, full CAL-C logical request/response, cross-session exact-response replay and production group coordination remain open. Restart protects used IDs from reapplication and exposes journal status to the authorized actor. |
| WP3.07 / CAL-D, SC-D01–04 (partial) | The Python path reserves one bounded Capture window and admits the immutable dataset before arming. ACTIVATE, COMMIT and checkpoint evidence occupy one window. A native scalar/map burst with a deliberately stalled writer filled the reservation. The next activation was rejected while PREPARED, with native readback still at the preceding revision and the service healthy. Recording drained to COMPLETE. An independent MDF reader reconstructed the checkpoint sequence in exact order. An injected journal failure after native activation left IN_DOUBT; same-owner reconciliation compared actual native bank readback and persisted APPLIED without reactivation. | The host journal has a 32 MiB logical activation preflight with 16 KiB headroom. It is an advisory free-space check plus a durable STARTED barrier. A hard filesystem reservation, reconciliation after owner or boot loss, reconciliation while the experimental native recorder is open, and full target failure qualification remain open. Writer/storage failures after arming can still produce incomplete evidence. |
| WP1.10 (partial) | Optional trusted host deployment profiles account for declared task periods, execution budgets, state/stack/workspace, Signal Store, IPC, CAN/Ethernet, Capture, recording queues and rate, calibration banks/scratch/journal, and measurement/telemetry slots. Mandatory System Core quantities are deducted independently. Engineering exposes the decision for a verified staged resource artifact. Connected validation rejected simultaneous per-core CPU and reserved queue overbooking with deterministic reason codes. Exact per-core budget equality passed. | Profile sizes and cross-subsystem totals are declared. Live inventory accounting, cross-link and per-reservation peak tests, schedulability interference analysis and measured WCET/physical timing are outstanding. Timing is reported UNKNOWN. |
| WP3.03 / AC-3.03-01 (partial) | Host Logging Table v1 admission validates Catalog UUIDs and the independent storage rate. An empty table retains all 76 System Core channel IDs. Periodic deadline arithmetic exposes missed intervals. Bounded pre/post-trigger planning keeps 60 seconds on both sides, reports missing history and joins overlapping retriggers after a successful reservation. A rejected reservation preserves the accepted range. | Live scheduler and Capture wiring, gated source events, typed change/delta, edge/level, debounce, holdoff, burst capture and the storage owner for durable pinning are open. AC-3.03-01 and physical recording windows remain open. |

Checks passed: plan/DAG, GA-002 policy and anchors, structured calibration
specification and host ABI layouts, Host CTest 20, Engineering offscreen 31,
Engineering network 4 after the follow-up fence changes, MDF/XCP 31,
Calibration 5, Measurement 2, Logging 2, Deployment 7 with the native owner,
Catalog/CDF 17 with the external CDF 2.0 DTD, and Standards 2. Physical WCET,
storage durability and power-off qualification are pending.

Next dependency-ready tasks are CAL-C prepare-time rebase and restart-safe
reconciliation with retained authoritative owner evidence; connect the
WP1.10 budget report to live reservations; wire WP3.03 deadlines and triggers
to actual Capture and the WP3.05 retention owner. Historical calibration
overlays and other optional Engineering changes remain open.

## Calibration Workbench and Engineering workflow · 2026-12-13

Verified implementation through `807c22b`. The plan validator, policy and
structured specification check passed. Host CTest passed 20 tests.
Engineering offscreen passed 27, MDF including XCP 31, Calibration 4,
and Measurement 2. WP acceptance remains partial.

- **WP4.06 / WP3.07, partial connected host evidence.** SysAdmin includes a
  searchable parameter browser, scalar and structured editors, a curve plot,
  axis views, bounded TSV paste and signed incremental cell edits. The host
  admits up to 128 edits at the displayed exact base, validates the resulting
  immutable Dataset through its Catalog and native bank, and reports confirmed,
  rejected or uncertain activation. This loopback adapter uses an exact base
  for the whole revision. Stale disjoint edits require a fresh read and explicit
  retry. Distributed coordination and dependency-aware auto-rebase remain open.
- **WP3.06, partial.** Named freezes persist immutable SHA-256 artifacts.
  Connected clients exercised compare, three-way disjoint object merge, an
  explicit same-object conflict, rejected Curve axis order, reader denial,
  verified restore, and reconstruction of activated revisions from committed
  MDF. Undo/redo in SysAdmin use revision-checked restore transactions.
  Names refer to immutable snapshots. Persistent movable branch references,
  selective per-conflict resolution and migration remain open.
- **CAL-D, partial.** The Workbench uses actual bounded native lookup
  observations and marks application-reported interpolation by the recorded
  flag. Live tests verify standard lookups at the new revision. The MDF reader
  decodes recorded custom lookup provenance where that group exists. The
  historical fixture verifies cells, weights, revision and release sequence.
  Replay overlays, physical timing, and multi-instance production evidence
  remain open. A rapid activation burst during an early test hit the existing
  recording reservation and correctly entered uncertainty. The paced connected
  workflow passed. Burst admission and recovery remain separate qualification.
- **WP4.02 / WP4.07, partial.** SysAdmin can select a local project/variant
  manifest and compare it with the active manifest digest, device generation,
  native readback, staged artifacts and existing admission outcome. Existing
  staging and rollback are reused. Project library migration, complete device
  history and target loading remain open.
- **WP4.10, partial.** SysInspect exports full-resolution recorded scalar
  samples via the verified reader. CSV retains exact rational timestamps,
  values, quality and explicit gaps. Multi-Y overlays, Math Channels,
  condition indicators and persistent source bindings remain open.
- **Desktop review.** PowerShell launcher and a Virtual ECU review workspace
  are provided. Windows execution is NOT_RUN. The connected Linux Qt tests
  exercise discovery, native map edit and readback, dataset compare,
  recording, and deployment comparison. [Reproduction and screenshots](../../engineering/ui/README.md)

## Session Library, Acquisition Manager and Local/Live · 2026-12-13

- **WP3.09 / WP4.09, partial connected host evidence.** SysInspect scans and
  verifies existing manifests, exposes incomplete or corrupt segments and
  reads committed tracks across compatible segments. Exact duplicate
  timestamps, UInt64 values, record identities and quality flags survived
  independent MDF readback. Boot, domain, epoch, generation and producer
  context partition the tracks. The default host Python recorder seeds a
  session UUID and persists the Catalog artifact. Old manifests use an ID
  derived from their first committed digest. Core events and verified
  calibration dataset revisions are inspectable. Persistent run counters,
  richer lap/media metadata and complete native nested bundle indexing remain open.
- **WP3.10 / WP4.08, experimental host transport.** The authoritative
  Acquisition Manager admitted one upstream connection per canonicalized
  active profile. One in-process relay emitted IPv4 multicast with TTL 1.
  Actual 1, 2 and 16 receiver configurations matched packets within each
  batch. In the final screening run the relay forwarded three observations
  for each configuration. One upstream response per batch carried 1,329,
  1,338 and 1,338 bytes respectively. Multicast payload totals were 1,326,
  1,335 and 1,335 bytes, independent of receiver count. Host tests exercised duplicate attach rejection, stale HELLO,
  lease expiry, receiver sequence gaps, source drops and relay replacement.
  Physical LAN behavior and sustained vehicle transport qualification remain open.
- **WP4.10, connected desktop.** The global Local/Live selection and T
  shortcut change the explicit source. Pinned Local or Live tracks retain
  their source across the transition, and the final obsolete live binding
  releases the upstream lease. Linked windows check recorded context.
  Multi-Y overlays and persistence of pinned source bindings remain open.
- **Resumable download.** The authorized loopback client resumed an MDF
  artifact at byte 33, recovered verified Catalog and historical dataset
  artifacts and reopened the session while a new recording remained OPEN.
  Historical media and native nested-stream downloads remain open.
- **Resource screening.** Four host MDF segments with 65,536 exact UInt64
  records occupied 5,916,320 bytes. Verified index construction took 35 ms
  and a full-resolution query took 373 ms. The relay uses a 1,200-byte
  datagram budget, 16 admitted queued observations per source and a
  4,096-observation desktop live window per channel. These are host observations
  and configured bounds, not target qualification.
- **Verification.** Plan, policy and structured calibration specifications
  passed. Host CTest passed 20 tests. Engineering offscreen passed 25, MDF
  including XCP 31, Calibration 4, Measurement 2. See the
  [desktop README and screenshots](../../engineering/ui/README.md)
  and [host transfer instructions](../../engineering/network/README.md).

## Common Engineering components and workspace migration · 2026-12-12

The owner authorized direct integration of first-party DataLogger and
ClusterManager code and tests. The connected desktop no longer needs a source
checkout at runtime. Pinned provenance, feature preservation and current
limits are recorded in the [reuse assessment](engineering-reuse-assessment.md).
Verified implementation through `a17a03e`, rebased over the concurrent
hardware work through `6ac5322`.

- **WP4.04 / WP4.05 / WP3.11, connected host evidence.** SysAdmin uses a
  searchable Catalog tree and persistent UUIDs, with independent Numeric,
  Graph, Gauge, Table and Status displays. The native host now routes
  Catalog-bound mixed-width scalar observations from Task 9/core 0 and
  Task 10/core 1 into existing Acquisition Manager sessions. The network
  regression checks all twelve scalar types and two sessions sharing the
  slow source. Invalid IDs are rejected and stale UI responses are fenced.
  The 32,768-entry Browser test uses synthetic Catalog descriptors only.
- **WP4.04, workspace migration.** Named profiles store Qt docking geometry
  and per-instance bindings and properties. Existing INI dock state and
  MCU_Sim schema-1 Live TOML have explicit import paths. The latter requires
  a reviewed legacy-channel-to-Catalog-UUID map and compatible Catalog units.
  The connected test split and hid displays, restored a saved profile and
  imported an inactive layout while recording stayed open.
- **WP4.09 / WP4.10, connected MDF evidence.** SysInspect reads several traces
  from a real file with independent Y axes and reference lines, observed-sample
  cursors, linked/independent time windows, zoom, pan and raw range statistics.
  Reader requests contain at most 8,192 records and reduce the count for
  wide records to target 4 MiB per read. Valid and invalid duplicate
  timestamps retain distinct record identities. Raw integer masters and
  verified committed VCLP dispatch companion fields preserve exact time.
  Analysis preserves integer values and uses streaming moments. Plot
  decimation uses a separate budget and interrupts traces on invalid samples
  and reported Capture loss. The previous checkout adapter and its sample
  cap were removed.
- **MDF resource screening.** On this host, tracing allocations during
  full-range analysis of 131,072 and 524,288 exact UInt64 observations with
  `asammdf` 8.8.35 took 3.014 and 12.483 seconds. The traced peaks were
  2.73 and 4.73 MiB. A separate 300,000-record run observed about 0.3 MiB of
  live traced allocations after each sampled read. With tracing disabled,
  the 524,288-record UInt64 file took 0.876 s end to end to analyse. An exact
  64-record subrange of that 8,389,840-byte file took 0.017 s. Compressed-block
  costs, process RSS and multi-hour interactive performance remain to be qualified.
- **WP4.07, partial host evidence.** The DBC Manager uses the current VCLP
  standard DLC8 RX compiler and Catalog source-key rules to validate a local
  draft with scoped IDs and digests. TX authoring and project artifact
  compare/pull/merge remain open. Existing authorized deployment and
  calibration workflows passed their connected regression.
- **Verification.** Plan, policy, and structured calibration specifications
  passed. Host CTest passed 20. MDF including loopback XCP passed 31,
  Measurement 2, Calibration 4, and Engineering offscreen 22. ClusterManager
  chart, workspace and widget runtime suites passed 53 at the pinned revision.
  MCU_Sim Catalog, DBC, layout and session suites passed 37 with its built-in
  parser. Its optional cantools 40.7.1 run rejected `VFrameFormat` in the
  legacy FD fixture. The VCLP draft workflow uses its existing compiler.
  [Desktop README and screenshots](../../engineering/ui/README.md)
- **Next.** Connect verified session/lap sources and Local/Live relay under
  WP3.09/3.10 and WP4.08, then extend linked analysis across segments under
  WP4.09/4.10 and component compare/readback under WP4.07. Multi-monitor,
  Windows packaging, larger admitted live profiles, target deployment and
  physical qualification remain open. The WP acceptance statuses are partial.

## Engineering desktop reuse preview · superseded by direct integration

The initial checkout-based range-statistics experiment was verified at
`aca6c18` and documented at `4586863`. It passed ten Engineering tests
including independent comparison on a real Virtual ECU recording. Its runtime
checkout and range-size restrictions were specific to that increment.

## Engineering desktop foundation · 2026-12-12

Verified implementation through `0514cf1`. AR31/33/42/43 and ICD-12 specify
the separate tools and their shared services. No approved toolkit decision
was found. PySide6 Essentials 6.8.3 is the experimental Qt Widgets candidate.
The [desktop procedure and comparison](../../engineering/ui/README.md)
document the recommendation and the open redistribution, Windows,
multi-monitor and performance gates.

- **WP4.03/4.04, functional host evidence.** Separate FindSys, SysAdmin and
  SysInspect launches use a common dock shell, local workspace persistence,
  worker-thread requests and structured errors. Qt found the running
  Virtual ECU by UDP and supplied its observed incarnation for SysAdmin
  HELLO. Manual endpoints and duplicate/stale/incompatible handling reuse
  the common discovery and connection logic. Offscreen tests restored dock
  visibility. Multi-monitor behavior and production Windows packaging
  remain unverified.
- **WP4.05, connected host evidence.** A searchable Catalog and properties
  view, authoritative system status and Core diagnostics, and one admitted
  f64 live signal with source/quality/sequence and local receipt age use the
  existing backend. The test read 5 → 7 while recording, rejected a reader
  write, hid the measurement dock, and verified the recording continued.
  Larger catalogs, multiple selectable signals, linked displays and load
  qualification remain open.
- **WP4.06/4.07, partial host evidence.** The desktop exercised scalar gain,
  curve-cell and map-cell edits with readback, and restored the original
  calibration revision through the authorized transaction service. The
  deployment UI staged and uploaded real admitted host selector artifacts,
  validated bundles, activated generations 3 and 4 and restored previous-good
  in generation 5. Production artifact deployment, graphical curve/map
  editors, active-cell overlays, workspace templates and broader approval
  policy remain open.
- **WP4.09/4.10, partial offline evidence.** SysInspect enumerates channels
  in an actual recorded MDF segment and plots selected numerical ranges.
  Bounded reader chunks keep extrema per display bucket, preserving invalid
  breaks. A separate test checks range bounds, extrema and unchanged
  full-resolution samples. Multi-file indexing, live relay (WP4.08),
  analysis, export and multi-channel graphs remain open.

Verified with plan, policy and structured specification checks. Host CTest
20/20, MDF/XCP 31/31 (pinned multi-ODT library), Engineering 8/8 including the
connected PySide6 offscreen and offline-decimation tests, Acquisition 2/2,
Calibration 4/4 and App State 2/2 passed. Offscreen Qt screenshots show
[FindSys discovery](desktop/findsys.png), [SysAdmin live and recording](desktop/sysadmin.png)
and [SysInspect MDF readback](desktop/sysinspect.png). The Qt wheel was
installed on shared memory for this test after the workspace volume ran
out of room during the first install. This evidence is Linux host only.
R05 remains closed and Python remains the recorder default.

## Networked Virtual ECU and common Engineering services · 2026-12-12

Verified implementation through `9575812`. R05 remains closed. The existing
Python recorder remains the default.

- **WP4.01/4.02, WP5.03 and WP3.11, connected host evidence.** The
  experimental loopback owner composes native measurement, Catalog,
  Calibration, Python recording, diagnostics and optional prelinked
  deployment services. The same test authorized operator and reader
  connections, denied reader writes, acquired overlapping measurements,
  edited calibration (5 → 7), recorded both values and independently
  reconstructed them from MDF. Remote deployment changed its separate
  native domain to B/4 (128), then restored previous-good A/5 (43).
  A standalone remote CLI process was killed while recording was OPEN.
  Reconnect read a later native commit and completed the same recording.
  Network requests and SIL frame advancement share a host control owner.
  No target timing, runtime migration or production transport is claimed.
- **WP4.03, network host evidence.** Read-only UDP probes discovered
  simultaneous Virtual ECUs. Tests distinguished duplicate device
  identities, lease expiry, incompatible firmware and an obsolete HELLO
  after restart. Manual loopback connection and discovery share the
  same identity and Catalog/boot generation contract. Production service
  LAN, provisioning and broadcast discovery remain open.
- **WP1.14/1.13, partial host evidence.** The common status view separates
  the operating state and deployment domain from peer time, link,
  deployment and recording health. The connected scenario lost its peer,
  published explicit group invalidation and PARTITIONED time, rejoined
  and published a coherent group with LOCKED status. Main native
  acquisition continued. Native CAN RX drives the actual System Core
  diagnostic schema. Missing providers are invalid. Connected holdover
  and faulted-candidate recovery across this network adapter remain open.
- **WP1.09, native fixture evidence.** The quiescent host owner exports
  and restores the declared scalar C State Region via the existing
  schema-bound checkpoint store. After a new native process, the first
  task release continued from committed value 2 and emitted 3.
  Previous-good restored value 1 and emitted 2. Uncommitted staging
  and incompatible schema rejection were verified. This is a typed
  fixture region and no published ABI or target persistence changed.
- **WP4.04, preparation.** A framework-independent connection view
  refreshes against the real Engineering service. UI toolkit, docking,
  template and workspace work was not started.

Plan, policy and structured specification passed. Host CTest 20/20,
MDF/XCP 31/31 (pinned multi-ODT library), Engineering 6/6 including the
two network scenarios, Acquisition 2/2, Calibration 4/4 and App State
2/2 passed. Launch and reproduce via
[the experimental network procedure](../../engineering/network/README.md).
Next: extend authoritative runtime health and permission coverage,
qualify broader connected recovery and prepare production transport,
State Region admission and target storage. ELF target work remains
gated on approved toolchain and loader policy.

## Engineering integration and distributed runtime · 2026-12-12

Verified implementation through `c83a859`. Experimental host services remain
separate from target interfaces. R05 remains closed and Python is the default.

- **WP4.01/4.02, partial host evidence.** The local JSON-lines deployment
  CLI drives shared staging and admission, validation, activation, verification,
  rollback, recovery and status against a live prelinked owner. The scripted
  test exercised a read-only denial, resumable transfer, stale-generation
  rejection, stage and activation of A/3, B/4 readback (128), rollback to
  A/5 (43), and start-fault recovery to A/7. Management was killed with the
  native activation acknowledgement unread. A new CLI drained it using a
  nonce fence and read fresh runtime evidence before committing. A single
  local supervisor supplies the trusted profile and owner pipes; the fixture
  stages selectors for prelinked apps, not deployable target binaries.
  Production owner provisioning, credential transport and target signing
  policy remain open. See [CLI procedure](../../engineering/cli/DEPLOYMENT.md).
- **WP1.04/5.03, partial host evidence.** Engineering receives immutable
  complete groups after native acknowledgement. Two independently paced,
  overlapping subscriptions exercised queue invalidation, resnapshot, reboot,
  and explicit admission of peer generation 4. The test rejected delayed
  traffic from generation 3 without changing the new group. Both the native
  task and Engineering exercised link loss and recovery. Engineering retains
  original per-value source times and quality, peer boot/node/generation,
  source sequence and mirror commit. Native output remains local
  generation 3 while consuming remote generation 4.
- **WP3.13/1.14, partial host evidence.** Host clock tests exercise
  partition without corroboration, corroborated standby failover,
  holdover uncertainty growth, epoch/term advancement, rejoin, stale
  mapping rejection and no automatic failback. The peer workflow projects
  link loss and subsequent resnapshot into separate time/link status while
  local execution time remains monotonic. The deployment CLI separately
  projects verified deployment health and actual owner operating state.
  No hardware status is inferred. Production election, unified runtime
  status wiring, physical clock and latency qualification remain open.
- **WP2.10, blocked target artifact work.** The RK3506 commissioning
  roadmap still assigns toolchain/SDK/BSP pinning to IBN-03. No approved
  ARM compiler or authoritative relocation and FPU/ABI admission policy
  was available. The synthetic ELF envelope checks remain the existing
  offline baseline. Target execution remains gated by WP2.03/2.05/2.09.
- **WP4.03, host foundation.** Read-only Virtual ECU discovery produces
  stable device identity, separate boot identity, firmware, Catalog
  generation/hash, capabilities and endpoint. The bounded registry
  rejects stale, ambiguous and incompatible entries and validates manual
  unicast endpoints. Connection hands the expected incarnation to the
  session opener. UDP discovery and production HELLO remain open.
- **WP1.09, host foundation.** A control-owner checkpoint store admits
  exact schema digest and region size, stages outside RT execution, and
  atomically commits a bounded slot with a previous-good reference.
  Interrupted staging leaves the committed bytes intact after reopen.
  Incompatible active and staged schemas are rejected explicitly.
  Runtime capture, checkpoint cadence, migration policy and physical
  durability qualification remain open.

Plan, policy and structured specification checks passed. Host CTest 20/20,
Deployment 5/5, MDF/XCP 31/31 (pinned multi-ODT library), Engineering 4/4,
Acquisition 2/2, Calibration 4/4, App State 1/1 and ELF screening 2/2
passed. Next: attach acknowledged peer and time health to the shared
Engineering connection owner, connect checkpoints to quiescent State
Region capture, and continue IBN-03 toolchain and ELF admission readiness.

## Native recovery and platform integration · 2026-12-12

Verified implementation through `dcb0b13`. R05 remains closed and Python
remains the recorder default. The following evidence is host or offline.

- **WP1.06 / WP3.12, partial.** The HostApp records the failed hook phase.
  StaticLoader can retire a failed-start candidate at an owner-controlled
  quiescent boundary by calling shutdown before unload. Recovery is scoped
  to successful init followed by failed start. Other faults remain gated.
  The authorized deployment path admits the exact last verified manifest,
  retains IN_DOUBT until readback, and preserves previous-good history
  when reacquiring the last verified deployment under a new generation.
  The fixture disabled dispatch for failed generation 6, rejected stale
  generation-bound handles at generation 7 and independently read value
  43 from restored A/7. A failed restoration left FAULT and generation 5
  as the last verified generation with IN_DOUBT and no active publication
  from the failed app. The second scheduled app continued publishing.
- **WP1.14, partial.** The host view derives local and aggregate state
  from the actual HostApp lifecycle states and the serialized owner's
  operation. The connected fixture verified FAULT/DEGRADED after failure
  and RUNNING/RUNNING after successful recovery. It does not derive
  Time/Link/Logging/Power from those lifecycle states. Full ICD-11 state
  coverage and physical watchdog/power integration remain open.
- **WP3.12 interruption, partial.** A forked management process was
  SIGKILLed after A/3 → B/4 activation and before verification. A fresh
  management process reconciled the exact pending manifest against the
  still-running native owner, then committed B/4. Altered manifest bytes
  were refused. Separately, killing and restarting the native owner
  without an active app caused readback to fail and preserved IN_DOUBT.
  Complete host restart with an authoritative runtime record, other
  interruption barriers and physical power-cut acceptance remain open.
- **WP1.04 / WP5.03, partial.** Two generated Catalog-bound f64 inputs are
  admitted as one native mirror group, with atomic install and
  invalidation across disconnect and reboot. The native task produced
  8/16/28/36 before and after HELLO/resnapshot. Tests checked dispatch and
  source times, source sequence wrap, reset quality, publication commits,
  delayed old-boot traffic, and independent MDF readback. The standalone
  recovery suite retains sequence-gap and incompatible-generation checks.
  The native fixture still uses local generation 3. Native generation
  transition, Engineering invalidation and production time coordination
  (WP3.13) remain open.
- **WP2.10, offline structural screening.** The bounded ELF32 ARM
  relocatable envelope probe and synthetic cases check target/endianness,
  section table and data bounds, alignment, memory, and reject
  executable/program-image features. A verified ARM compiler was not
  present. Real ARM artifacts and authoritative FPU/ABI, symbol/import,
  relocation and lifecycle policy are outstanding. Actual execution is
  gated on WP2.03/2.05/2.09.
- **WP4.01, partial.** The reusable authorized Engineering session now
  delegates recovery to the same deployment service. WP4.02 scripted CLI
  and external error mapping still require a configured native owner and
  were not implemented here.

Plan, policy and structured specification checks passed. Host CTest
passed 20/20, the deployment suite 5/5, offline ELF 2/2, MDF/XCP 31/31
(using the rebuilt pinned multi-ODT library), Engineering 2/2,
Acquisition 2/2 and Calibration 3/3. Next: connect the peer group to
Engineering invalidation and generation retirement, then provision the
native owner for CLI staging/status and extend the ELF corpus with the
approved ARM toolchain and allowlists.

## Platform runtime and deployment integration · 2026-12-12

Verified code through `7c50fdb`. R05 remains closed. Python remains the
default recorder. No published ABI, target transport, or acceptance gate
changed.

- **WP3.12 / SC-B01, REG-09/10, AC-3.12-01, partial host evidence.**
  ICD-09 staging and admission now drive an allowed prelinked native
  candidate at a serialized host scheduler boundary. The connected test
  denied an unauthorized principal and ABI 1.3, rejected an interrupted
  component upload, resumed it and activated a separately compiled native
  application. Independent test readback of committed publications found
  A/generation 3/value 43 → B/4/128 → previous-good A/5/43. The test
  uses hash-verified fixture selector artifacts and prelinked descriptors.
  Physical/native file loading and production authenticity/admission
  providers remain separate.
- **WP1.06 / AC-1.06-01, partial host evidence.** The fixture clears its
  stable dispatch slot between scheduled releases, invokes existing
  stop/shutdown/unload and init/start hooks, and rebinds dispatch only for
  a successful replacement. Stale reads through prior tags are rejected.
  The second task's committed sequence advances through replacement,
  rollback, and injected start failure. Cross-thread quiescence, native
  callback retirement beyond the fixture slots, and recovery from a
  faulted application still need implementation and qualification.
- **Recovery / WP3.12; WP1.14 follow-up.** A lost verification identity
  leaves generation 3 as the last verified status after B is activated.
  A recreated management service reads IN_DOUBT, rejects different
  manifest bytes and commits generation 4 only after fresh native target
  readback. Rollback also binds the prior verified manifest bytes. An
  injected native start failure persists IN_DOUBT with generation 5 as
  the last verified generation while the unaffected application still
  publishes. This test reopens service state in-process. Management
  process-kill, boot and physical power-cut recovery have not been tested.
  The ICD-11 aggregate state machine and recovery from an unverified
  faulted candidate are still open.
- **WP4.01, partial host evidence.** Independent Engineering sessions
  can validate, activate, roll back, re-verify and query status through
  the same LocalDeployment service when configured. Closed sessions are
  refused and a new session reads the verified generation. Production
  CLI transport, stable external error encoding and native owner
  provisioning remain open under WP4.01/4.02.
- **Next slices.** Add recovery for the faulted local owner and aggregate
  ICD-11 status (WP1.06/1.14), including process-interruption evidence.
  Extend the existing single-slot peer bridge to a coherent multi-signal
  snapshot (WP1.04/3.13/5.03). Prepare an offline ARM ELF/PIC corpus and
  validator under WP2.10. This increment made no distributed-runtime or
  ELF validation changes. Live target loader execution remains gated on
  WP2.03/2.05/2.09, with ARM/AMP and physical timing still pending.

Reproduce the connected test with `ctest --test-dir build/host -R
deployment_staging --output-on-failure` after building the host targets.
Plan, policy and structured specification checks passed. Host CTest
passed 20/20, including 5/5 deployment cases. The MDF/XCP suite passed
31/31 using the rebuilt pinned multi-ODT library. Engineering (2),
Acquisition (2), and Calibration (3) regressions passed.

## R05 development closure · 2026-12-12

R05 research and experimental integration is complete. Verified implementation
baseline `9f9c6b98da9d400eb194838c27b58a784fdfefa9` is frozen. The native
recorder remains experimental and partially verified. MDF-001 through MDF-004
remain partial, production and physical qualification remain open, and Python
remains the reference and default.

The [closure record](recording-research/R05-closure.md) maps outstanding
criteria to existing package owners and proposes five next platform slices.
Historical verification below remains unchanged. Closure checks are
`python validate_plan.py`, `python ci/check_policy.py`, relative link and
work-package reference validation, and `git diff --check`.

## R05 final integration increments · 2026-12-12

Code verified through `86f3a64`. Python remains the default recorder.

- **F1, implemented and partially verified.** Opt-in Engineering
  `online_events` publishes CAL-D journal batches and the existing logging
  lifecycle events via separate NativeSegments manifests. The writer holds
  one event batch at a time. Measurement plans bind the committed event
  manifest prefix. Immutable dataset artifacts precede activation and
  independent readback resolved initial → edited → restored revisions.
  Restoration committed with no subsequent measurement publication.
  Reader probes verified open-session MDF event readback. Killing the CAL-D
  writer or blocking its manifest temp file preserved earlier segments and
  reported the session INCOMPLETE. The fresh scan excluded the orphan from
  the failed manifest publication. Only the existing lifecycle event
  producer is connected. Per-group CAL-D copies, inline control-plane
  publication cost, precise time-based boundary anchors, and the remaining
  event providers still need qualification or implementation.
- **F2, outstanding software.** Current Engineering proof remains 1,024
  channels per group. The CLI admits three additional groups and 4,099
  Acquisition Manager slots. The native Profile B route admits 1,024
  channels. The host bank and generated Catalog need real additional
  outputs and aggregate producer, buffer, and writer admission. The
  separate benchmark pump is not yet unified with Engineering.
- **F3, build and standalone regression verified.** Rebuilt the pinned
  XCPlite export from scratch, verified artifact SHA-256, located the
  older one-ODT guard, and passed all 31 MDF tests including scoped UDP
  DAQ. The combined Engineering run covered A/B, CAN-FD, Core, CAL-D,
  D3/D4 and authorized edit/restoration. Concurrent DAQ in that same run,
  remaining diagnostics and validity cases are outstanding.
- **F4, outstanding software.** Shared manifest recovery was exercised.
  Hybrid retention, trigger pinning, safe deletion and exhaustion behavior
  remain unimplemented in the common Engineering coordinator.
- **F5, outstanding combined qualification.** MDF-001 and MDF-002 still
  require the full combined sustained runs and resource instrumentation.
  MDF-003 has mixed functional host evidence and still needs simultaneous
  XCP. MDF-004 has online and interruption evidence with trigger/retention
  pending. None of MDF-001 through MDF-004 is closed.

Plan validator, structured specification/LP64 checks, 20 host CTests,
31 MDF/XCP tests, 2 Engineering, 2 Acquisition and 3 Calibration tests
passed. Hardware-dependent gates include ARM/AMP, physical 500 µs timing,
backup energy and SSD power-loss durability. The outstanding software and
target qualification gates preclude a default-recorder approval request.

## R05 continuous raw CAN and interruption recovery · 2026-12-12

Verified implementation through `4d45631`. The Engineering host now admits
independent raw CAN rotation via `can_segment_rows`. The session owns the CAN
route; group teardown leaves it active. The pinned mdflib MLSD writer reuses
its bounded record-block path for each segment. NativeSegments verifies and
publishes the finished MDF and context plan via the existing manifest protocol.
The CAN FIFO and physical RT/IPC contracts are unchanged.

- The connected Engineering run committed three CAN segments with zero losses.
  Independent readback verified a 64-byte CAN-FD payload and CAN ID while the
  session was still open. Three measurement groups, Core, D3/D4 and CAL-D
  shared the session. A separate raw CAN regression verified six frames on
  four logical buses, including payload lengths, metadata and source fields.
- SIGKILL of the CAN writer preserved two verified segments. The next frame
  produced one terminal loss, recording status became INCOMPLETE, and the
  remaining measurement group completed. Preventing the next manifest temp
  file from opening left two verified segments and one orphan. A fresh scan
  excluded the orphan. These are host tests.
- Plan validator, structured specification and LP64 checks, 20 host CTests,
  Engineering (2), Acquisition (2) and Calibration (3) passed. All 31 MDF
  tests passed with `/tmp/vclp-distributed-xcp-build/libxcplite.so`, including
  UDP DAQ. The cached scoped-repro and blockers-final shared libraries
  rejected ODT allocation in that test; use the tested distributed build.
  CAN normal, SIGKILL and manifest-failure output is in
  `recording-research/R05-continuous-can-linux.json`.

Software completion assessment:

- MDF-001 partial: Engineering remains verified at 1,024 selections per
  group. The earlier 32,768 user-only result does not cover combined load.
  The native host bank, generated fixtures, group admission and writer
  resource plan still need a common aggregate capacity configuration.
- MDF-002 partial: the combined 60-second run with 122,880,000 user
  observations and independent CAN and mandatory reserves is outstanding.
  The benchmark pump still has a separate transport path.
- MDF-003 partial: combined Engineering readback now covers online CAN and
  D3/D4. Concurrent network DAQ, custom and failed-release diagnostics,
  overlapping calibration revisions and complete periodic validity cases
  remain outstanding. CAL-D and System Core lifecycle event MDF still
  finalize at stop. System Core periodic segments already publish online.
- MDF-004 partial: CAN writer interruption, manifest failure and restart
  scanning evidence added. Hybrid retention, trigger pinning and storage
  exhaustion across all streams remain outstanding.
- Sustained resource profiling is pending on the common Engineering path.
  Target-only work includes ARM/AMP, physical CAN timing, backup-energy and
  SSD power-loss qualification. Python remains the default.

## R05 bounded wide Engineering recording · 2026-12-12

Tested code through `7632117`. The Engineering recorder now has a
Linux host SPSC block pool using the same acquire/release slot ownership
pattern as the R04 probe. One preallocated slot holds a complete record.
The native producer publishes the slot and never waits on the FIFO or
writer. The drain worker owns partial writes and reclaims slots only
after the last byte transfers. The existing per-group FIFO carries
only sequential MDF row bytes. No native pointer crosses processes,
and the deployed SDK, IPC and wire formats are unchanged.

- The actual Catalog/Acquisition Manager path verified 256 Profile B
  channels (4,864 values) and 1,024 channels in both Profile A and
  Profile B (19,456 values each). All 19 releases per profile were
  read back with commit, release, revision, quality and source time.
  The four-slot pools reused slots across wraps. Invalid depth 65
  was rejected. The narrow FIFO-only path remains available.
- For 1,024 Profile B channels each row was 55,311 B. A four-slot
  pool used 221,244 payload B and reached one occupied slot during
  the paced screening. Profile A used 6,203 B per row. The 1,024
  Profile B case produced a 3,556,693 B file. The producer copies
  one row into its pool slot; the worker feeds the existing pipe.
  The producer path has no per-row allocation by design.
  Aggregate allocator, CPU/RSS and copy profiling are outstanding.
- A two-slot stalled-writer run preserved the first two rows and
  explicitly counted 17 drops. Killing the writer after a partial
  transfer counted all 19 records lost. Both runs reported INCOMPLETE
  and published no measurement manifest. Stop performs bounded
  draining on the control strand, not in the native producer.
- D3/D4 now optionally rotate independently through the shared
  NativeSegments coordinator. Their per-segment plans bind native
  context and revision information. A connected Engineering run
  read a previously committed D4 segment before stop and verified
  both segments across a structured calibration edit. The same run
  included three A/B measurement groups, CAN-FD, Core and CAL-D.
  This test used no concurrent network XCP DAQ. Raw CAN and CAL-D
  event MDF still finalize at stop. Custom reports, failed-release
  diagnostics, retention and D3/D4 crash-fault qualification remain
  open.

MDF-001 remains partial: the prior user-only capacity run remains
evidence, while 32,768 channels in the Engineering path require
admission across bounded groups and shared writer scaling. MDF-002
now has wide Engineering functional evidence; the combined 2 kHz
stress profile was not run. MDF-003 adds widened A/B and actual
online D3/D4 reading; concurrent network DAQ is outstanding.
MDF-004 adds writer-interruption loss accounting with no corrupt
manifest publication. Hybrid retention and physical power-off
qualification remain open. The R04 load fixture still uses its
own benchmark pump, so full integration onto one shared transport
is outstanding. No ARM/AMP, WCET or physical SSD result claimed.
Python remains the default.

Plan validator, structured specification checks, 20 host CTests,
31 MDF/XCP tests and 2 Engineering, 2 Acquisition, 3 Calibration
tests passed. The wide, combined and diagnostic runs are recorded
in `recording-research/R05-block-transport-linux.json`.

## R05 multi-group native acquisition and lookup diagnostics · 2026-12-12

Tested code through `61dd3de`. The Engineering host now admits
one primary and up to three additional measurement groups. Native
groups share the actual commit observers and Acquisition Manager,
while each has its own Catalog selection, lease, profile, period,
phase, native FIFO, writer, rotation and accounting. Group zero
owns mandatory streams. Python remains the default.

- **Connected multi-group evidence:** One session concurrently ran
  a release-driven Profile A group and 100 Hz and 25 Hz Profile B
  groups with overlapping selections from two task origins. The
  100 Hz group stopped independently after five rows; the 25 Hz
  group continued to its third row. Independent readback verified
  source times, commits, held state, and the 5→7 change after an
  authorized map edit. The same run admitted CAN-FD, Core V1 and
  both native lookup streams. Concurrent network DAQ was outside
  this combined run.
- **Scalable host admission:** The real Virtual ECU Catalog now has
  65 committed outputs, including 64 primary-task outputs and the
  slower origin. One 64-channel group recorded 19 releases and
  all 1,216 values were independently checked. The display lost
  three queued measurements and recording lost none. The MDF was
  221,941 B. The local host profile admits bounded group count,
  per-group channel count, configurable FIFO size and atomic row
  width. It retains the existing writer block size. The 256 and
  1,024 options need a larger atomic transport/admitted block-queue
  design, especially for the exact Profile B layout. No new
  32,768-channel or 2.048M sustained qualification was run.
- **Native D3/D4:** Source-event-only lookup records are captured
  from successful native commit callbacks, with separate 4 KiB
  FIFOs. D3 holds input/output, lookup identity and revision. D4
  adds interpolation weights and bounds. Each records commit,
  release, dispatch time and outcome, with fixed boot/task context
  carried in the manifest-bound plan. Disabled streams produced no
  recording artifact. D3-only and D4-only admission were exercised.
  A delayed D4 writer retained 29 of 90 records and explicitly
  lost 61, while all 90 user measurements and all five mandatory
  CAL-D events were retained. Standalone diagnostic MDF files
  finalize at stop. Custom app reports, failed-release capture,
  overlapping revisions and simultaneous independent XCP remain
  unverified. Diagnostic loss is scoped to the optional stream.
- **Timing and resources:** Session close reports maximum dispatch
  lateness against the latest eligible periodic slot. Logical
  acquisition and bounded FIFO widths were exercised; no new
  allocation, throughput, copy or component CPU/RSS profile ran.
  Prior idle Core evidence remains valid. No new physical or
  target ARM/AMP, WCET, CAN or storage qualification was performed.
- **Open semantics:** General stale/fallback handling and actual
  boot/epoch transitions, online rotation of raw/diagnostic events,
  trigger retention and all 60-second physical guarantees remain
  outstanding. MDF-001 and MDF-002 retain partial prior user-only
  evidence. MDF-003 adds real combined multi-group and D3/D4 host
  readback; MDF-004 retains prior partial recovery evidence.
  Python default switching remains separately approval-gated.

Plan validator, structured specification checks, 20 host CTests,
31 MDF/XCP tests and 2 Engineering, 2 Acquisition, 3 Calibration
tests passed. New runs and commands are in
`recording-research/R05-multi-group-linux.json`.

## R05 independent acquisition and idle Core scheduling · 2026-12-12

Tested code through `a7b2d76`. The Engineering CLI now offers an
opt-in periodic Profile B schedule with phase, plus a Linux host
monotonic mode. Timing and existing command dispatch run on the same
Engineering owner strand. Native sampling takes the last real
committed snapshot and writes through the existing bounded FIFO. The
existing Profile A release-triggered behavior, default Python
recorder and pinned MDF/CAN writer are unchanged.

- **Scheduling evidence:** SIL commands advance the logical clock
  explicitly, with a zero advance available to perform acquisition
  after the producer at the same timestamp. The monotonic host loop
  processes ready commands, then runs the due acquisition; the MDF
  captures host dispatch time. The capture-plan phase and interval,
  last scheduled slot, last capture attempt, skipped periods and
  unavailable baseline counters are available. The approved B row
  format is unchanged. Individual scheduled timestamps are not
  serialized alongside every row. If intervals are missed, the
  scheduler attempts only the latest due acquisition; no backfill.
- **Independent reconstruction:** A deterministic 25 Hz publisher
  at 100 Hz recording produced 16 rows from four commits, with 12
  held rows. A 100 Hz publisher at 25 Hz recording selected four of
  16 commits. In the idle-input monotonic session, native recording
  continued for the held publication while no commands or frames
  arrived. The test verified that the original commit and source
  timestamp were preserved. One SIL jump reported two missed
  opportunities without inventing measurement rows.
- **Core autonomy:** The same host owner clock issues the due 1 Hz
  sample without a frame. A monotonic idle-input test verified two
  Core rows. A deterministic SIL session with zero task releases
  reconstructed 66 rows through two segments, including a deliberate
  two-interval gap. Existing coverage of six authoritative providers
  and all 76 channel definitions is unchanged. No new event producers.
- **Still open:** The Engineering host still admits one active group
  of up to 12 selected channels. Independent multi-group scheduling
  and the 64/256/1024-channel admission profiles require separate
  native endpoints and session-scoped planning. Never-received
  measurements are counted as unavailable rather than encoded as
  valid samples. Generalized stale/fallback and context rollover,
  native D3/D4, continuous CAN/event rotation, trigger and retention,
  resource measurement and target verification remain open.

MDF-001 and MDF-002 retain partial prior user-only evidence. MDF-003
adds deterministic independent periodic Profile B evidence,
while the combined CAN/calibration regression passed. MDF-004 keeps
prior partial recovery evidence. No combined sustained benchmark
or physical qualification was claimed. Python remains the default.

Plan validator, structured spec check, 20 host CTests, 31 MDF/XCP
checks and 2 Engineering, 2 Acquisition, 3 Calibration regressions
passed. New evidence is in `recording-research/R05-independent-clock-linux.json`.
Next split recording admission into per-group bounded native endpoints
and connect the native D3/D4 subscription transport.

## R05 generalized native Engineering recording · 2026-12-12

Tested code through `1175a05`. The Engineering CLI accepts an
ordered, unique selection from the loggable committed outputs in the
generated Virtual ECU Catalog and binding artifact. The existing
Acquisition Manager admits each selected route under one lease.
The Linux host profile admits up to 12 of 13 available signals per
group and a 4–64 KiB FIFO, subject to OS admission. Recording
measurement rows are assembled natively. Python remains the default.

- **Actual A/B acquisition.** The existing native app now commits
  genuine typed outputs for all 12 supported scalar types. An independently
  invoked Task10 publishes a second-origin UInt32 value on every second
  successful primary release using its own bindings, ring, receiver and
  commit sequence. The SIL scheduler dispatches both on one host strand.
  Profile B snapshots preserve original timestamps, commit/release,
  quality, context and revision references. Held samples retain the
  previous publication identity. Profile A requires a single Catalog
  owner and checks original source, release, commit, common timestamps
  and revision equality before sharing metadata.
- **Independent reconstruction.** The connected CLI tests checked all
  228 mixed-width values in both Profile A and Profile B, then 57
  values across three signals and two origins in Profile B, including
  held value semantics. Duplicate and cross-origin Profile A selections
  were rejected. In each test the independent display dropped three
  values and recording reported no loss. The two 12-channel files used
  12,569 B (A) and 42,029 B (B) for the same 19 releases. This is a
  short functional profile, not a sustained architecture budget.
- **Combined functional subset.** The actual Engineering CLI selected
  Float64 and UInt32 from both tasks, captured six classic/CAN-FD
  frames across four buses, Core V1 and existing calibration events,
  and independently reconstructed the 5→7 structured calibration
  change and the held secondary signal. The separate CAN stall still
  reported loss and incomplete status. Multi-profile simultaneous
  subscriptions, D3/D4 and concurrent read-only DAQ remain open.
- **Remaining acquisition gates.** Recording cadence is admitted per
  session group and sampled on native release opportunities. Per-source
  independent recording schedules, acquisition through idle logical
  time, loss/stale/fallback policy, invalid sample materialization,
  context transitions, overlapping-calibration releases and exact CAL-D
  segment-boundary anchors are outstanding. Host epoch changes fail
  closed. No target transport or SDK ABI changes.
- **Mandatory and hardware gates.** Provider and event coverage is
  unchanged from the prior increment. Autonomous Core sampling,
  native D3/D4 records, continuous CAN/event rotation, trigger and
  retention remain open. No new resource profiling or physical
  qualification. MDF-001 and MDF-002 keep prior partial user-only
  evidence; MDF-003 adds actual engineering A/B and mixed-origin
  functional verification; MDF-004 keeps prior partial online/recovery
  evidence. No combined sustained benchmark was run.

Plan validator, structured specification checks, 20 host CTests, 31
MDF/XCP checks, 2 Engineering, 2 Acquisition, 3 Calibration tests,
and the connected Catalog/mixed CAN checks passed. See
`recording-research/R05-engineering-binding-linux.json`.
Next connect an independently paced sampling path and bounded native
D3/D4 transport. Default-switch approval remains separate.

## R05 continued System Core recording and combined qualification · 2026-12-12

The Linux Engineering backend now streams periodic System Core rows
through a bounded nonblocking pipe to the pinned native MDF sink.
Each 60-row segment is indexed after native finalization; the final
session plan binds all segment hashes. A full window no longer ends
recording. Due sampling runs on frame commands in the Virtual ECU
logical clock and does not synthesize missing intervals. The separate
critical logger stream records the actual IDLE → RECORDING and RECORDING
→ FINALIZING transitions. It uses two independent reserved records.
Python remains the production default.

- **Repeated Core evidence:** 65 scheduled 1 Hz logical-time rows
  reconstructed from two MDF files across all 76 channels, with zero
  recorder losses. Source timestamps, CAN counts, quality, ordered
  committed measurement byte counts, both logging event payloads, and
  the event sequences and session/boot identity passed readback.
  Six authoritative providers are available in this profile. The other
  70 channels are explicitly invalid. The machine-readable
  `R05-core-coverage.json` inventories all 76 channels and all 19 events.
  Codes 13, 16 and 18 have partial linked host evidence. Remaining event
  producers, host-to-target provider work and independent clock
  qualification remain open.
- **Combined functional subset:** One actual Engineering session
  verified six raw CAN frames across four buses, Core V1 and scalar
  values 5 and 7 before/after an authorized map-cell edit with exact
  revision references and five CAL-D records. The stalled raw writer
  regression retained 35 of 122 CAN frames and reported 87 explicit
  terminal losses while both user values were admitted. Engineering
  rotation and slow-display/calibration regressions passed separately.
- **Remaining integration:** Engineering still admits one committed
  Float64 output. Generalized A/B selection, multiple origins in that
  backend, native D3/D4 and concurrent read-only DAQ remain open.
  Core rotates, user segments retain their existing rotation, and raw CAN,
  lifecycle and CAL-D event MDF files still finalize at stop. Trigger
  retention and power-off windows were not implemented in this increment.
- **Criterion state:** MDF-001 and MDF-002 retain partial prior user-only
  evidence. The new combined run is a short functional subset of
  MDF-003; no sustained combined profile was run. MDF-004 retains
  prior recovery evidence and adds verified Core indexing under normal
  rotation; new per-stream failure/restart qualification is incomplete.
- **Resources:** The Core path buffers one packed sampling row per
  attempt with a bounded OS pipe, native block and 60-row file rotation.
  Two independent logging events are admitted. No new allocation,
  copied bytes, per-component CPU/RSS or target latency measurements.
  No ARM/AMP, physical CAN, WCET or SSD result is claimed.

Plan validator, structured specification check, 20 host CTests, 31
MDF/XCP checks, 2 Engineering, 2 Acquisition and 3 Calibration tests
passed. New/repeated connected commands are captured in
`recording-research/R05-generalized-linux.json`. Next extend native
Catalog binding through multiple actual committed outputs and connect
D3/D4 via a standalone bounded diagnostics transport. Default switch
still requires explicit approval.

## R05 bounded CAN and System Core recording · 2026-12-12

Tested code through `2a055db`. Python remains the default.

- The Engineering-selected Virtual ECU native recorder can now opt into
  an independent raw CAN FIFO and writer. Its native ingress captures a
  fixed 117-byte record with one nonblocking write. The writer uses the
  pinned mdflib MLSD group configuration and ToRaw encoding and the
  bounded adapter with a validated one-byte record ID. It starts no
  mdflib Sample Queue. Fixed-Length remains disabled.
- The combined CLI test independently reconstructed six CAN frames on
  four logical buses, including payload lengths 0, 8 and 64 (encoded
  DLC 0, 8 and 15). It checked payload, identifier, FD/IDE/BRS/ESI,
  direction, bus, source/receive timestamps, sequence, epoch, boot and
  quality. A two-second CAN writer stall retained 35 of 122 frames and
  reported 87 terminal losses. Both user measurements were admitted;
  the recording was INCOMPLETE. The bounded path emits LostBefore on
  the next admitted frame; the test exercised terminal loss.
- The native session writes all 76 approved periodic System Core
  channels to a manifest-bound MDF artifact. The test verified one
  sample on the Virtual ECU control clock. Four native CAN RX counters
  and the recorder's rejected-measurement counter are authoritative.
  The other 71 channels retain UUID/unit/type metadata in the plan and
  were verified with invalid quality. Control-plane sampling is gated by
  the existing virtual clock at 1 Hz with a 60-row reservation. Actual
  repeated one-second pacing, other providers and the complete 19-event
  coverage have not been verified. Existing native calibration events
  remain independent; their rotation and overload workflow passed.
- Raw producer FIFO: 4,096 B; one admitted frame transfers 117 B. The
  writer packs 124-byte records using a fixed 256-record block
  (31,744 B), and reuses the bounded payload and record buffers.
  These sizes do not report measured allocator counts, complete copy
  traffic, peak CPU/RSS, or target execution time.

MDF-001 remains partial (prior user capacity test plus a functional
Core sample, separate workloads). MDF-002 remains partial (prior
user-only sustained run and the new bounded CAN functional test).
MDF-003 adds native CAN + user data + Core + existing CAL-D audit
output in the actual Engineering session. Generalized selections,
D3/D4 and concurrent network DAQ remain open. MDF-004 retains the
existing rotating recovery tests; the new CAN/Core artifacts are
finalized at stop. Retention and trigger integration remain open.

Executed `python validate_plan.py`, structured calibration specification
checks, 20 host CTests, 31 MDF/XCP tests and 2 Engineering, 2 Acquisition,
3 Calibration unit tests, plus native CAN/Core, Engineering native and
rotation checks. See `recording-research/R05-mandatory-linux.json`.

Next add authoritative providers and periodic combined functional
evidence, then integrate generalized Engineering selection and native
D3/D4. No sustained combined test, target ARM/AMP/WCET or physical CAN/SSD
qualification was claimed. Default switch remains separately gated.

## R05 shared publication and mandatory calibration MDF · 2026-12-11

Tested code through `bc9d185`. The Engineering and multi-origin load
paths now share `NativeSegments`, the atomic manifest writer, artifact
integrity validation and the pinned bounded mdflib adapter. The
Engineering writer and independently driven Profile B qualification also
share the native Profile B executable. Separate source adapters and
separate A/B assembly remain. Python remains the default.

- **Engineering online rotation:** Optional `segment_rows` sets the
  admitted row window independently of the block size. The native writer
  finalizes and syncs each file before its atomic ready rename. The
  Engineering owner publishes ready files on frame/status handling or
  drain. An immutable calibration context snapshot is synced and
  checksummed per segment before manifest publication. A direct CLI
  workflow reconstructed three files and read the first while recording
  was open. Corrupting the second segment's plan excluded only that file.
- **Calibration MDF:** A separately reserved control-plane batch writes
  standard named `System.Event.RecordV1` byte-array and exact integer
  `CaptureNs` channels in `calibration-events.mf4`. Its checksum is
  bound in the final session plan. The native writer uses bounded blocks.
  The artifact retains the authoritative initial/activation checkpoints
  and audit records. An independent reader matched full event bytes and
  timestamps. The rotation test reconstructed values 5, 5, 7, 7, 5
  through a structured edit and an authorized restoration of the
  original dataset, using the release-specific references in each MDF.
  The restoration is a new transaction restoring previous values.
  It is not a test of distributed rollback or overlapping releases.
- **Failure and reservations:** With the user FIFO stalled, 185 of 240
  measurements were lost, while all five calibration events were
  readable from the independent mandatory MDF. With a one-event
  reservation, admission of an additional activation explicitly failed,
  the initial revision remained active and the session was INCOMPLETE.
  A deliberately failed mandatory writer did not invalidate a previously
  committed measurement segment and produced an INCOMPLETE session.
  Multi-origin fixture SIGKILL and orphan recovery also passed again
  through the shared coordinator.
- **Remaining CAL-D / C and A/B integration:** Only one Float64 source
  is admitted by Engineering. Segment plans capture the committed
  revision dictionary and checkpoint history available at publication.
  Trigger pinning, retention, precise boundary anchors, calibration
  changes across overlapping releases, D3/D4 and custom observations,
  and concurrent DAQ comparison remain open. System Core V1 and bounded
  Capture CAN are not connected. The isolated pinned MLSD 0/8/64-byte
  interoperability probe passed. Fixed-Length remains disabled.
- **Capacity and resources:** No repeated sustained benchmark. The current
  Engineering measurement record/FIFO remain 74 B/4 KiB. Calibration
  records occupy 160 B per packed row before MDF overhead and admission
  is at most 256 records, separately from user data. No new allocation,
  copy, component RSS/CPU or scheduler-latency measurement was made.

MDF-001 remains partial (prior user-only 32,768-channel evidence).
MDF-002 remains partial (prior user-only 2.048M stimulus without mandatory
streams); both combined sustained workloads remain outstanding. MDF-003
adds native calibration event byte/time verification, restoration and
online independent reading. It still lacks the integrated
mixed-type/rate, CAN and mandatory system profile. MDF-004 adds
Engineering online rotation, segment plan integrity and mandatory
writer-failure recovery. The prior fixture SIGKILL and orphan evidence
remains applicable to the shared coordinator. Retention and target
storage durability are still open.

Executed the plan validator, structured spec check, 20 host CTests,
31 MDF/XCP tests and 2 Engineering, 2 Acquisition, 3 Calibration tests.
The isolated mixed-scalar and live held-value B regressions passed.
See `recording-research/R05-consolidation-linux.json` for evidence.
Next connect an independently admitted bounded Profile C CAN writer
and authoritative Core V1 producers, then extend the actual Engineering
Catalog selection beyond the current scalar route. ARM/AMP, WCET,
physical CAN/SSD and separate default-switch approval remain open.

## R05 native Engineering service integration · 2026-12-11

Code through `9adebc6`. The Virtual ECU Engineering CLI now offers an
authorized opt-in native backend through the existing Acquisition Manager
lease and Catalog. The admitted profile is the actual committed Float64
output `Signal.Value1`. The native Store receiver packs the approved
74-byte Profile B record into a 4 KiB nonblocking FIFO. The pinned mdflib
sink drains it in a separate process. Python configures the session and
handles CAL-D control artifacts and the independent engineering display.
It does not pack or serialize the recorder's measurement rows. The
production default remains Python.

- **R05.3 / live Profile B partial.** Start, status, stop, drain, interval
  gating, lease expiry and renewal were exercised through the actual CLI.
  The native endpoint checks source incarnation. Session admission is
  invalidated through the existing lease/incarnation APIs. No live boot
  replacement scenario was run in this increment. End-to-end, 25 of 25
  values survived while the display queue dropped eight. A separate
  interval test retained three of six commits. Arbitrary Catalog
  selection, multiple origins from this CLI, and held/stale/fallback and
  mixed-width behavior in the Engineering backend remain open.
- **Mandatory calibration sidecar partial.** The immutable file artifacts
  are stored and synced before publishing revision references. The
  committed manifest binds the Catalog/context/revision/event sidecar.
  Independent readback recovered the change from 5 to 7, verified both
  release revision references and rejected a corrupted dataset artifact.
  A completed run recorded both checkpoints even though no measurement
  followed activation. A separate 240-frame stall admitted 55 values
  and reported 185 lost, with INCOMPLETE status. Its five CAL-D control
  records still persisted through the independent event reservation.
  This covers single-segment native scalar reconstruction and typed
  sidecar history. Native MDF event channels, rollback, overlapping
  releases, D3/D4 recording and comparison with concurrent XCP are open.
- **MDF-001 partial prior evidence.** The 32,768-channel, 60-release
  user-only profile was already reconstructed. Mandatory System Core V1
  remains unconnected. The 25-value fixture is not capacity evidence.
- **MDF-002 partial prior evidence.** The 122,880,000-value user-only
  host result is unchanged. No combined sustained run was attempted.
  Bounded native CAN Capture is still open. The isolated pinned MLSD
  four-bus 0/8/64-byte interoperability regression passed again.
  Fixed-Length stays disabled.
- **MDF-003 partial.** Native Engineering measurement and artifact-bound
  history passed. Full mixed types and rates, native CAN and mandatory
  events as combined streams are outstanding. The existing two-source
  native sample-and-hold regression passed.
- **MDF-004 partial prior evidence.** Online publication and interruption
  recovery remain covered in the rotating fixture. The Engineering
  backend commits one segment at stop. Retention, trigger pinning and
  concurrent download under combined load remain open.

Transport instrumentation is limited to 74 bytes per admitted user
value, a 4 KiB FIFO and loss/occupancy counters. Allocation, copy,
processor and RSS profiling for the new backend remain outstanding.
ARM/AMP, physical CAN, WCET and SSD durability are outside this host
evidence. Changing the default still requires explicit approval.

Executed the plan validator, Structured Calibration specification check,
20 host CTests, 31 MDF/XCP tests and 2 Engineering, 2 Acquisition and 3
Calibration unit tests. The connected workflow is reproducible with
`ci/check_r05_engineering_native.py`. Machine data is in
`recording-research/R05-engineering-linux.json`.

## R05 online publication and sparse channel capacity · 2026-12-11

Code through `2279e82`. The open host backend is experimental. The existing
Engineering CLI and production recorder still use Python.

- **R05.3 / MDF-004 partial.** Two rotating native origins publish completed
  segments while later releases continue. A writer only exposes its ready
  name after file finalization, fsync and close. A single coordinator
  hashes the file, syncs it, renames it and publishes the manifest
  atomically using the existing commit helper. The manifest binds an
  immutable capture-plan hash. The plan describes the admitted fixed
  contexts and exact task/release ranges. The inspector verifies a single
  manifest snapshot and treats open, orphaned or checksum-unverified files
  as outside the verified prefix for their respective origins.
- **Recovery evidence.** An independent reader opened both committed origin
  files before the recorder stopped. After a process-group SIGKILL, both
  files remained verified and the scanner reported INCOMPLETE with the
  remaining ranges. A separate injected failure after the next file rename
  and before manifest publication left the two prior files verified and
  the new file orphaned. The scanner did not promote the orphan. Neither
  test establishes physical power-loss durability. Retention and
  pre-/post-trigger pinning remain open.
- **MDF-001 user-channel subset passed on tmpfs.** One admitted native
  task published 32,768 UInt32 channels at 1 Hz for 60 scheduled releases
  through Signal Store and a four-slot Capture queue. All 1,966,080 user
  values and their time, source sequence, release, commit, quality and
  local-state fields were independently verified. Capture reported no
  drops, queue high-water one. The run did not carry the mandatory streams
  required to close MDF-001. The fixture has a fixed channel map rather
  than live Catalog-driven selection.
- **Wide profile resource evidence.** Runtime setup took 3.20 ms. The
  60-s profile used 4.31 aggregate child CPU-s and 110,612 KiB maximum
  child RSS, including startup. Its MDF file was 31,986,800 B, or 16.27
  B/user value. End-to-end through manifest commit took 59.083 s from
  launch (first release at zero, final release at 59 s). Independent
  reader initialization and total readback took 1.48 and 2.65 s.
  A two-release screening run measured 389 ms for native channel/group
  definition and opening, and 1.81 ms for writer finalization. It used
  20,580,056 B. The difference between the two files is exactly 58
  records of 196,668 B. At these measured sizes, rotating this 60-release
  workload at 5, 10 or 30 s would use about 254.0, 132.9 or 52.2 MB
  respectively, versus 32.0 MB with one file. These are size estimates,
  not measured rotation timings for the wide profile.
- **Open integration.** The Engineering runtime exports the recorded
  native observation to the Python Acquisition Manager and supplies
  calibration events and revisions to the Python writer. The experimental
  native A sink currently admits fixed revision-free contexts. There is
  no native subscription handoff from that runtime with authorized
  selection, CAL-D revisions and mandatory reserves. Native CLI backend
  selection, lease management, Profile C bounded Capture, System Core,
  CAL-D, generalized live Profile B and combined-load evidence remain
  open. Prior MLSD compatibility evidence still applies, as does the
  Fixed-Length disablement. No new ARM/AMP, WCET or physical SSD result.

Reproduce with the commands in `services/mdf/native/README.md`. Machine
evidence is in `recording-research/R05-completeness-linux.json`. Next
extend the actual Engineering runtime with native subscription admission
and a CAL-D capable mandatory event path, then run combined system
acceptance. The default switch remains subject to separate approval.

## R05 multi-origin live recording · 2026-12-11

Code through `a7c5280`. The opt-in Linux host recorder gives each selected
origin a dedicated Capture queue, drain worker, pipe and MDF writer.
The pinned mdflib version and production Python default are unchanged.

- **R05.1 / R05.3 partial.** Two real native tasks recorded 512 independent
  channels each during both 2 kHz screening and sustained runs. The
  independent reader reconstructed all named values, exact integer times,
  commit/release/source sequences and quality. Fixed origin contexts were
  verified by the writers and bound to the task files in the sidecar.
  Producer-sampled queue high-water marks for the 60 s profile were 133
  and 134 of 512 slots. A forced stall filled only the affected task's
  eight-slot queue, recorded 38 terminal losses and left the session
  INCOMPLETE. The healthy pending file still contained every expected value.
- **R05.2 partial.** The native Profile B qualifier consumes real Capture
  commits from independently paced origins at 100 and 25 Hz. It materializes
  a 100 Hz periodic pair with 250 fresh and 150 held values, preserving
  the held values' original source times, source/commit/release sequences
  and local held flag. All 24 MDF channels were checked. Its 200 two-scalar
  records occupy 124 B/record and the entire file is 30,240 B (75.6
  B/value). The existing isolated test covers all twelve scalar types.
  Dynamic Catalog selections, mixed widths on the live path,
  stale/invalid/fallback behavior and context/revision transitions remain open.
- **R05.4 partial interoperability evidence.** The isolated pinned MLSD
  probe independently verifies standard CAN/CAN-FD bus fields and exact
  0/8/64-byte payloads on four logical buses, including EDL, BRS, ESI, IDE
  and direction. asammdf applies DataLength conversion, and mdfreader
  exposes the shared raw DLC code through DataLength. This uses the stock
  library test path. Native bounded Capture CAN, source clock provenance,
  Core V1 reservations and mandatory events are open. Fixed-Length stays
  disabled.
- **Rotation partial.** Native writers finalize and reopen files at
  complete release boundaries while Capture continues. Windows of 2, 5,
  10 and 30 s, including short terminal windows, passed independent
  reconstruction. Manifests use the existing file/directory sync and
  commit path at session drain. Online manifest publication, recovery
  after process interruption, retention/pinning and calibration anchors
  remain open.
- **Acquisition Manager and calibration open.** The alternate host fixture
  has no Engineering CLI backend selection or Acquisition Manager leases.
  Native CAL-D artifacts, activation/event history and D3/D4 remain open.

| Profile A, tmpfs | Independent values | File bytes | Writer + drain | Through segment commit |
| --- | ---: | ---: | ---: | ---: |
| 1,024 × 2 kHz × 10 s | 20,480,000 | 125,914,840 | 10.015 s | 10.092 s |
| 1,024 × 2 kHz × 60 s | 122,880,000 | 752,314,840 | 60.034 s | 60.615 s |

The 60 s nominal stimulus was 2,048,000 user values/s and the measured
publication rate was about 2,048,014/s. Native writing through final drain
achieved 2,046,856/s. Including segment commitment it achieved 2,027,209/s.
Capture rejected zero commits in both profiles. The sustained files used
6.122 B/value. Two-second vs five-second rotation on the same 10 s load
produced 128,454,200 vs 126,549,680 bytes, with no loss.

Sustained instrumentation recorded 22.30 aggregate child CPU-seconds and
110,604 KiB maximum child RSS, including startup. Live binary export moved
3,462,480,000 payload bytes before packing 751,680,000 MDF record bytes.
These are measured transfer and output sizes, not a full memory-copy count.
The producer measured 31.7/105.7/55,669.9 µs p50/p99/max elapsed per task
release including scheduler interference and Store/Capture work. It is
Linux host timing and does not qualify target WCET. Allocation counts and
per-component RSS and copy volumes remain open.

Reproduce with the commands in `services/mdf/native/README.md`. Machine
evidence is in `recording-research/R05-multi-linux.json`.

Executed `python validate_plan.py`, `python ci/check_structured_calibration_spec.py`,
`python ci/run_host.py` (20 CTests) and `python ci/run_mdf.py` (31 tests with
the scoped XCPlite library and separately built reference client).
Unittest discovery passed Engineering (2), Measurement (2) and Calibration (3).
The R05 storage-fault regression also passed.

The homogeneous user-only test leaves MDF-001 and mixed/raw/event MDF-002
and MDF-003 acceptance open. Next integrate the existing Acquisition Manager
with a native recorder control surface and extend the same live flow with
Profile C and CAL-D reservations. The 32,768-channel capacity run,
mandatory-reserve combined load, retention windows, ARM/AMP, physical CAN,
SSD durability and default-switch approval remain outstanding.

## R05 live host recording and mixed layouts · 2026-12-11

Tested code through `45184dd` on Linux x86-64. The approved pinned mdflib
candidate builds from clean stock v2.3.0 source. The Python engine remains
the production default.

- **R05.1 partial.** A native consumer uses preallocated typed Capture
  slots and a separate 64 KiB MDF assembly block. Only the consumer thread
  performs binary export. The recorder process owns the storage calls.
  A two-slot queue and a two-second writer stall completed all 204,800
  scheduled task values with 194 rejected recording commits for the selected
  task. All 194 were terminal losses, reported in durable INCOMPLETE status
  with a pending MDF and no committed manifest. File-size-limit fault
  injection also left a pending file and reported INCOMPLETE. Wall-clock
  completion and the nonwaiting submission design are host evidence only.
- **R05.2 partial.** Live Profile A admits one fixed coherent task origin.
  The Profile B compiler consumes validated Catalog handles, checks
  loggability, stale handles, duplicate selection and block capacity.
  The native B sink verified three mixed-width rows via independent MDF
  reconstruction across 134 channels, including all 12 scalar types,
  exact source and capture times above 2^53, repeated provenance,
  original releases, context and revision references, quality and local
  state. Truncated rows were rejected. Live selection, full dictionaries
  and periodic assembly from Capture are open.
- **R05.3 partial.** Opt-in finite live recording connects actual Store
  receiver commits to a bounded Capture queue and an async native writer.
  Python controls processes, segment commitment and independent readback.
  The fixture records task 9 while both task instances publish. The
  engineering service and Acquisition Manager do not control this fixture.
  Arbitrary start/stop, rotation and slow engineering session isolation
  remain open. The Python reference comparison still uses offline replay.
- **R05.4 open.** No new CAN-FD acceptance from the native path. MLSD remains
  the candidate and Fixed-Length stays disabled. The prior mdfreader warnings
  were caused by missing FH Description (XML TX) and tool_version. Both
  fields are now written, and the independent live and B reads emitted
  neither warning. Profile C, Core V1 reservations and CAN are still open.
- **Calibration open.** No native activation history, segment anchors,
  verified dataset artifacts, D3 or D4 integration was qualified.

### Connected host screening

All verified samples below came from the selected 512-channel UInt32
native task through the SPSC, Store receiver and Capture. The producer
publication count includes the concurrently executing second task.
Python shadow recording was inactive during these profiles.

| Profile | Published values | Independently verified | End to end through commit | MDF bytes |
| --- | ---: | ---: | ---: | ---: |
| 200 releases/s × 10 s | 2,048,000 | 1,024,000 | 10.008 s | 6,581,024 |
| 200 releases/s × 60 s | 12,288,000 | 6,144,000 | 60.046 s | 37,901,024 |
| 1,000 releases/s × 10 s | 10,240,000 | 5,120,000 | 10.082 s | 31,637,024 |
| 1,000 releases/s × 60 s | 61,440,000 | 30,720,000 | 60.176 s | 188,237,024 |
| 2,000 releases/s × 10 s | 20,480,000 | 10,240,000 | 10.076 s | 62,957,024 |

Zero Capture rejections in the completed profiles. The sustained 1,000 Hz
run achieved 510,505 independently verified values/s through commit and
used 9.051 child CPU-seconds. Its audited MDF payload contained 187,920,000
record bytes, with no unexplained file bytes. The instrumented
1,000 Hz screening run used 1.204 child CPU-seconds and reported 110,844
KiB maximum child RSS (includes startup, maximum across runtime and
writer rather than writer-only memory). It exported 144,270,000 bytes
of binary packet payload and packed 31,320,000 bytes of MDF records.
Producer p50/p99/max elapsed times measured 29.4/69.1/24,908 us.
The binary MDF audit accounted for every byte in the 200 Hz, 10 s file:
6,264,000 record bytes and 317,024 bytes of container overhead, or
6.427 effective B/value. Allocation counts, total copy volume and live
queue high-water marks were not measured.

### Reproducible checks and open gates

- `python validate_plan.py` and `python ci/check_structured_calibration_spec.py`
  passed. `python ci/run_host.py` passed 20 CTests.
- `python ci/run_mdf.py` with the scoped XCPlite library and independent
  XCP client passed 31 tests after the host build. Unittest discovery
  passed calibration (3), deployment (4), engineering (2) and measurement
  (2). Catalog discovery ran 17 with one skip.
- See `services/mdf/native/README.md` for the pinned build, live,
  stall, storage and Profile B commands. Captured measurements and native
  MDF block accounting are in `recording-research/R05-live-linux.json`.

Next integrate a native admitted recording subscription with Acquisition
Manager control, then run Profile B over actual periodic snapshots and
connect Profile C and calibration events with independent reserves.
Remain open for mixed-system sustained acceptance, 2,048,000 user
values/s, 32,768 acquired and recorded channels, rotation/recovery,
60-second retention windows, ARM/AMP and physical CAN/SSD qualification.
Changing the default requires separate explicit approval.

## R05 native recording qualification · 2026-12-11

Approval is recorded in `recording-research/R05-approval.md` at
`1a9ac58`. The tested implementation HEAD is
`be1fa57e54943d2402c73fcb8ad413e91c67e0dc`. Python remains the default.

- **R05.1 partial, Linux host evidence passed.** Built pinned stock mdflib
  v2.3.0 without a source patch. The small private-API adapter uses upstream
  MDF metadata and a synchronous uncompressed DT block append. Its writer
  accepts one borrowed block at a time and starts no mdflib sample queue.
  The fixture packs into one 64 KiB block. A 400,000-byte file limit forced
  an explicit INCOMPLETE result and left the pending file. The existing
  file and manifest helper publishes verified successful segments.
  Heap allocation counts, end-to-end copy volume, peak RSS and live producer
  isolation remain unmeasured.
- **R05.2 partial.** Implemented a fixed Profile A plan for two coherent
  task origins. The writer validates each commit, including shared source
  time and sequence, before packing the row. The plan retains exact integer
  times, named UInt32 values and metadata. Verified segment manifests and
  hashed context sidecars cover the initial fixed source contexts.
  Catalog-driven admission, generalized Profile A, Profiles B and C,
  calibration revisions, gap recording and context transitions remain open.
- **R05.3 partial, all 102,400 values independently checked.** Replayed one
  second of admitted native application → SPSC → Store → Capture export
  through both writers and scanned both manifests. Across 1,024 channels
  the independent reader compared values and required per-sample provenance
  in this fixture. It emitted file-header metadata parsing warnings while
  decoding all compared channels successfully. Capture reported zero rejects.
  Production Capture attachment, Acquisition Manager consumer isolation,
  and live recorder selection remain open.
- **R05.4 open.** No new native CAN evidence. The research MLSD result
  remains candidate evidence and Fixed-Length stays disabled. Native
  Core V1, CAN-FD, calibration, retention, downloads and crash recovery
  require integration. SSD power-loss durability requires target evidence.
- **R05.5 open.** Two native segments totalled 1,261,096 bytes
  (12.32 B/value), versus 11,751,328 bytes (114.76 B/value) for this same
  Python replay. Writer-plus-commit time was 23.47 ms native versus
  487.71 ms reference, excluding acquisition and independent readback.
  Capture itself paced 102,400 values over 0.990 s. These results are a
  screening comparison of a fixed UInt32 workload and two different
  metadata layouts. Sustained mixed recording, the 32,768-channel capacity
  run and the 2,048,000 values/s requirement plus reserves remain open.

Commands executed in `VCLP/`:

- `python validate_plan.py` — planning, regression references and anchors passed.
- `python ci/check_structured_calibration_spec.py` — 11 numeric specification
  vectors, 31 traceability checks and C/C++/Rust LP64 passed with the Rust toolchain.
- `python ci/run_host.py` — CTest 20/20 passed.
- `python ci/run_mdf.py` with `VCLP_SCOPED_XCPLITE` and
  `VCLP_XCP_REFERENCE_CLIENT` pointing to the existing built candidate and
  reference client — 31 tests passed.
- `sh services/mdf/native/build_shadow.sh /tmp/vclp-mdflib-r03 /tmp/vclp-mdflib-r03-build /tmp/vclp-r05-shadow`
  and `python ci/check_r05_storage_fault.py /tmp/vclp-r05-shadow` — passed.
- `python ci/run_r05_shadow.py /tmp/vclp-r05-shadow /tmp/vclp-r05-verified --hz 100 --seconds 1`
  — passed using the MDF environment. Per-segment measurements are in
  `recording-research/R05-shadow-linux.json`.

Next integrate a bounded asynchronous Capture consumer and Catalog-driven
mixed-source Profile B, then add Profile C, checkpoint reconstruction and
mixed-load fault tests. The default-switch gate remains closed pending the
functional and load evidence, ARM/AMP and physical qualification, and
separate explicit approval.

## Native recording research · 2026-12-11

Reviewed source `c800fc9`. Research source `6478181`. No runtime, SDK,
deployed transport or approved acceptance criterion changed. No R05 work
or migration was performed.

- **R01** audited the original 30 MDF segments and 80 generated reference
  layouts. The original UInt32 run used 94.842436 B/value with zero
  unexplained physical bytes. Its independently decoded record layout
  accounts for 78.25 B/value; structural bytes account for the difference.
- **R02** produced the proposed A/B/C recording schema, exact offset and
  reconstruction rules, and bandwidth/retention budgets including observed
  rotation metadata. The contract is pending approval.
- **R03** built and benchmarked pinned mdflib. The 60 s homogeneous case
  achieved 511,128 values/s including finalization and file sync. The 10 s
  2.048M offered case achieved 1,971,905 with six full channels independently
  checked and zero reported record loss. Independent readback verified all
  32,768 named scalars with two samples each in the capacity smoke. A separate
  native Rust mdfr MDF 4.30 smoke passed both readers. CAN MLSD and marker
  passed the independent check; fixed-length raw CAN requires remediation.
- **R04** exercised the preallocated native SPSC pool using 64 KiB–1 MiB
  blocks. The fast pooled 10 s case achieved 1,975,590 values/s. A stalled
  consumer saturated the pool and explicitly accounted for 12,880 dropped
  records. Control failure and abrupt native process termination left
  explicit incomplete evidence. No physical durability claim.

Plan validator and structured spec checks passed. Host **20/20** and
MDF/XCP **31/31** passed on the existing pipeline. Separate research
benchmarks, build pins and machine-readable evidence are linked in the
[consolidated report](recording-research/report.md); reproducible commands
are in the [research harness README](../../research/recording/README.md).
No full logging or target gate is accepted. For R05 request approval of
the pinned library and bounded adapter strategy, proposed metadata
contract, and shadow migration sequence with explicit qualification gates.

## Sustained performance and engineering integration · 2026-12-10

Reviewed HEAD `14e5345`; final implementation source `0b79bc5`.
No work package or target gate reached full acceptance.

- **WP3.04 / SC-D01/D02/D03 (partial host evidence).** The host writer now
  batches up to 32 adjacent scalar channels only when their complete
  dispatch timebase is identical. Their names, samples and per-channel
  metadata remain individual. The short 512-channel paired comparison
  increased from 37.4k to 78.2k values/s through finalization at 16 channels
  per group. Block append fell from 92.5 to 32.2 ms and file save from
  82.7 to 16.6 ms. These are one short pair, with identical source fixture
  and independent readback. The report separately captures grouping,
  conversion/channel construction, append, save and the residual manifest
  and synchronization cost.
- **WP5.03 / SC-E01/E03 (partial host evidence).** Two independently
  bound native task contexts run at a paced per-task frequency and each
  publish 512 fresh values per release. Each passes through SPSC,
  StoreReceiver and Capture. A bounded fixture-local binary pipe exports
  actual commits to the asynchronous MDF writer. Timings separate native
  input/application/staging, SPSC/Store/Capture, binary serialization and
  pipe, read/decode and MDF phases. Decode and writer thread times overlap.
  The independent reader compared expected values, per-task identity,
  commit sequence and quality in the load runs. A later short provenance
  check additionally verified exact source and dispatch timestamps, boot
  and generation. No change to a deployed wire or SDK contract.
- **WP3.11 / REG-01/11/12 and SC-D06/D08 (partial host evidence).** The CLI
  recorder subscribes independently, batches native commits to the actual
  asynchronous SegmentWriter and persists admitted dataset artifacts and
  activation checkpoints. A regression let the display queue overflow
  while the MDF reader recovered all 19 samples and both revisions.
  Lease renewal checks authorization and cannot revive expired sessions.
- **WP4.02 / SC-C03/C04 (partial host evidence).** The editable local client
  now starts, queries and stops recording around native measurement and
  authorized calibration. Launch instructions are in engineering/README.md.
  Remote multi-user transport, GUI, deployment upload and region workflow
  remain open.
- **WP1.05 / SC-A04/A06 (host benchmark).** Runtime-derived sequential and
  pseudorandom inputs vary across 20,000 releases on a 64×64 map. Sixteen
  results per release are individually checked and externally accumulated.
  Release p50/p95/p99 were 1,012/1,262/1,342 ns (129,053 ns max) with
  diagnostics disabled. The paired arithmetic/dispatch baseline p50 was
  30 ns. These are complete host-hook measurements, not isolated target
  instruction timings. Larger activation banks and periodic boundary waits
  were not benchmarked in this increment.
- **WP3.12 / AC-3.12-01 and SC-B01/B02.** Existing prelinked replacement
  and manifest/staging regressions passed. The manifest-driven native
  deployment adapter and previous-good reconciliation are still open.
  Peer coherence and XCP reconnect were also unchanged.

| Target and duration | Published/s on native wall clock | Logged/s through finalization | Independent values | Dropped values | MDF size |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100k, 10 s | 102,492 | 97,735 | 1,024,000 | 0 | 117,878,640 B |
| 500k, 10 s | 438,675 | 58,786 | 768,000 | 4,352,000 | 71,536,392 B |
| 100k, 60 s | 112,657 | 111,094 | 6,758,400 | 0 | 640,983,120 B |

The 60-second run wrote 30 segments, reached one queued window, consumed
34.25 Python CPU seconds with 357,660 KiB process peak RSS and wrote 10.54
MB/s including finalization. Native p99 (including export/pipe) was 21.01 ms;
this reflects host backpressure and scheduling. The 500k attempt made loss
and INCOMPLETE durable and independently read back all retained samples.
Larger 1M and 2.048M runs were not attempted after writer saturation.
The paced runs exercised 1,024 recorded channels and fresh native values.
32,768 simultaneous recording channels, mixed physical CAN/System Core/
DAQ/calibration, and periodic sampling of previous values remain open.
No physical WCET, ARM/AMP, 500 µs G2 or SSD power-loss claim.

[Detailed report](WP5.03-sustained-native-mdf-linux.json). Commands from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/check_structured_calibration_spec.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py
VCLP_SCOPED_XCPLITE=/tmp/vclp-distributed-xcp-build/libxcplite.so VCLP_XCP_REFERENCE_CLIENT=/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient /workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
VCLP_CDF_DTD=/tmp/vclp-asamint-cdf-reference/asamint/data/dtds/cdf_v2.0.0.sl.dtd /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/catalog -p test_cdf.py -q
/workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/engineering -q
python -m unittest discover -s tests/deployment -q
python -m unittest discover -s tests/calibration -q
python -m unittest discover -s tests/measurement -q
/workspace/.vclp-poc-venv/bin/python ci/run_native_fanout_mdf.py --group-channels 1 --out /tmp/vclp-sustain-compare-1
/workspace/.vclp-poc-venv/bin/python ci/run_native_fanout_mdf.py --group-channels 16 --out /tmp/vclp-sustain-compare-16
/workspace/.vclp-poc-venv/bin/python ci/run_paced_native_mdf.py --out /tmp/vclp-sustain-100k --hz 100 --seconds 10 --window-ticks 100
/workspace/.vclp-poc-venv/bin/python ci/run_paced_native_mdf.py --out /tmp/vclp-sustain-500k --hz 500 --seconds 10 --window-ticks 250 --depth 2
/workspace/.vclp-poc-venv/bin/python ci/run_paced_native_mdf.py --out /tmp/vclp-sustain-60s --hz 110 --seconds 60 --window-ticks 220 --group-channels 32 --depth 3
/workspace/.vclp-poc-venv/bin/python ci/run_paced_native_mdf.py --out /tmp/vclp-sustain-time-verify --hz 10 --seconds 1 --window-ticks 10
build/host/vclp_runtime_capture_fixture --lookup-cost
```

Plan/spec checks passed. Host 20/20, MDF/XCP 31/31, CDF 2/2,
engineering CLI 2/2, deployment 4/4, clock/calibration 3/3 and acquisition
2/2 passed. Next reduce MDF matrix-copy/channel-construction time and Python
object conversion using bounded column-oriented blocks. Repeat the 500k
profile against the same independent reader, then extend the simultaneous
channel and mixed-source profile. Integrate the durable manifest controller
with the native replacement boundary as a separate increment.

## Production integration and engineering platform · 2026-12-10

Reviewed HEAD `3cf229a`; final implementation source `3743c73`. This
status commit adds reproducible evidence. No work package reached full
acceptance.

| WPs and criteria | Newly implemented and verified on host | Remaining |
| --- | --- | --- |
| WP1.06, WP3.12 · AC-3.12-01, REG-09/10, SC-A03/A05, SC-B01/B02 | Static loader initializes generated scalar, curve and map banks before native hooks and does not consume admission on failed initialization. An incompatible separately compiled C application candidate leaves the old app running. A compatible ABI 1.2 descriptor replaces the running ABI 1.1 application at a quiescent boundary; the replacement publishes value 128 at generation 4 and retirement rejects the old generation. Previous manifest/staging regressions also pass. | Native transition test uses prelinked descriptors and admitted inputs. Verified manifest-to-native replacement, persisted previous-good rollback, native readback after partial lifecycle failure, and measurement/calibration invalidation wiring pending. |
| WP3.11 · AC-3.11-01, REG-01/11/12, SC-D06/D08 | A host owner fans out the same immutable source observation to bounded subscriber queues. Tests cover rates, slow-client loss, expiry, generation retirement and sixteen admitted consumers including a separate recorder-like subscriber. The local CLI gets signal, D3 and D4 views from one native release/export. | Production recording and Data Plane subscribe orchestration, real concurrent sessions with native mixed traffic, lease renewal, measurement reconnect and physical RT isolation pending. |
| WP4.01/WP4.02 · SC-C03/C04, SC-D07, SC-E01 | Launchable JSON-lines CLI on the existing Virtual ECU. Reads Catalog, parameter values, live signal and lookup diagnostics. Performs the existing authorized cell/activation workflow against the actual native bank. Independent subprocess regression verifies read-only denial, a cell edit changing 5 to 7, D3/D4 output and restart replay rejection. Existing connected MDF/UDP calibration exercised as regression. | Remote transport, deployment upload/status and recording control in the CLI, freeze/rollback workflow and frontend remain pending. |
| WP3.07 · SC-C01/C02 | Existing durable audit provides restart guard for transaction IDs. Completed replay is rejected; interrupted ACTIVATE remains IN_DOUBT; verified terminal outcome can be read by the authorized owner. Parent directory synced when first creating the audit. | Persistent comparison of exact request body, terminal response retry, reconciled restart, full object dependency reads, disjoint rebase and multi-cell/axis editing pending. |
| WP3.13 · SC-B04/B05 | Exact signed-ppb mapping maintains earlier conversions and rejects stale or backward replacements. Clock host tests and existing scheduled pre-arm regressions pass. | Distributed authoritative clock source/election, participant transport, timing admission and hardware qualification pending. |
| WP3.04/WP5.03 · SC-A04/A06, SC-E01/E03 | A native C app publishes 512 values per release through HostContext, StoreReceiver and Capture. The 32,768-slot Store is initialized and upper slot exercised. A short native-to-MDF path verifies 512 channels with an independent reader. A separate 64×64 lookup profile exercises clamping and interpolation with diagnostics disabled. | Connected periodic logging/subscription at 32,768 simultaneous channels, 100k–2.048M sustained values/s, multi-task rates, mixed CAN/Core/DAQ, physical CPU/WCET/power all pending. |

Other SC status carries forward from the previous entry. ILP32/ARM and full
A-series target verification remain open. No structured calibration
requirements, G2, user signal capacity or physical gates changed.

[Measured native fan-out](WP5.03-production-native-fanout-linux.json) drained
1,024,000 values over 2,000 unpaced releases without Capture rejection.
The measured short in-memory rate was 17.74M values/s (8,704 KiB peak RSS,
47.1 µs release p99 including checked drain). [Native MDF profile](WP3.04-production-native-fanout-mdf-linux.json)
wrote 10,240 values at 34.9k values/s through finalization, with no loss and
a 2,926,704-byte file. It spent 0.229 s writing/finalizing out of 0.293 s
through MDF; 0.048 s independent readback is additional. These host profiles
have one admitted task. The first synchronous run injected Store input and
drained Capture in-process. The second additionally exported/decoded native
rows and wrote one MDF segment. Neither is sustained vehicle-load evidence.

[Lookup profile](WP1.05-production-lookup-linux.json) measures a complete
host release with sixteen checked lookups in a 64×64 map. For 20,000
unpaced releases p50/p95/p99 were 290/301/301 ns (max 20,881 ns), including
dispatch and fixture validation, excluding capture/DAQ. The separate
calibration UDP regression reported one 3.113 ms command-to-confirmed
activation with an immediately available host boundary. Neither value
qualifies WCET or task-phase wait behavior.

Commands from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/check_structured_calibration_spec.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py
VCLP_SCOPED_XCPLITE=/tmp/vclp-distributed-xcp-build/libxcplite.so VCLP_XCP_REFERENCE_CLIENT=/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient /workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
VCLP_CALIBRATION_TIMING=1 VCLP_CALIBRATION_DAQ=/tmp/vclp-distributed-xcp-build/libxcplite.so /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/mdf -p test_active_calibration.py -v
VCLP_CDF_DTD=/tmp/vclp-asamint-cdf-reference/asamint/data/dtds/cdf_v2.0.0.sl.dtd /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/catalog -p test_cdf.py -q
python -m unittest discover -s tests/deployment -q
python -m unittest discover -s tests/calibration -q
python -m unittest discover -s tests/measurement -q
/workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/engineering -q
build/host/vclp_runtime_capture_fixture --fanout
build/host/vclp_runtime_capture_fixture --lookup-cost
/workspace/.vclp-poc-venv/bin/python ci/run_native_fanout_mdf.py --out /tmp/vclp-prod-fan-mdf-final
```

Plan/spec checks passed. Host 20/20, MDF/XCP 31/31, focused calibration
UDP 2/2, CDF 2/2, deployment 4/4, clock/calibration 3/3, Acquisition 2/2
and CLI 1/1 passed. Next integrate the durable manifest controller with the
native replacement boundary, admit asynchronous recording and engineering
consumers together, and profile writer grouping at higher simultaneous
channel counts before a paced mixed-system throughput run.

## Connected structured calibration · 2026-12-10

Reviewed HEAD `6833a1f`. Implementation source `d982666`; status commit adds
the evidence. The existing approved ABI and work-package graph still apply.

The Virtual ECU fixture now consumes generated scalar, curve and map binding
metadata and canonical native images. Engineering stages a cell patch through
the authorized transaction service. The adapter prepares all three bound
objects on the native inactive bank and verifies the active hash after
activation. One native release reads all objects. The independent expected
outputs 5 and 9 match live UDP DAQ and MDF, with actual map contributions 0
and 2 at X=2, Y=1 and weights 0.5/0.5. MDF reads back the lookup record, active
revision and release outcome. A signed decrement and rollback occur without
subsequent signal publication; their activation checkpoints are read back.
Identical retry reuses the same in-process transaction; stale requests and
competing prepares are rejected.

| Criteria | Evidence and status |
| --- | --- |
| SC-A01/02 | Existing Catalog and layout checks, plus generated metadata flowing into the native fixture. Full generated C/C++/Rust wrappers and admission matrix pending. |
| SC-A03 | Existing ABI host regression and C/C++/Rust LP64 check passed. ILP32 and A7 qualification pending. |
| SC-A04 | Native C curve and map endpoints/interior, extrapolation, clamp, invalid envelope, exact copy size, stale handle and budget tests passed. Complete runtime numerical matrix and singleton coverage remain pending. |
| SC-A05 | Existing lifecycle tests pass and native lookup is step-only. Structured lifecycle acceptance matrix remains pending. |
| SC-A06/07 | Host lookup/read limits and coherent fixture bank activation passed. Cyclic allocation/IPC instrumentation, host lookup timings, overlapping readers and multicore retirement pending. |
| SC-A08/09 | Physical ARM/AMP, cache and WCET tests pending. |
| SC-B01/02 | Deployment and CDF regressions passed. Structured transaction adapter prepares complete revisions and restores the original revision; full upload-to-native admission and freeze tests remain pending. |
| SC-B03 | Native active hash, competing prepare, abort, complete activation and rollback verified in the fixture; changed-boot test pending. |
| SC-B04/05 | Existing host pre-arm regression passed. Clock coordination and physical PPS/PTP evidence pending. |
| SC-C01/02/03 | Authorized single-cell add/decrement, stale-base rejection, identical retry, session ownership and audit verified. Persistent deduplication, dependency read/write sets, disjoint rebase and regional edits remain open. |
| SC-C04 | Local fixture timings captured; CLI/preview/undo/redo acceptance remains open. |
| SC-D01/02 | Independent MDF readback reconstructs rotation anchors, active revision after multiple activations, rollback without output and existing corrupt-sidecar rejection. Complete multi-group boot/epoch and crash test matrix pending. |
| SC-D03/04 | Existing MDF/System Core regressions passed. Full reserved calibration burst and physical storage qualification pending. |
| SC-D05 | Read-only loopback UDP DAQ and independent MDF/expected output parity verified. Scoped XCP regression passed; measurement writes remain disabled. |
| SC-D06/07/08 | Independently admitted host trace buffer captures actual weights, indices, values, revision and ordinal plus fixture release status. Custom malformed indices, app-reported flags and buffer overflow tested. D3 subscription rates, lifecycle/boot provenance, multi-consumer integration and loss transport remain open. |
| SC-D09 | One segment plus its referenced verified artifact reconstructs its admitted starting revision. Engineering offline presentation and equal-time/recovery matrix pending. |
| SC-E01 | Initial online-cell-edit through native lookup, UDP DAQ, Active Cell and independent MDF host slice passed. Custom algorithm integration and production deployment/transport remain open. |
| SC-E02/03/04 | Multi-layout UI, physical combined scaling and power/partition qualification pending. |

No SC criterion was promoted to fully accepted. The trace data and local
calibration adapter use the Virtual ECU fixture transport. Lookup cost,
32,768-channel capacity at the connected path, full user logging throughput,
physical 500 µs G2, ARM/AMP and SSD durability are pending.

The [12 independent host runs](WP5.03-connected-calibration-latency-linux.json)
time from engineering command through preparation, immediate admitted owner
boundary and confirmed native activation. Each runs the UDP DAQ and MDF
writer, using a 2×2 map. This profile exercises neither a paced task wait nor
target RT timing. Percentiles use nearest rank and the sample is small.

Commands from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/check_structured_calibration_spec.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py
VCLP_SCOPED_XCPLITE=/tmp/vclp-distributed-xcp-build/libxcplite.so VCLP_XCP_REFERENCE_CLIENT=/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient /workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
VCLP_CALIBRATION_TIMING=1 VCLP_CALIBRATION_DAQ=/tmp/vclp-distributed-xcp-build/libxcplite.so /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/mdf -p test_active_calibration.py -v
VCLP_CDF_DTD=/tmp/vclp-asamint-cdf-reference/asamint/data/dtds/cdf_v2.0.0.sl.dtd /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/catalog -p test_cdf.py -q
python -m unittest discover -s tests/deployment -q
python -m unittest discover -s tests/calibration -q
```

Plan and spec checks passed. Host 20/20, MDF/XCP 31/31, focused calibration
with UDP 2/2 per run, CDF 2/2, deployment 4/4 and pre-arm 1/1 passed.
Next integrate generated metadata in the production loader adapter, persist
request identity with the transaction journal, and admit independent D3/D4
consumers and loss visibility before expanding region/axis operations.

## Structured calibration implementation · 2026-12-10

Reviewed HEAD `7372ac4`. Approval recorded in `0afe1cf`; implementation
source `65e5cf5`. The user approved the ABI 1.2 append, local image version 1
and Binary64 profile with clamping and admitted extrapolation. Limits remain
configurable. The [approved decision](DR-native-structured-calibration.md)
records the audit, diagnostic and numeric clarifications.

| WP / criterion | Evidence and remaining scope |
| --- | --- |
| WP1.05 / SC-A03 | Public C and Rust declarations append three entries after the unchanged 1.1 prefix. Loader checks minor and field-end requirements. C/C++/Rust LP64 probes pass. ILP32/ARM cross-build and the complete generated language-specific wrapper set are pending. |
| WP1.05 / SC-A04 | Separately built C code executes the native map kernel and checks bilinear interpolation, clamp, individual cell read, numeric envelope and retired tag rejection. The eleven independent vectors are specification probes. The full runtime vector matrix, custom trace and native curve fixture are pending. |
| WP1.07 / SC-A06/A07 | The dispatch owner's host context validates and copies prepared images into inactive banks, switches between releases and retains the old active image after failed preparation. Lookup, partial reads and admitted copies have configurable per-release bounds. No full-object copy occurs in lookup. Multicore reader retirement, allocation instrumentation, measured host cost and target WCET still need evidence. |
| WP1.03/WP3.06 / SC-A02/B02 | Explicit structured metadata is emitted by the binding compiler and a Binary64 image encoder emits exact offsets and array order. Generated metadata and encoder are independently tested. Production loader artifact integration and native scalar+curve+map transaction are pending. |
| WP3.07/WP4.01 / SC-C01/C02/C03 | Engineering session exposes object-authorized, exact-base single-cell staging, producing an immutable Dataset. Tests cover denied access, canonical image, same request retry and changed request rejection. Full read-set/dependency proofs, persistent request deduplication and connected activation remain pending. |
| WP3.04/WP3.08 / SC-D01–09 | Existing scalar MDF and XCP coverage remains regression evidence. Structured Active Cell, CAL-D recording and replay, checkpoints, live DAQ parity and diagnostics overload remain open. No structured end-to-end pass. |

No SC criterion was marked fully accepted. During disabled diagnostics the
host path constructs no trace record. The trace ABI validates basic argument,
context and binding admission and denies trace submissions on this profile;
custom observation processing is not implemented. Next connect generated
structured metadata and image preparation to the native transaction adapter,
then implement admitted Active Cell and independent MDF/DAQ reconstruction.

Commands executed from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/check_structured_calibration_spec.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py
VCLP_SCOPED_XCPLITE=/tmp/vclp-distributed-xcp-build/libxcplite.so VCLP_XCP_REFERENCE_CLIENT=/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient /workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
VCLP_CDF_DTD=/tmp/vclp-asamint-cdf-reference/asamint/data/dtds/cdf_v2.0.0.sl.dtd /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/catalog -p test_cdf.py -v
python -m unittest discover -s tests/catalog -p test_native_calibration.py -v
python -m unittest discover -s tests/deployment -q
python -m unittest discover -s tests/calibration -q
```

Plan and specification checks passed; host 20/20, MDF/XCP 31/31, CDF 2/2,
focused calibration image/staging 2/2, deployment 4/4 and pre-arm 1/1.

## Structured calibration architecture decision · 2026-12-10

Reviewed branch HEAD `535356e`; specification source `078edbc`.
The [consolidated decision](DR-native-structured-calibration.md) supersedes
the original full-copy recommendation. The user approved CAL-A local
application, CAL-B complete on-demand transfer and activation, CAL-C
authorized online patches and CAL-D recording and reconstruction. The
existing ABI header and production code remain at their prior versions.

ARCH, ICD-01/02/03/06/07/08/09/12/14, IRR, SDK, and MIP now reference
the same contract. The exact ABI 1.2 append, structured image and binary64
profile are proposed for approval. Standard host resource quantities and
the local under-50-ms editing objective are proposals, with deployment
limits admitted and target WCET still to be measured. No new distributed
synchronization, reconciliation, or wire format was adopted.

The [implementation sequence](../text/VCLP_MIP_Rev1.1.md#structured-calibration-plan)
prioritizes the authorized cell-edit to native map lookup, XCP/Active Cell,
MDF and independent replay slice. Complete transfer and custom lookup use
the same activation and recording contracts. Twenty-six WPs now reference
31 supplemental criteria. All are `not_run` in the manifests. The existing
63-WP graph, original acceptance definitions and completed verification
records were preserved. No new work-package acceptance is claimed.

Commands run from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/check_structured_calibration_spec.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
git diff --check
```

The plan validator emitted three PASS diagnostics. The specification probe
validated all 11 numeric vectors, traceability of all 31 supplemental tests,
and C, C++ and Rust 1.85.1 LP64 candidate layouts against the scalar prefix.
The [existing host suite](WP5.01-structured-calibration-spec-linux.json)
passed 20/20. These are specification and existing regression checks.
The negotiated structured ABI, end-to-end feature acceptance, ARM/AMP,
WCET, physical 500 µs G2, distributed timing and SSD durability are pending.

## Calibration, deployment and engineering platform · 2026-12-10

Starting HEAD `4195e31`. Final implementation source `f53653c`.
This status commit adds the retained verification evidence. No work package
or physical gate reached full acceptance.

| Package and criterion | Host evidence | Remaining acceptance |
| --- | --- | --- |
| WP3.07 / WP3.13 · readiness before scheduled apply | The pre-arm check matches the transaction and both revision hashes for every expected participant, validates its boot, rejects stale or uncertain clocks and partition state, rejects master changes and deadline expiry, and delegates boundary admission to the owning runtime. Two-participant deterministic tests exercise these branches. | Time evidence comes from the caller. Clock mapping, heartbeat, participant transport, durable distributed coordination, arming, restart reconciliation and fault recovery still need implementation. Lead and uncertainty bounds must be admitted and measured. |
| WP3.12 · ICD-09 manifest, local activation and previous-good | Parses the ICD-09 host subset, verifies all referenced bytes, checks Catalog/hardware/ABI, and requires explicit authorization, authenticity and resource/dependency admission callbacks. A test runtime adapter verified local preparation, activation, rollback and durable previous-good state. Failure before activation retained the active deployment. Unverified activation remained IN_DOUBT when reopened. | Resource/dependency policy, security provider and native loader integration are provider responsibilities. No actual application replacement or interrupted-power recovery is qualified. A host test adapter performed activation. |
| WP4.01 · ICD-12 common engineering session | A test client used the actual host calibration and measurement services. It browsed typed Catalog objects, compared a staged dataset, validated and activated it, read history/outcome, and queried real staging and recording status. Distinct sessions, including those with the same principal, could not adopt another session's transaction. | Local in-process session only. Acquisition Manager admission (WP3.11), remote session/transport (WP3.01), device discovery, and the WP4.02 CLI and WP4.04 UI remain open. |
| WP1.03/1.05/1.07 and WP3.06/3.07 · native structured calibration | Existing native scalar activation, read-only UDP DAQ, independent MDF replay and external CDF numerical curve/map validation passed. | The [structured ABI decision request](DR-native-structured-calibration.md) needs approval before native curve/map layouts, interpolation and RT admission can be implemented. |
| WP1.04 / WP3.08 / WP5.03 · peer and load | Relevant host and MDF/XCP regressions passed. The calibration integration checked two UDP DTOs against native values and independent MDF. | No new capacity or throughput profile was executed. Multi-signal peer inputs, network reconnection after boot/deployment change and connected 32,768-channel capacity and all requested value-rate profiles remain open. |

The local admission path connects verified WP3.12 staging to an ICD-09
activation adapter and exposes progress through WP4.01. The pre-arm check
connects logical ICD-06 TimeStatus evidence to the WP3.07 readiness gate.
Neither increment closes its work-package dependency gate. ARM/AMP, WCET,
physical CAN G2 (500 µs), SSD power loss, and full user recording budget
remain pending.

Commands from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
VCLP_SCOPED_XCPLITE=/tmp/vclp-distributed-xcp-build/libxcplite.so VCLP_XCP_REFERENCE_CLIENT=/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient /workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
VCLP_CALIBRATION_DAQ=/tmp/vclp-distributed-xcp-build/libxcplite.so /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/mdf -p test_active_calibration.py -v
VCLP_CDF_DTD=/tmp/vclp-asamint-cdf-reference/asamint/data/dtds/cdf_v2.0.0.sl.dtd /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/catalog -p test_cdf.py -v
python -m unittest discover -s tests/deployment -v
python -m unittest discover -s tests/calibration -v
```

Plan validator emitted three PASS diagnostics. [Host 20/20](WP5.01-platform-expansion-linux.json),
[MDF/XCP 31/31](WP3.04-platform-expansion-linux.json), focused native
calibration over UDP 2/2, external CDF 2/2, deployment 4/4 and scheduled
pre-arm 1/1 passed. The MDF and focused UDP evidence predates the final
malformed deployment identity guard, which is covered by the final host
and deployment tests.

Next: connect admitted deployment bundles to loader readback, implement
clock mapping and admitted boundary calculation, and expose the existing
engineering session through a minimal WP4.02 CLI. Structured native access
awaits the requested ABI decision. XCP remains read-only.

## Active calibration and deployment staging · 2026-12-10

Starting HEAD `850148c`. Final implementation source `a9c172c`.
This status commit adds the retained verification reports.

| Requirement | Executed evidence | Remaining acceptance |
| --- | --- | --- |
| WP3.07 / CAL02, CAL05–06, CAL11, CAL13–15, ICD-07 | Host-local Stage, Validate, Prepare, Activate, Verify, Commit and pre-activation Abort. Revision rollback uses a new transaction targeting known history. Authorization receives actor, action and target. The integration case rejected a viewer, a stale base and a competing reservation, and read the actual active revision from the native parameter bank. Revision became visible between releases. | Scalar host bank only. Production capability provider, object/dependency write-set concurrency, leases, curve/map runtime binding, persistent transaction recovery, scheduled/distributed apply and partition reconciliation remain open. |
| WP3.04 / WP3.06, CAL10/12 | Explicit Capture events persist immutable dataset artifacts before segment publication. Independent MDF replay restored four revisions including two activations between samples and rollback with no subsequent sample. A separate two-group case reconstructed each group independently and rejected a corrupt sidecar before publishing its dependent segment. Calibration phases and rejected/aborted attempts are present in append-only host audit. | Producer supplies admitted artifacts and initial group checkpoint. Automatic boot/session seeding, independently reconstructable segment checkpoints, and production activation/audit recovery remain open. |
| WP3.08 / CAL01, CAL16–17 | Scoped read-only loopback DAQ tracked the separately compiled CAN task from output 5 to 9, matching independent DBC/gain calculation and MDF readback. A separate 1,000 Hz DAQ profile matched 10,000/10,000 observations against independent MDF. Existing reference-client A2L and restriction regressions passed. | Boot/generation reconnect and wider client sessions remain open. Calibration writes remain disabled. |
| WP3.12 / REG-09/10 | A local staging owner resumed an interrupted transfer by content hash, accepted repeated identical chunks, rejected gaps, traversal-shaped requests and mismatched hashes, and exposed complete verified components separately from pending data. Test preserved the previous-good fixture file. | Manifest compatibility/admission, signed bundles where applicable, activation, real previous-good recovery and control transport remain open. |
| WP1.04 / WP1.07 / WP5.03 | Existing native peer recovery and connected host regressions remain green. | Multi-signal peer group integration, consumer invalidation and production heartbeat/transport were outside the completed increments. |

[Connected 1 kHz DAQ host profile](WP3.08-active-calibration-daq-linux.json):
50,000 raw frames and 50,000 user outputs over 10.279 s including
finalization, 4,864.3 recorded user values/s wall rate, no Capture loss,
peak Capture queue of one window, 177.2 µs P99 host round trip and
13,361,024 MDF bytes. Python CPU 2.409 s, native child CPU 0.701 s,
Python peak RSS 117,312 KiB. This throughput case has one output per input.
The separate calibration scenario verifies activation during DAQ, without
claiming a calibration stress profile.

Commands from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
VCLP_SCOPED_XCPLITE=/tmp/vclp-distributed-xcp-build/libxcplite.so VCLP_XCP_REFERENCE_CLIENT=/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient /workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
VCLP_CALIBRATION_DAQ=/tmp/vclp-distributed-xcp-build/libxcplite.so /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/mdf -p test_active_calibration.py -v
VCLP_CDF_DTD=/tmp/vclp-asamint-cdf-reference/asamint/data/dtds/cdf_v2.0.0.sl.dtd /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/catalog -p test_cdf.py -v
python -m unittest discover -s tests/deployment -v
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --rate 5000 --seconds 10 --window 1000 --daq-rate 1000 --xcp-library /tmp/vclp-distributed-xcp-build/libxcplite.so --out /tmp/vclp-active-daq1000
```

Plan validator emitted three PASS diagnostics. [Host 19/19](WP5.01-active-calibration-linux.json),
[MDF/XCP 31/31](WP3.04-active-calibration-linux.json), focused calibration
with UDP 2/2, external CDF 2/2 and deployment 2/2 passed.

The local calibration path now connects the WP3.06 revision and the WP1.07
dispatch boundary to the WP3.04 Capture checkpoint and WP3.08 read-only
measurement path. No full WP or hardware gate closed. WP3.13 time quality,
measured arm lead time and deployed participants still gate distributed
activation. No new architecture decision is requested by these increments.
Next steps are multi-object native admission, multi-signal peer groups,
network DAQ reconnect, and manifest compatibility on staged components.
The 32,768-channel capacity and 2,048,000 user values/s requirements,
ARM/AMP, physical 500 µs G2, WCET and SSD durability are outstanding.

## Recovered peer inputs, recording checkpoints and network DAQ · 2026-12-10

Starting HEAD `65218ec`. Implementation and regression source `26e9bc7`.
The branch HEAD adds the verification evidence.

| Packages | Host evidence | Remaining acceptance |
| --- | --- | --- |
| WP1.04 / WP1.07 / WP5.03 | The Virtual ECU's admitted peer snapshot reaches the native Store receiver, task-start snapshot, separately built C app and the existing derived-output Capture/MDF path. A one-scalar f64 group covers initial baseline, sequence wrap, disconnect, same-boot resnapshot, reboot and delayed obsolete traffic. During unavailability the native SDK returns stale and the app emits no committed output. MDF readback verifies the recovered values and ordering. | The fixture-local bridge uses stdin. Production heartbeat/transport, multi-signal peer admission and shared remote invalidation across all measurement consumers remain open. |
| WP3.04 / WP3.06 | The opted-in segment writer observes the active revision on accepted rows, generates a typed Dataset checkpoint on the first observation and on revision or boot change, and persists the Catalog-verified immutable artifact before segment publication. Independent MDF tests reconstruct the history, cover two successive revisions and preserve committed history when an unknown revision is rejected. Artifacts are stored once per hash. | This host path expects pre-registered revisions and one dataset group. Checkpoint emission is tied to the first recorded observation of the revision. Activation without a publication, transaction-service integration, multi-group admission and independent segment reconstruction remain open. |
| WP3.08 / WP5.03 | The paced host runner drives scoped, read-only XCPlite loopback DAQ concurrently with CAN, a native task, System Core and MDF writing. The independent UDP client compares all received DTO values in order against the selected observations in independent MDF readback. A separate reference-client regression verifies Catalog/A2L and read-only access. | Connected load uses a single boot/session and samples DAQ at 100 Hz. Multi-session and reboot during live network DAQ remain open. |

[Connected host measurements](WP5.03-joint-network-load-linux.json):

| Configured CAN rate and buses | Frames/s with finalization | Raw frames and derived samples each | Capture loss | DAQ / MDF matches | Host P99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 5,000/s, 2 | 4,980.2 | 300,000 | 0 | 6,000/6,000 | 195.7 µs |
| 20,000/s, 4 | 19,794.8 | 1,200,000 | 0 | 6,000/6,000 | 109.8 µs |

Both runs peaked at one queued Capture window. MDF totaled 80,114,624 and
301,514,624 bytes. The independent reader reconstructed the initial active
dataset from each recording directory and its content-addressed sidecar.
Timing includes host dispatch and finalization. The JSON reports include
CPU/RSS, latency, throughput and stalled test-consumer drops.

The tests preserve all physical and full-budget acceptance gates. No work
package was fully accepted. No change to the ABI, approved transport, or
distributed calibration semantics. Physical ARM/AMP, WCET, CAN G2 (500 µs),
SSD power-loss durability and the full 32,768-channel / 2,048,000 user
values/s profile still need evidence.

Commands from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
VCLP_SCOPED_XCPLITE=/tmp/vclp-distributed-xcp-build/libxcplite.so VCLP_XCP_REFERENCE_CLIENT=/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient /workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --rate 5000 --seconds 60 --window 1000 --xcp-library /tmp/vclp-distributed-xcp-build/libxcplite.so --out /tmp/vclp-joint-5000
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --rate 20000 --buses 4 --seconds 60 --window 4000 --xcp-library /tmp/vclp-distributed-xcp-build/libxcplite.so --out /tmp/vclp-joint-20000
```

Plan validator emitted three PASS diagnostics. [Host 18/18](WP5.01-joint-network-linux.json)
and [MDF/XCP 29/29](WP3.04-joint-network-linux.json) passed.

Next: admit multiple peer inputs as one group and propagate peer loss to
measurement validity, integrate authorized activation events with checkpoint
recording, and extend the loopback session test to teardown and rejoin.

## Distributed runtime and calibration · 2026-12-10

Starting HEAD `7f3fbbc`. Final implementation reviewed by the suites below
`0f14f77`. The branch HEAD adds this evidence. No full WP acceptance or
physical gate closed.

| Packages | Host evidence | Remaining acceptance |
| --- | --- | --- |
| WP1.03 / WP1.05 / WP1.06, WP3.06 | Generated typed scalar parameter bindings are consumed by the native fixture. Preallocated immutable banks preserve a single revision across one release. Separate compilation exercises read permissions, old snapshot after prepare, abort, stale base and activation between releases. Accepted publications carry revision identity. | Production deployment admission, operational prepare/verify/commit journal, and cross-target ABI and timing. |
| WP3.06 | CDF 2.0 numeric scalar, curve and map round-trip preserves Catalog identity, type, unit, dimensions, values, axis order and canonical revision hash. Tests exercise mismatches and unsupported content. External ASAM CDF 2.0 DTD validated the export. | Broader CDF tool interchange and profile coverage. Unsupported CDF content is explicitly rejected. |
| WP3.04 / WP3.06 | Independent MDF readback reconstructs the native fixture's immutable dataset from digest metadata and a typed checkpoint event correlated to the observation. | The fixture supplies the checkpoint event and artifact. Automatic transaction-event persistence and artifact retention in production Capture remain open. |
| WP3.08 | The scoped UDP endpoint stages up to eight ODTs per list and admits up to eight lists. A separate UDP client verified two lists with three ODTs at one committed revision; the independently built xcpclient verified generated A2L and DAQ. Catalog-only access, invalid address and write rejection, and deployment retirement regressions passed. | One admitted loopback session. Bounded queue can lose individual DTOs. Sustained network DAQ alongside continuous capture, wider transport authorization and concurrent sessions remain open. |
| WP1.04 / WP1.07 / WP5.03 | Existing HELLO/resnapshot regression remains green. Continuous acquisition, native processing, System Core and recording completed both measured profiles. | Native tasks and downstream consumers still need remote mirror integration. Deployed heartbeat/transport remains gated by the approved interface. |

[Connected 60-second evidence](WP5.03-distributed-60s-linux.json) uses source
`6e2adf6`. The measurement branch is in-process; network DAQ runs in the
separate interoperability test. Both profiles independently reconstructed
every fast measurement from MDF. Intentional stalled-consumer copies were
dropped and counted independently of Capture.

| Configured CAN rate and buses | Wall rate | Raw frames and derived samples each | Capture loss | Host P99 | MDF bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 5,000/s, 2 | 4,999.0/s | 300,000 | 0 | 202.4 µs | 69,891,264 |
| 20,000/s, 4 | 19,909.7/s | 1,200,000 | 0 | 122.7 µs | 261,591,264 |

Peak writer queue occupancy was 1 window each. Python and native process
CPU times were 15.03/4.83 s and 39.07/15.76 s respectively. Python peak RSS
was 116,112 and 122,204 KiB. These host profiles exercise one derived
output per frame. The 32,768-channel and 2,048,000 user values/s acceptance
requirements remain open, as do ARM/AMP, WCET, physical CAN G2 (500 µs)
and SSD power-loss durability.

Commands from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
VCLP_SCOPED_XCPLITE=/tmp/vclp-distributed-xcp-build/libxcplite.so VCLP_XCP_REFERENCE_CLIENT=/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient /workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
VCLP_CDF_DTD=/tmp/vclp-asamint-cdf-reference/asamint/data/dtds/cdf_v2.0.0.sl.dtd /workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/catalog -p test_cdf.py -v
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --rate 5000 --seconds 60 --window 1000 --out /tmp/vclp-distributed-rate5000
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --rate 20000 --buses 4 --seconds 60 --window 4000 --out /tmp/vclp-distributed-rate20000
```

Plan validator emitted three PASS diagnostics. [Host 18/18](WP5.01-distributed-linux.json),
[MDF/XCP 27/27](WP3.04-distributed-linux.json) and independent CDF checks
2/2 passed. External DTD came from the asamint checkout at
`1160b136250f28bd38e98c7baca1506bc17a551a` with lxml 6.2.1. The accompanying
external XSD did not compile in lxml; external validation used the DTD.

Next: bind recovered remote snapshots to native task inputs and their
consumer invalidation, then run continuous loopback DAQ alongside the
recording path and connect the local parameter activation journal to
Capture. Distributed activation, rollback and reconciliation remain
gated by WP3.07; this increment introduces no new architecture decisions.

## Integration blockers follow-up · 2026-12-09

Starting HEAD `e925954`. Verified host source `eb023c2` and final
MDF/XCP source `b723d28`. The branch HEAD includes this status and evidence.
No complete WP or physical gate closed.

| Packages | Newly implemented and verified | Remaining scope |
| --- | --- | --- |
| WP3.08 | Reproducible MIT XCPlite patch at `52c3d13f96a64a144e66cdb567e86cfa95dbfb32`. Loopback adapter permits Catalog-bound scalar reads, generated in-memory A2L and bounded DAQ. Absolute/native MTA paths are removed from the scoped build. DAQ configuration uses exact Catalog bindings and DTO packing uses copied pinned values. Independent UDP client and xcpclient 4.2.0 verified connect, generated A2L retrieval, scalar/DAQ parity with native/MDF values, invalid/partial/range access, forbidden writes and post-retirement scalar/DAQ rejection. | Production transport and wider client coverage, distributed boot reconfiguration and sustained DAQ workload acceptance. Calibration writes stay disabled. |
| WP1.04 / WP1.07 / WP5.03 | Two virtual node endpoints negotiate HELLO, matching Catalog/deployment identities, boot/generation and complete one-packet group resnapshot through the virtual carrier. Tested disconnect, same and changed boot reconnect, stale control replies, old-boot data, sequence wrap/gap, incomplete group and incompatible generation. | A deployed control encoding and heartbeat handling, native remote task/Capture binding and independently running production transport peers. The current carrier envelope is simulation-only. |
| WP1.11 / WP5.03 | Generated routes admitted for four logical buses. Configurable rate and segment bounds in the same connected pipeline, including separate no-file-I/O comparison runs. | Production CAN and full user throughput, physical G2. |
| WP3.06 | Typed scalar/curve/map validation on existing Catalog descriptors, immutable canonical revisions with SHA-256, comparison/merge with conflicts, and historical read-only reconstruction from independently read MDF Core events and verified artifacts. | CDF round-trip, deployment integration and complete WP3.06 acceptance. WP3.07 distributed activation and rollback still depend on calibration/clock contracts and evidence. |

[Connected load reports](WP5.03-connected-load-profiles-linux.json) include
CPU/RSS, writer rate, queue depth, latency and independent reader parity.

| Configured connected rate | Window | Actual frames/s | Raw + derived samples each | Capture loss |
| --- | ---: | ---: | ---: | ---: |
| 1,000 (two buses) | 60 s | 999.9 | 60,000 | 0 |
| 5,000 (two buses) | 10 s | 4,995.5 | 50,000 | 0 |
| 20,000 (four buses) | 5 s stimulus, 5.122 s wall | 19,524.9 | 100,000 | 0 |

All fast measurement observations matched independent MDF readback. The
stalled measurement queue intentionally rejected every copy after the first.
Comparable short 100 frames/s runs reproduced divergent P99 values:
324 and 1,223 µs with MDF, 333 and 735 µs without writer I/O. Run-to-run
jitter also occurs without file I/O, so this evidence does not isolate a
cause for the earlier 340.5-to-1,173 µs change. The metric includes host
process scheduling, pipe/IPC and native execution; it is not physical G2.

Executed from `VCLP/`:

```sh
python third_party/xcplite/prepare_readonly.py /workspace/.vclp-xcplite /tmp/vclp-xcp-blockers-final-src
/workspace/.vclp-venv/bin/cmake -S /tmp/vclp-xcp-blockers-final-src -B /tmp/vclp-xcp-blockers-final-build -DBUILD_SHARED_LIBS=ON -DCMAKE_BUILD_TYPE=Release
/workspace/.vclp-venv/bin/cmake --build /tmp/vclp-xcp-blockers-final-build -j4
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
VCLP_SCOPED_XCPLITE=/tmp/vclp-xcp-blockers-final-build/libxcplite.so VCLP_XCP_REFERENCE_CLIENT=/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient /workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --rate 1000 --seconds 60 --out /tmp/vclp-blockers-rate1000
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --rate 5000 --seconds 10 --window 500 --out /tmp/vclp-blockers-rate5000
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --rate 20000 --buses 4 --seconds 5 --window 1000 --out /tmp/vclp-blockers-rate20000
python validate_plan.py
```

The latency control runs used `--rate 100 --seconds 5`, twice with the
writer and twice with `--no-file-io`. [Host 18/18](WP5.01-close-integration-linux.json),
[MDF/XCP 26/26](WP3.04-close-integration-linux.json) and plan validation
passed. Next: attach the remote recovery state to native task and
measurement consumers, add CDF/dataset deployment compatibility, and
profile host IPC vs. runtime separately under comparable repeat runs.
ARM, AMP, WCET, physical 500 µs G2, full-rate recording, and SSD durability
remain open.

## Continuous virtual ECU follow-up · 2026-12-09

Starting HEAD `1fac273`. Clean host/MDF regression source `e26be4d`.
The branch HEAD includes this status and its evidence.

- WP5.03 executes two planned virtual disconnect/reboot cycles through the
  continuous runner and native process. The previous boot's measurement
  session retires, and recording resumes from the first new-boot commit.
  Independent MDF readback verifies that disconnected ticks produce no
  derived records. This is local simulated node lifecycle coverage.
  The remote HELLO/resnapshot handshake remains open.
- WP3.08 copies scalar fields at the measurement boundary, rejects
  publication after boot retirement and preserves the commit high-water
  mark across transient invalidation. The XCPlite network and independent
  XCP client tests remain gated by the separate native address and DTO
  paths in [the pinned candidate](WP3.08-read-only-integration-gap.md).
- WP3.04 creates an OPEN status before accepting data, accounts for
  windows discarded after writer failure, and persists incomplete status
  after input failure. Recovery authorizes only checksum-verified committed
  segments and handles a corrupt manifest fail closed. Orphan and open
  segments never qualify as a complete recording.
- WP1.13 continues sampling Core through a virtual disconnect. CAN
  counters are invalid while the node is unavailable. The logging
  counter remains valid and reports observation losses from the bounded
  writer and the single-output native capture. The remaining producers,
  target diagnostics, and storage power-loss acceptance are open.

Commands from `VCLP/`:

```sh
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --out /tmp/vclp-continuous-recovery-002
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --frames 120 --unpaced --out /tmp/vclp-continuous-recovery-quick-002
python validate_plan.py
```

[Host 18/18](WP5.01-continuous-recovery-linux.json),
[MDF 24/24](WP3.04-continuous-recovery-linux.json) and plan validator
passed. The [paced profile](WP5.03-continuous-recovery-paced-linux.json)
loaded `0dfe16c` at launch. Its old reporting code sampled `e26be4d` at
completion. The tool now captures the source at launch. The run
recorded 6,000 raw frames and matched derived observations across 63
segments in 59.999 s with a sampled writer queue peak of 2. Capture and
fast measurement recorded no losses. The undrained measurement consumer
rejected 5,999 copies. Host round trip p50/p95/p99 was 34.8/113.7/1,173 µs
for the first 4,096 observations. CPU, storage and RSS are in the report.
The [unpaced smoke](WP5.03-continuous-recovery-quick-linux.json) recorded
120 of 120 values and frames under `321c78a`. Neither run qualifies
the full 32,768-channel or 2,048,000-value/s requirements or physical G2.

Next: add remote HELLO and automatic complete snapshot recovery, scope
the XCPlite command and DTO paths to Catalog copies, and extend
authoritative diagnostics before scaling connected load. ARM/AMP,
WCET, physical 500 µs G2, combined target load and SSD durability are open.

## Continuous virtual ECU · 2026-12-09

Starting HEAD `f5a8dde`. Clean regression source `bd7fc92`. Branch HEAD
includes this status and its evidence.

| Packages | Executed evidence | Remaining coverage |
| --- | --- | --- |
| WP5.03 / WP1.11 | One running native process accepts paced or deterministic virtual frames across boot boundaries. It reinitializes the native app, capture queue and local Store per authorized boot. Two CAN buses feed generated DBC acquisition and native app outputs. Two restarts verified per connected run. | Remote peer handshake, automatic remote resnapshot and invalidation on network disconnect, general CAN/TX |
| WP3.02 / WP3.04 | The bounded writer rotates behind the frame producer and finalizes each segment via the existing scanner/commit path. Independent reader verifies values and boot/commit pairs across normal rotation. Stalled writer returns explicit overflow, and interrupted rename is detected as orphan with incomplete status. | General multi-node producer merges, event/checkpoint reservations and crash-resume automation, SSD power loss |
| WP3.08 | Same-commit gated scalar and list reads use the generated Catalog and copied data. Reads reject foreign extensions, unauthorized IDs, partial lengths, overflow and stale deployments. One stalled measurement subscription loses only its copies. | [XCPlite network gate](WP3.08-read-only-integration-gap.md). No independent XCP client run. |
| WP1.13 | Periodic samples derive CAN RX per virtual boot and session writer state/committed bytes. Remaining unsupported sources carry invalid quality. Prior mandatory-only and typed event readback retained. | Remaining CAN, queue, scheduling and peer producers, resource metrics, lifecycle events and combined acceptance |

The [paced host run](WP5.03-continuous-paced-linux.json) launched at
implementation `842b47f`; the report sampled HEAD after run end
(`2ac1be4` added only tests and review notes). It ran 6,000 frames in
59.998 s at about 100 frames/s, 63 segments and 5,245,824 MDF bytes.
All 6,000 recorded values match the fast measurement consumer. Capture
lost zero windows or observations. The intentionally undrained measurement
queue rejected 5,999 copies. Python consumed 0.949 CPU seconds and the
native child 0.099 s. Peak RSS was 113,948 KiB for Python and 111,048 KiB
for children per OS accounting. For the first 4,096 frames, host pipe to
committed-observation round trip was p50 34.3 µs, p95 106.8 µs, p99 340.5 µs
and max 4.63 ms. These measurements omit physical CAN and the hardware RT
path. The 100 frames/s replay does not verify the full-scale user budget.

Commands from `VCLP/`:

```sh
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
/workspace/.vclp-poc-venv/bin/python ci/run_continuous.py --out /tmp/vclp-continuous-paced-001
python validate_plan.py
```

[Host 18/18](WP5.01-continuous-runtime-linux.json),
[MDF 20/20](WP3.04-continuous-runtime-linux.json) and plan validator
passed. No full WP or hardware gate closed. Next: scope the XCPlite
command and DTO paths to Catalog copies before opening transport. Connect
remote peer invalidation and automatic complete snapshot recovery. Expand
authoritative Core sources and then increase the connected load. ARM/AMP,
WCET, physical 500 µs G2, combined target load and SSD durability are open.

## Integrated virtual ECU · 2026-12-09

Source `599e2db` passed the clean regressions. Branch HEAD also contains
this status and evidence. Starting point `5b01065`.

| Packages | Executed host coverage | Remaining scope |
| --- | --- | --- |
| WP1.11 / WP5.03 | Two DBC fixtures generate route constructors. The Virtual ECU clock/boot model supplies bounded CAN replay to a native host process per boot. RX publishes Intel, Motorola, signed/scaled and mux data to Store. A separately built native app computes and commits derived values. Duplicate and delayed old-boot frames produce no output. Raw MDF records retain both buses, payload, FD/BRS, time, boot and sequence. | General DBC/FD acquisition, link/peer fault delivery, continuously running native node management and target CAN HAL |
| WP1.04 / WP1.07 | Strict receiver pauses publication on gaps or invalid batches. Trusted dispatch can install a complete, same-epoch group snapshot atomically. Partial snapshots leave the receiver desynchronized and old-boot commits are rejected after baseline install. Existing commit wrap test passes. | Automated peer handshake, group-aware task/measurement snapshots and explicit invalidation at all consumer APIs |
| WP3.02 / WP3.04 | Two boot windows traverse native Store commits, bounded Capture and MDF4. Independent reader verifies 285, -855 and 5, along with raw frames and quality. Deadline miss produces no commit. The final rejected block is persisted without waiting for another successful commit. Existing writer stall, process-kill and recovery probes pass. | Continuous multi-producer writer/durable loss accounting, combined loads and storage evidence |
| WP1.13 | Empty user selection round-trips 76 Core channels and loss event kind 19 in a 144-byte record. The sole authoritative observed counter in this window is the logger drop. Unavailable capability samples carry invalid quality. | Periodic production, remaining authoritative owners, full event/checkpoint reservations and simultaneous user load |
| WP3.08 | Existing Catalog mapping regression. Pinned XCPlite source reviewed for address routing. | [Catalog-only endpoint gate](WP3.08-read-only-integration-gap.md). No independent VCLP XCP client run. |

Commands from `VCLP/`:

```sh
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
python validate_plan.py
```

[Host 18/18](WP5.01-integrated-virtual-runtime-linux.json),
[MDF 17/17](WP3.04-integrated-virtual-runtime-linux.json) including two
independent virtual runtime readback cases, and plan validator passed.
A separate loop timed 50 calls to
`run_capture(Path('build/host/vclp_virtual_runtime'))` using
`time.perf_counter`: 350 input frames, 150 recorded derived samples,
0.119 s including process launches and excluding MDF I/O. This is a
small replay smoke measurement. No connected load or hardware gate is closed.

Next: connect peer lifecycle and complete snapshots to the receiver in the
node runner. Admit independent consumer queues and continuous segment
finalization. Scope the XCPlite build and test scalar/DAQ parity to the same
MDF commit using the independent client. Target ARM/AMP/IPC ordering,
WCET, physical 500 µs G2, combined target load and SSD durability are open.
No new architecture approval is requested.

## Connected runtime and acquisition · 2026-12-09

Source `97b76df` passed the clean regressions. The branch HEAD also
contains this status and its evidence. Reviewed starting point `347c799`.

| Packages | Executed host coverage | Remaining scope |
| --- | --- | --- |
| WP1.03/05/06 | Build generates scalar Catalog bindings consumed by the static runtime loader. Loader rejects incompatible ABI minimum, reused tags, old generation and live unload. A new generation/tag can load after shutdown/unload. | General deployment artifact loading, dynamic ELF imports, complete generated app-side handles, ARM loader/layout |
| WP1.04/07 | Source/core/task/boot/domain and release/commit counters travel with the SPSC batch. Receiver checks exact source and generation, blocks on a sequence gap and resumes after installation of a new source baseline. Tested u64 commit wrap and old-boot rejection. | Automated reset handshake and full resnapshot, admitted coherence groups and target cache/IPC evidence. Host time metadata is dispatch time, not measured commit latency. |
| WP3.02/04 | Native C app → task snapshot/staging → SPSC → Store receiver → bounded Capture → MDF 4.20 → independent mdfreader. The test verifies both typed values, source/RX-independent metadata, Quality, boot and sequence. A failed release creates no commit. An overloaded Capture queue drops one complete commit without stalling Store, then records an explicit lost-block count on recovery. | Continuous production writer, loss at terminal shutdown, multi-producer fan-out, mandatory-only recording and combined physical/load verification |
| WP1.11 | Simulated frames enter preconfigured CAN RX route and publish f64 values to Store. Golden tests cover Intel, signed Motorola, scaling, mux, short frame without partial publish, duplicate sequence and wrong bus. | DBC compiler integration, CAN_RAW transport and capture, Virtual ECU fault runner, TX and hardware |
| WP5.03 / WP3.08 / WP1.13 | Native scheduler and existing profile/XCP mapping regressions run. | Virtual node-to-runtime integration, actual read-only XCP/DAQ endpoint and independent client, authoritative Core producers and serialized mandatory events |

Commands executed from `VCLP/`:

```sh
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
python validate_plan.py
```

[Host 18/18](WP5.01-connected-runtime-linux.json),
[MDF 15/15](WP3.04-connected-runtime-linux.json) including independent
readback, and plan validator passed. No full WP or hardware gate is closed.
Next: bind CAN RX to the virtual node clock and boot lifecycle, emit real
Capture-loss diagnostics, then reuse committed observations for an admitted
read-only measurement endpoint. ARM ABI/AMP ordering, WCET, physical
four-bus 500 µs G2, combined target load and SSD durability remain open.

## Approved runtime implementation · 2026-12-09

The [approval and traceability supplement](architecture-approval-2026-12-09.md)
records the authorized changes against reviewed HEAD `5e40807`. Verified
implementation source: `054008b`. This status and test evidence follow it.

| Packages | Host evidence and scope | Still open |
| --- | --- | --- |
| WP1.03 | Catalog identities produce deterministic generation-tagged typed binding records. Unknown generation and unauthorized owners are rejected. | Production manifest/loader consumes generated artifact, tag retirement and admission integration |
| WP1.05/06 | Separately compiled C descriptor and SDK 1.1 provider run through the host lifecycle. Per-thread active context and phase enforced. Existing C/C++ and Rust layout regressions pass. | Native ARM link/import and layout evidence, parameter snapshots and CAN/event capabilities |
| WP1.07/04 | Scheduled native hook reads a frozen Store snapshot, stages outputs and commits to host SPSC. Receiver validates every write before applying and observes only a successful whole batch at dispatch boundary. Tests cover deadline rollback, ignored authorization error, invalid tail record, full ring/reuse, snapshot read-after-publish, 65 outputs rejected by standard admission and accepted by a larger fixed host configuration. | Coherence groups, source boot/time-domain/commit envelope, counter wrap and reset/rejoin fault tests, calibrated target admission |
| WP1.13 | Core V1 registers 76 periodic definitions and 19 event definitions with deterministic UUIDs. Empty user selection includes Core. 32,768 user channels and 17 Extended channels coexist in planning. Trace admission rejects insufficient independent reserve. | Actual producers, event serialization and capability observations, runtime rate admission and mixed-load MDF measurements |
| WP2.05/09, WP5.03, WP3.02/04/08 | Host boundary is native app → lifecycle/scheduler → staging → SPSC → Store dispatch observer. Existing MDF and upstream standards regressions retained. | ARM/AMP cache and IRQ evidence, virtual node runner integration, Capture/MDF and XCP observations from the committed data, simulated CAN acquisition |

Current scheduler time is simulated. The host Store applies batches as one
owning dispatch unit. Other consumers are limited to ordinary per-slot reads
until a complete batch or group view is routed to them. Receiver availability
is separate from queue commit. No full WP or physical gate is closed.

From `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
```

Plan validation passed. [Host CTest 16/16](WP5.01-approved-runtime-linux.json) and [MDF regression 14/14](WP3.04-approved-runtime-regression-linux.json) passed.
Next tranche: bind generated records to the runtime loader, add boot and
commit metadata and reset/rejoin tests, then connect a committed observer
to Capture and MDF. Known physical gates include ARM ABI, AMP/IPC memory
ordering, WCET, four-bus 500 µs G2 and storage/power durability.

## Architecture decision review — 2026-12-09 (historical snapshot)

Reviewed source `b6ec9ef1faa0dbf2231c505f9c754d9b192eeb08`. Regressions ran
from clean source `ac12c22f0afd297e653ff2ac914b72eca6bf0628`. The branch HEAD
includes this status and its evidence. M00/M01 remain open.

| Decision | Preferred proposal | Status |
| --- | --- | --- |
| [A — Native runtime API](DR-runtime-api-access.md) | Add SDK v1.1 `vclp_get_api_v1(ctx)` with invocation-scoped access, opaque context, local binding and target-specific layout checks | Awaiting explicit approval before ABI implementation |
| [B — Task publication](DR-task-publication.md) | Bounded staging and whole-batch release on per-core SPSC, with receiver-local snapshots and separate Capture/DAQ visibility | Awaiting approval of caps, rollback, coherence scope and measurement gates |
| [C — System logging](DR-system-logging-profile.md) | 76 Core samples/s, 19 mandatory event kinds, separate optional Extended Diagnostics and Development Trace profiles, 63,232 modeled records bytes/s for Core with event reserve | Awaiting profile, schema and budget approval |

WP1.07 now admits bounded event releases with per-source FIFO, minimum
interarrival, rolling rate cap and counters for overflow and rate violations.
It optionally copies admitted slots from the existing Store before dispatch,
preserves source/RX time and Quality, rejects stale deployment generations
and closes the read-only view after a hook. The test verifies an update
during the hook appears only in the next snapshot. Release-build checks
are now active in the scheduler, lifecycle and native host tests.
AC-1.07-01 has partial host evidence. Event payload delivery, coherent
groups, staged outputs, runtime API binding, RT scheduling and full
WP5.03 remain open. No WP or physical gate is closed by this run.

Affected changes, alternatives and proposed tests are in A/B/C. The
existing architecture and ICD text and production ABI remain at the
reviewed contract. Independent next work includes deployment binding
from existing Catalog identities and readiness evidence for core IPC.
Implement the decision-bound paths only after approval. Target work
still requires ARM ABI/link tests, AMP/cache validation, WCET measurement,
four-bus G2 with active workloads and MDF storage/recovery validation.

Executed from `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo /workspace/.vclp-venv/bin/python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
```

Plan validator passed. [Host 15/15](WP5.01-host-runtime-decisions-linux.json)
and [MDF 14/14](WP3.04-mdf-runtime-decisions-linux.json) passed without
skips. A separate document consistency check expanded the proposed
Catalog names, reproduced six UUID vectors and recalculated the Core byte
rate. The software runs did not execute proposed acceptance tests A/B/C.

## Runtime dependency closure — 2026-12-08 (historical snapshot)

Branch `vclp-development`; implementation HEAD before this status commit:
`f5eb7cf`. The final branch HEAD is the commit containing this report
(`git rev-parse HEAD`); no WP is fully accepted. M00/M01 remain open.

| Work package / acceptance | Host implementation and executed evidence | Remaining gap |
| --- | --- | --- |
| WP1.07 / AC-1.07-01 partial | Deterministic cyclic release `anchor + phase + k·period`, fixed four-core placement, high-priority tie order, explicit deadline miss and skip; `scheduler_host_reference` passes | Event queue/max rate, snapshots, staged publication, target preemption/WCET |
| WP1.06 / AC-1.06-01 partial | Native ABI descriptor lifecycle, validation, illegal transition and running-unload rejection, per-app fault isolation; `lifecycle_host_reference` passes | Fault recovery policy, task-safe unload synchronization, target/static loader |
| WP5.03 / SIL-001/002 partial | Compiled native ABI hook executes through lifecycle and cyclic scheduler with three deterministic releases on fixed core; `native_host_app_run` passes | Virtual ECU node/clock integration, service API access, Catalog/Store binding, target timing |
| WP1.05 / ABI-003 partial | Existing reference app and new lifecycle runner execute approved hook signatures | API-table access from opaque context uncontracted; ARM ABI evidence pending |
| WP3.02, WP1.11, WP3.08 | No runtime acceptance newly claimed | Acquisition/DBC and Capture still depend on full scheduler/Store interfaces; XCP endpoint/calibration transaction interface absent |
| WP3.04 | Previous host writer, mixed-load and recovery evidence retained | Production Capture input, approved system profile and hardware durability pending |

Closed host dependency edges: existing WP1.05 app descriptor → new WP1.06
host lifecycle → new WP1.07 cyclic host scheduler → native host task execution.
This does not close the full WP1.07 gate: event scheduling, task snapshots and
end-of-task publication remain. Consequently WP1.11, WP3.02, full WP5.03
and the complete CAN → Store → Capture → MDF chain are still blocked.
The host integration does not publish to Signal Store or record MDF output.

The [system information inventory](system-channel-inventory.md) distinguishes
approved categories from unapproved IDs/types/rates. Two open decisions are
documented: [native app API-table access and staged publication](DR-runtime-api-access.md)
and the [versioned mandatory system profile](DR-system-logging-profile.md).
No ABI or acceptance criterion was changed to work around either gap.

Next dependency-ready tranche: implement WP1.07 bounded event releases and
task snapshots using existing ICD-02 semantics; then WP1.06 recovery policy
once specified. Continue WP1.02 deployment binding and WP1.05 instrumented
declarations where contracts are explicit. Once API-table access and staged
publication are approved, connect a native app to Catalog-bound Signal Store,
then WP1.11 acquisition and WP3.02 Capture. Preserve the existing MDF tests as
regressions. Hardware-only evidence still needed: A7/ARM ABI, RTOS WCET,
four physical CAN FD buses, SSD power cut, HiL, AMP/IPC and target memory.

Commands from `VCLP/`: `python validate_plan.py`,
`PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py`,
`/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py`.
Executed final regression: plan validator pass (DAG, 24 regression references,
56 AR entries); `ci/run_host.py` Linux CTest **15/15 pass** including scheduler,
lifecycle and native app run; `ci/run_mdf.py` **14/14 pass**. These are host
results only; no target or hardware acceptance follows.

## Vertical Slice 01 — 2026-12-08 (historical snapshot)

Branch `vclp-development`, implementation commit `cfd9430` before this status
update; milestone M00 remains open. No WP is fully accepted. The complete
Virtual ECU → CAN acquisition → Catalog → Signal Store → Capture → MDF4 →
independent reader path is **not yet connected**. The largest verified
connected subset remains synthetic host capture → bounded CaptureQueue →
asammdf writer → independent mdfreader. Existing Catalog, Signal Store,
Virtual ECU and XCP mapping host references are separate components.

| WP / criterion | Implementation incomplete | Hardware-independent evidence | Physical hardware verification pending | Fully accepted |
| --- | --- | --- | --- | --- |
| WP3.04 / MDF-001 | Approved mandatory SystemLoggingProfile not enumerated; production Capture source absent | Earlier 32,768 × 1 Hz synthetic host profile; provisional channels only | Target SSD/power/throughput | No |
| WP3.04 / MDF-002 | Acquisition-to-Store-to-Capture adapter absent; CAN electrical load not modeled | 1,024 × 2 kHz × 60 s plus four-bus raw CAN/event host run, bounded queue and independent full read; see reports below | G2 four physical 1/4-Mbit/s buses and target capture | No |
| WP3.04 / MDF-003 | Calibration checkpoint and change history, concurrent production read missing | Standard CAN layout, DLC 0/8/64 small test and four-bus DLC8 mixed profile | Target sustained mixed load | No |
| WP3.04 / MDF-004 | Production writer transaction/recovery not integrated | Four process-kill barriers classified by small host probe; queued writer uses the same segment commit scanner and has a SIGKILL-at-rename orphan/reopen test | SSD power-cut durability and bounded loss | No |
| WP1.04 | Selective timing/history, override manager and actual source failure integration | Existing host owner/type/quality/sequence/coherent snapshot tests | Target WCET, allocation and RAM | No |
| WP5.01 / WP5.02 | Hosted/Windows CI and physical HiL adapter | Linux host 12/12; MDF 14/14; deterministic host runner | Board/fixture for HiL | No |
| WP3.08 | VCLP endpoint, DAQ, A2L/CDF and calibration transaction adapter | Catalog-bound address mapping now has deterministic derived export/hash; upstream-only interop | Target endpoint/RT budget | No |
| WP5.03 | Native SDK application/scheduler and CAN input path | Seeded three-node/fault/wire simulation plus reproducible source-clock discontinuity injection and reboot reset | Target timing and network | No |

The higher-load [writer report](WP3.04-four-bus-20k-60s-linux.json) and
[independent full read](WP3.04-four-bus-20k-60s-verify-linux.json) share
SHA-256 `76ff3f56…3b3494edc`. A paced 60 s host input produced 122,880,000
user values plus quality, 1,200,000 raw frames (5,000/s on each of four
logical buses), 60 events and 600 provisional system values. Queue capacity
2, peak 1, rejected blocks 0; writer wall 61.202 s, process CPU 3.142 s,
peak RSS 178,824 KiB and file size 721,412,192 bytes. Independent mdfreader
checked every user value/quality and raw frame ID/bus/DLC/payload/source
time in 3.951 s. Observed producer rates were 2,048,000 user values/s and
20,000 raw frames/s; process CPU time divided by wall time was about 5.1%
of one logical CPU. The 0 rejected blocks measure host queue loss only.
This rate is a declared synthetic input, not a measured
100% electrical CAN FD bus load or a zero-drop hardware result.

The first four-bus run produced 122,880,000 user values plus quality,
60,000 raw frames (250/s per bus), 60 events and 600 **provisional** system
values in 60 s. [Writer report](WP3.04-four-bus-60s-linux.json) and
[independent full read](WP3.04-four-bus-60s-verify-linux.json) share SHA-256
`1122cfc3…83c828c3aa2a99`. The queue capacity was 2, peak 1, rejected
blocks 0; writer wall 60.570 s, process CPU 2.352 s, peak RSS 156,396 KiB,
file 621,091,464 bytes; independent reader checked every user value/quality,
CAN ID/bus/DLC/payload/source time, event and provisional system sample.
The writer is still a host library PoC and these measurements do not prove
target or electrical bus performance. A separate queue-stall regression
produced explicit failure evidence; interrupted commit recovery remains the
separate existing session probe, not an integrated production path.
The host `CAN_DataFrame` schema records DLC8 and bus IDs but does not encode
the physical FD/BRS wire mode; that requires the approved CAN_RAW flags and
the acquisition path before G2 can be claimed.
The host `commit_segment` probe now accepts the queued stream writer. Its
integration test independently reopens one completed segment, interrupts a
second after the segment rename, and classifies that file as an orphan. A
separate Linux subprocess is killed with SIGKILL at the same queued-writer
barrier; the scan classifies the orphan and mdfreader reopens it fully. The
other three process-kill barriers apply to the existing small writer probe.

Dependency closure: WP1.07 scheduler depends on WP1.04/WP1.05; WP1.11
acquisition/DBC depends on WP1.04/WP1.07/WP1.02; full WP5.03 depends on
WP1.04/WP1.05/WP1.07/WP3.01/WP5.02. WP3.04 host PoC is ready through
WP5.01, while a production Capture adapter requires the approved acquisition
and Signal Store interfaces. WP3.08 host candidate work is permitted by
WP5.01/WP1.01, but its VCLP DAQ and calibration path lacks a runtime
transaction interface. Mandatory SystemLoggingProfile IDs/rates remain open
under GA-001; no provisional list is promoted to a product requirement.
WP5.03 now accepts a `clock_step` scenario fault, records prior/new node-local
source timestamps and keeps virtual event time monotonic. Reboot resets the
offset. The 11 Virtual ECU host tests pass, including fixed-seed replay and
invalid offset rejection. No Store quality propagation is asserted.
WP3.08 now exports a deterministic map derived from the canonical Catalog,
including generation, Catalog SHA-256, virtual addresses and capabilities.
Reordered declarations preserve the map hash; changed Catalog content changes
it. This is a preparatory A2L input, not a VCLP XCP runtime/client test.

Next dependency-ready tasks: (1) WP1.04 selective regions and source-failure
integration; (2) WP1.07 deterministic host scheduler and bounded queue
semantics; (3) WP1.11 DBC golden vectors after those gates; (4) WP5.03
native SDK app runner after scheduler contract; (5) WP3.04 approved Capture
adapter after acquisition; (6) WP3.08 VCLP scalar read-only endpoint;
(7) WP3.08 A2L generation/hash and independent client; (8) WP5.01 hosted
Linux/Windows CI. Hardware-only G2/target durability/HiL verification
remain separate. No approved architecture or acceptance text was changed.
Open specification decision: GA-001 identifies SystemLoggingProfile categories,
but its exact channel IDs, sampling periods and event classes have not been
approved. No new ABI/AMP/IPC/RT or distributed-calibration decision was made
in this run. Physical G2, SSD power cut, target WCET/RAM and HiL evidence
remain outstanding.

Executed from `VCLP/` for this continuation:

```sh
python validate_plan.py
/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python tests/mdf/stream_profile.py --channels 1024 --rate-hz 2000 --duration-s 60 --can-frames-per-bus-s 250 --output out/mdf-stream/four-bus-60s.mf4
/workspace/.vclp-poc-venv/bin/python tests/mdf/verify_stream.py out/mdf-stream/four-bus-60s.mf4 --channels 1024 --rate-hz 2000 --duration-s 60 --can-frames-per-bus-s 250
/workspace/.vclp-poc-venv/bin/python tests/mdf/stream_profile.py --channels 1024 --rate-hz 2000 --duration-s 60 --can-frames-per-bus-s 5000 --output out/mdf-stream/four-bus-20k-60s.mf4
/workspace/.vclp-poc-venv/bin/python tests/mdf/verify_stream.py out/mdf-stream/four-bus-20k-60s.mf4 --channels 1024 --rate-hz 2000 --duration-s 60 --can-frames-per-bus-s 5000
python -m unittest discover -s tests/virtual_ecu -v
python -m unittest discover -s tests/standards -v
```

Results: plan validator pass; Linux host 12/12 pass; MDF 14/14 pass;
writer and full independent read pass. Build artifacts remain under ignored
`out/`/`build/`; only small JSON evidence is committed.

## Earlier continuation 2026-12-08 (historical snapshot)

Branch `vclp-development`; latest clean verified implementation commit
`af07b7f` before the final status/evidence commit. M00 remains in progress.
No full work package or target gate is
accepted. The 2026-12-07 sections below are historical snapshots.

Clean source commit `af07b7f` passed
[host CTest 12/12](WP5.01-host-linux-run008.json),
[MDF 9/9](WP3.04-mdf-tests-linux-run008.json) and the
[Signal Store benchmark](WP1.04-host-benchmark-linux-run008.json).
The host and MDF reports both record a clean working tree at that commit.
The host benchmark measured 4,194,304 reserved slot bytes and 10,000
Publish/Read pairs with zero observed `new`/`new[]` calls; elapsed host time
is in its JSON report and is not a target latency guarantee.

| Work package | Implementation incomplete | Hardware-independent acceptance satisfied | Physical hardware verification pending | Fully accepted |
| --- | --- | --- | --- | --- |
| WP3.04 | Approved mandatory SystemLoggingProfile, production capture source, calibration history and production writer remain | Standard CAN layout, four process-kill commit barriers, and a 60-second synthetic mixed profile through a bounded two-block Capture-to-Writer queue passed independent full read; queue-full fault is explicit | SSD power-cut/durability, target throughput and real input | No |
| WP1.04 | Selective timing/history regions, full override manager and real source-failure integration remain | Host capacity/owner/type, coherent reset/quality snapshots, explicit replacement view and [10,000-pair host benchmark](WP1.04-host-benchmark-linux.json) pass with zero observed `new`/`new[]` calls | Target allocation/blocking/WCET, RAM and real CAN source failure | No |
| WP5.01 | Windows clean build and hosted CI registration remain | Linux host runner and per-case MDF runner pass; missing dependency case produces a failure report | No target claim | No |
| WP5.02 | Verified physical HiL adapter remains | RUN-001/002/003 host results pass, including BLOCKED without fixture | Board/fixture | No |
| WP3.08 | VCLP DAQ, A2L/CDF, page switch and calibration transaction adapter remain | Pinned upstream XCPlite 21/21, Catalog-bound mapping host tests and isolated Rust 1.90.0 [xcpclient build and 85/85 tests](WP3.08-xcpclient-evaluation.md) pass; upstream-only `c_demo` localhost DAQ/scalar/page-switch tests passed with seven unavailable measurement objects; curve/map/CDF and VCLP interop remain unverified | Target endpoint/RT budget | No |
| WP5.03 | Native SDK app, scheduler and Engineering integration remain | Three-node foundation, exactly four total RT user cores, virtual time/fault replay, session-bound wire adapter and [seeded scenario runner](WP5.03-peer-fault-linux.json) host tests pass | Target WCET/network behavior | No |

The [queued mixed writer report](WP3.04-queued-mixed-linux.json) and
[independent full read](WP3.04-queued-mixed-verify-linux.json) share SHA-256
`64608ccb…990fbbc6`. In 60 s the synthetic producer submitted 122,880,000
user samples plus quality, 180 standard CAN Bus Event frames, 60 dataset
events and 600 provisional system samples. Queue capacity was 2, peak depth
1, rejected blocks 0. Writer wall time was 60.722 s, CPU 2.427 s, peak
RSS 155,924 KiB and file size 615,827,216 bytes. `mdfreader` checked every
sample and all auxiliary records. A separate injected writer stall filled
the queue; the CLI returned 1 and persisted an explicit failure JSON. This
is host synthetic ingestion, not hardware performance or the final mandatory
system profile.

Commands executed from `VCLP/`:

```sh
/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
/workspace/.vclp-poc-venv/bin/python tests/mdf/stream_profile.py --channels 1024 --rate-hz 2000 --duration-s 60 --output out/mdf-stream/queued-mixed-1024.mf4
/workspace/.vclp-poc-venv/bin/python tests/mdf/verify_stream.py out/mdf-stream/queued-mixed-1024.mf4 --channels 1024 --rate-hz 2000 --duration-s 60
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py
python ci/run_signal_store_bench.py
```

Observed: MDF suite 9/9 pass; host CTest 12/12 pass; the linked
Signal Store benchmark records its exact host time and zero allocation
delta. Final clean regression evidence is linked above. No
architecture or acceptance criterion changed. Next dependency-ready work:
real Capture adapters with explicit source/boot identity, approved mandatory
profile once its list/rates are specified, WP1.04 selective regions and
override manager, and WP3.08 XCP/A2L/CDF interoperability after choosing
tooling and validation semantics. WP5.03 full acceptance remains gated by
WP1.07 and native SDK runtime integration.

WP3.08 tooling note: `cargo build --locked --release` for the pinned external
`xcpclient` failed under Rust 1.85.1 because locked A2L/registry crates need
Rust 1.88–1.90. An isolated `cargo +1.90.0 build --locked --release` succeeded,
`xcpclient --version` returned 4.2.0, and upstream client tests passed 85/85.
No product dependency or XCP
interoperability claim follows from that build.
An upstream-only localhost client/server test subsequently parsed the
generated A2L and recorded 9,329 DAQ events with zero reported packet loss;
its calibration variables were missing, so calibration/page-switch remain
unverified in that demo. A second upstream `c_demo` run exercised scalar
calibration and RAM/FLASH page switching, with seven unavailable measurement
objects; no VCLP or curve/map/CDF acceptance follows. See the
[full evaluation](WP3.08-xcpclient-evaluation.md).

WP5.03 continuation: `python simulation/virtual_ecu/run_scenario.py
simulation/virtual_ecu/scenarios/peer_fault.json --seed 42 --out
out/sil/peer-fault.json` produced a 15-entry trace with SHA-256
`8a897aee…a8e800bb` on commit `8573114`. The suite reruns the same scenario
twice and checks identical traces; a different seed changes the trace.
Link loss yields an explicit gap, a later packet is delivered, reboot changes
the boot identity, and a stopped peer skips its task. Invalid scenarios
produce a machine-readable failure report. This is a host logical model,
not native SDK app or scheduler integration.

## Current extended session (2026-12-07; historical snapshots below)

Branch `vclp-development`; verified implementation commit `d43520c` before
this status/evidence update. Milestone M00 is still in progress. This section
supersedes earlier snapshot wording below; no complete WP or gate is claimed.

Final clean [host evidence](WP5.01-host-linux-run006.json): 12 pass, 0 fail,
0 skip. Final clean [MDF evidence](WP3.04-mdf-tests-linux-run006.json):
7 pass, 0 fail, 0 error, 0 skip. Both reports record source commit
`d43520c` and an empty working-tree change list.

| Work package | Implementation | Hardware-independent acceptance | Physical verification | Fully accepted |
| --- | --- | --- | --- | --- |
| WP3.04 | Incomplete: capture queue, approved mandatory profile, calibration checkpoint history and production writer remain | Standard MDF4 CAN Bus Event probe (0/8/64 bytes) independently readable; paced mixed 1,024 × 2 kHz × 60 s writer and full independent read passed with concurrent synthetic Raw CAN/events and provisional system channels; four process-kill commit barriers classified | Power-cut/SSD behavior, target throughput and production capture missing | No |
| WP1.04 | Incomplete: selective regions, override manager, boot-ID/capture adapter and REG-07 integration | Host capacity/owner/type, coherent sequence-reset snapshots, timing and explicit replacement view pass as detailed in [criterion review](WP1.04-acceptance-review.md) | Target RAM/atomicity/WCET/blocking and real CAN source failure missing | No |
| WP5.01 | Linux verification runner and separate MDF case runner implemented | INF-001 Linux and INF-002/003 host tests pass; missing MDF libraries produce a nonzero exit and per-case error evidence | Windows clean build and hosted CI registration missing; no target claim | No |
| WP5.02 | Host manifest runner implemented; no physical fixture adapter | RUN-001/002/003 host tests pass, including BLOCKED for missing HiL | Physical HiL adapter/board missing | No |
| WP3.08 | Catalog-bound XCP virtual-address mapping exists; no DAQ, A2L/CDF runtime or calibration transaction adapter | Pinned XCPlite upstream host suite previously passed 21/21; mapping test passes | Target endpoint/RT budget missing | No |
| WP5.03 | Deterministic three-node Virtual ECU foundation and ICD-04 receiver adapter implemented; native app/SDK/scheduler integration missing | Seven host foundation tests cover virtual time, exactly four total RT user cores, replay, link loss, lifecycle isolation, CRC, sequence gaps and stale session blocking | No target WCET or physical networking claim | No |

WP3.04 [paced writer report](WP3.04-paced-fast-linux.json) and
[independent full read](WP3.04-paced-fast-verify-linux.json) share SHA-256
`97d6da5a…2bdaa8419`: 122,880,000 user samples and the same number of
quality samples checked, 615,799,848 bytes, 60.976 s writer wall time,
2.615 s writer CPU, 155,360 KiB peak writer RSS, and 0.000868 s maximum
batch-start lateness. This is a paced synthetic writer without a capture
queue or simultaneous CAN/events; it cannot complete MDF-002. The exact
SystemLoggingProfile channel list/rates remain open as a GA-001 design detail,
so MDF-001 mandatory-channel acceptance is also pending.

The newer [mixed writer report](WP3.04-paced-mixed-linux.json) and
[full independent check](WP3.04-paced-mixed-verify-linux.json) share SHA-256
`231edd11…34b2d98a7`: the same 122,880,000 user and quality samples plus
180 standard CAN Bus Event frames, 60 dataset events and 600 provisional
system samples. The 60-second run took 60.892 s wall time, 2.812 s writer
CPU, 155,348 KiB peak writer RSS, produced 615,827,216 bytes and had
0.005722 s maximum batch-start lateness. It remains a synthetic paced writer,
not an external-source sustained capture or an accepted mandatory profile.

Executed from `VCLP/` for the new work:

```sh
python validate_plan.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python ci/run_mdf.py
/workspace/.vclp-poc-venv/bin/python tests/mdf/stream_profile.py --channels 1024 --rate-hz 2000 --duration-s 60 --output out/mdf-stream/fast-1024.mf4
/workspace/.vclp-poc-venv/bin/python tests/mdf/verify_stream.py out/mdf-stream/fast-1024.mf4 --channels 1024 --rate-hz 2000 --duration-s 60
/workspace/.vclp-poc-venv/bin/python tests/mdf/stream_profile.py --channels 1024 --rate-hz 2000 --duration-s 60 --output out/mdf-stream/mixed-1024.mf4
/workspace/.vclp-poc-venv/bin/python tests/mdf/verify_stream.py out/mdf-stream/mixed-1024.mf4 --channels 1024 --rate-hz 2000 --duration-s 60
PATH=/workspace/.vclp-venv/bin:$PATH ctest --test-dir /workspace/.vclp-xcplite-build --output-on-failure
```

Latest executed outcomes before this status update: validator 3 PASS
diagnostics; host CTest 12/12 pass; MDF suite 7/7 pass; paced writer and
full independent read pass; pinned XCPlite upstream CTest 21/21 pass. A clean final run and machine-readable reports
are linked above. An intentional `python ci/run_mdf.py` run outside the pinned
venv exited 1 and recorded four import errors with missing dependency versions;
the pinned run then passed 7/7. No architecture or acceptance
criteria changed. Exact blocked dependencies: WP1.07 needs the still-partial
WP1.04 runtime contract; complete WP5.03 also needs WP1.07, while its
explicitly permitted early foundation can advance. WP3.05 and WP3.12 require
production writer/session contracts absent from WP3.04.

Recommended next dependency-ready work: bounded capture queue and external
Raw CAN/event source ingestion for WP3.04; WP1.04 selective regions and source-failure
integration; WP3.08 foreign XCP/A2L/CDF interoperability after choosing and
pinning suitable tooling; WP5.03 host SDK/wire adapters after prerequisite
contracts are reviewed. Do not equate any host result with four dedicated
target user cores or the 500 µs contract.

## Extended session closeout (2026-12-07)

Verified source HEAD: `c6e70d1` on `vclp-development`; the final status/evidence
commit follows this source revision. Current milestone: M00 foundation in
progress. No whole work package has all acceptance evidence.

Final clean [host evidence](WP5.01-host-linux-run005.json) on `c6e70d1`:
11 pass, 0 fail, 0 skip; working tree clean before evidence capture.

- WP5.01 partial: the host runner records per-case JUnit outcomes and hashes
  JUnit plus all four host executables. The [machine-readable clean run](WP5.01-host-linux-run004.json)
  has 11 pass, 0 fail, 0 skip and three successful build/test steps.
- WP5.02 partial: manifest-runner reports include source commit, runner schema
  version and host Python/platform versions. RUN-001/002/003 pass on Linux;
  a physical HiL adapter remains blocked by unavailable board/fixture.
- WP3.04 partial: both MDF-001/002 channel-count and timestamp shapes were
  generated and fully read independently. The 32,768 × 1 Hz profile had
  1,966,080 user samples, 23,725,576 bytes, 561,124 KiB peak RSS;
  the 1,024 × 2 kHz profile had 122,880,000 user samples, 615,799,848 bytes,
  1,219,484 KiB peak RSS. These are offline synthetic writes, not sustained
  ingest. Mandatory channels and concurrent Raw CAN/events were not included;
  MDF-001/002 are not accepted. Standard CAN Bus Logging, interrupted writer
  commit and power-cut recovery remain open. The host segment scan now rejects
  malformed commit metadata and symlinked segments; this is not physical
  durability evidence.
- WP1.04 and WP3.08 remain partial at the previously recorded host evidence.
  WP1.04 now also stresses coherent value/sequence/quality snapshots across a
  source reset during concurrent read/publish; host CTest passes.
  WP5.03 remains dependency-blocked by WP1.07 and runtime contracts; no full
  Virtual ECU acceptance was attempted.

Executed from `VCLP/` after `ea8d7b4`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/mdf -p 'test_*.py' -v
/workspace/.vclp-poc-venv/bin/python tests/mdf/load_profile.py --channels 32768 --rate-hz 1 --duration-s 60 --verify-all --output out/mdf-benchmark/slow-32768.mf4
/workspace/.vclp-poc-venv/bin/python tests/mdf/load_profile.py --channels 1024 --rate-hz 2000 --duration-s 60 --verify-all --output out/mdf-benchmark/fast-1024.mf4
```

Results: validator 3 PASS diagnostics; host CTest 11/11 pass; MDF tests 4/4
pass. The two load runs passed with independent `mdfreader` verification;
their measurements are in the linked JSON reports above. No target-hardware performance, AMP/IPC, RT latency, PTP/PHC,
physical durability or independent Windows build was verified. No new
architecture decision was opened. Next dependency-ready work: standard CAN
Bus Logging plus independent-reader proof, interrupted writer recovery test,
WP3.08 XCP/A2L/CDF interop, and WP1.04 stress/target integration. WP2.01
board inventory awaits exact SKU/revision.

## Extended session queue (started at `f36f1dd`, 2026-12-07)

Ready or ready for an isolated host/design increment, subject to each WP's
remaining contract review:

1. WP5.01: include every built host executable and per-test result in persistent evidence.
2. WP5.02: make manifest runner evidence robust against skipped/blocked cases and nondeterministic log paths.
3. WP1.04: verify sequence, reset, quality and bounded snapshot behavior under stress.
4. WP3.04: run the 32,768-channel × 1 Hz / 60 s profile with independent reader and resource measurements.
5. WP3.04: run a bounded high-rate profile and establish the feasible 1,024 × 2 kHz / 60 s test method.
6. WP3.04: validate standard CAN Bus Logging with an independent reader.
7. WP3.04: extend segment scan with explicit recovery outcomes and corruption tests.
8. WP3.08: assess pinned A2L tooling and test Catalog mapping, CDF and XCP interoperability in isolation.
9. WP2.01: record exact candidate SKU/revision/source gaps without claiming hardware acceptance.

WP5.03 remains blocked for full acceptance by WP1.07 and other runtime
contracts; its deterministic host foundation can be designed after those
contracts are reviewed. The queue is a work selection list, not a pass claim.

## Extended session progress

- WP5.01: Host report now parses JUnit into explicit pass/fail/skip cases and
  hashes all built host executables. Linux run: 11 pass, 0 fail, 0 skip;
  artifact list includes `vclp_signal_store_reference`. Windows clean run and
  hosted CI registration remain open.
- WP3.04: MDF-001 and MDF-002 user-channel shapes were generated for 60 s of
  synthetic timestamps and every value/quality channel was checked with
  `mdfreader`. The [slow](WP3.04-load-slow-linux.json) and
  [fast](WP3.04-load-fast-linux.json) machine-readable reports contain the
  exact source commit, library versions, SHA-256, elapsed time, memory and
  size. Both are offline writes; mandatory system channels, Raw CAN/events,
  sustained ingest and hardware durability remain unverified. MDF-001/002
  therefore remain partial.

Initial date: 2026-12-06. Last host check: 2026-12-07. Baseline commit:
`4a071a2` on `vclp-development`; latest verified base before Run 002:
`4952672`.
Current milestone: M00 foundation in progress; M00 exit has not been verified.
This report records host evidence only. Manifest `status` and historical prose
are not treated as proof of work-package completion.

## Work-package assessment

| State | Work packages | Evidence / remaining work |
| --- | --- | --- |
| Complete | None | No entire WP has all required target and acceptance evidence. |
| Partial | WP5.01, WP1.01, WP1.02, WP1.04, WP1.05, WP3.01, WP5.02, WP3.04, WP3.08 | Host prototypes and acceptance tests exist for the foundation; exact gaps are listed in [host evidence](README.md). WP1.04 now has a fixed-slot host reference. MDF-001–004 and STD-001–004 remain open. |
| Ready for host work | WP3.04, WP3.08 | Continue their remaining host PoC and interoperability tests. |
| Ready for design only | WP2.01 | Board inventory can progress, but exact SKU/revision and physical evidence are missing. |
| Blocked or dependent | WP5.03, WP3.05, WP3.12 and remaining WPs | Prerequisite production contracts, implementations or hardware evidence are missing; inspect each manifest before starting. |

## Implemented functionality

- Host plan validator, pinned CMake/Ninja/Python/C/C++/Rust build and test entry point.
- Reference unified catalog descriptor validation, canonical catalog with 65,536 handles, source-key helper, ABI reference layouts, wire codec and deterministic test runner.
- Rebind now rejects empty name, owner and source key before creating a descriptor; identity and aliases remain unchanged on valid rebind.
- WP3.04 bounded MDF 4.2 writer/independent-reader probe checks two rate groups, explicit quality, integer source timestamps, custom raw CAN payloads and dataset events; this is not a production writer or standard CAN Bus Logging proof.
- WP3.08 XCPlite candidate builds on the host. A host-only Catalog-to-XCP virtual-address mapping rejects stale generations and unauthorized capabilities; no network adapter or value access exists yet.
- WP1.04 fixed-slot C++ host reference validates capacity, owner and type, and coherent concurrent snapshots. 65,536 slots reserve 4,194,304 bytes on this host; target guarantees remain open.
- Run 002 added derived age/latency/STALE/TIME_UNCERTAIN semantics with explicit source and domain provenance. The original published value and quality remain unchanged.
- Run 002 added a Linux MDF segment commit/scan probe with checksums and explicit orphan/open/missing/mismatch states. This is limited crash-injection evidence, not a power-cut or SSD durability result.
- Run 003 rejects duplicate/backward source sequences within an epoch/catalog generation, accepts 32-bit wrap, and allows explicit SOURCE_RESET; rejected publications preserve the last snapshot.
- Run 003 requires both generation and Catalog hash when resolving host-only XCP virtual addresses; an unchanged generation with changed Catalog content is rejected.
- Run 003 instruments 1,000 Signal Store Publish/Read iterations after initialization and observes zero host `new`/`new[]` calls. Target fast-path allocation and blocking guarantees remain unverified.

## Commands executed in Run 001

From `VCLP/`:

```sh
python validate_plan.py
PATH=/workspace/.vclp-venv/bin:/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo python ci/run_host.py
/workspace/.vclp-poc-venv/bin/python -m unittest discover -s tests/mdf -p 'test_*.py' -v
cmake -S /workspace/.vclp-xcplite -B /workspace/.vclp-xcplite-build -G Ninja -DXCPLITE_BUILD_TESTS=ON -DCMAKE_BUILD_TYPE=Release
cmake --build /workspace/.vclp-xcplite-build
ctest --test-dir /workspace/.vclp-xcplite-build --output-on-failure
```

Plan validation: 3 PASS diagnostics, covering planning structure, GA-002
references and AR/tranche references. Host runner: configure and build passed;
CTest **11/11 passed** on Linux x86_64 after adding the signal store reference. The report and JUnit output for this
run are generated under ignored `out/host/`; they are not target-hardware
evidence. The MDF probe suite passed **3/3** after the segment scan tests, and the isolated upstream
XCPlite suite passed **21/21**; upstream A2L tool test was not registered.
The first runner attempt without the provisioned tool PATH failed
because `cmake` was missing; a second attempt without `RUSTUP_HOME` failed
because the default home directory was read-only. The complete command above
then passed.

## Open decisions and hardware verification

No architecture change was made in this run. Physical memory layout, BSP/ABI,
pinmux, independent A7 runtimes, CAN timing, PTP/PHC and board-specific
interface concurrency remain unverified. See [P1 blockers](../../hardware/p1/BLOCKERS.md).

## Recommended next work

1. Extend WP3.04 to full MDF-001–004 load, raw CAN/events and crash/recovery tests; review production writer licensing.
2. Extend WP3.08 to VCLP catalog mapping and independent XCP/A2L/CDF interoperability tests.
3. Advance WP1.04 Signal Store after the WP1.01/1.02/1.05 contracts are reviewed; measure RAM and instrument the target fast path separately.
4. Resume WP2.01 inventory when exact boards and carrier revisions are known.

## Native Capture integration increment

**PARTIAL — authored native commit Capture is connected and independently
read back.** The authorized native ProjectProcess now starts Capture on one
actual task publication origin. At the successful native commit callback,
`HostProfileB` maps output slots into admitted Catalog selection order and
publishes complete binary Profile A rows through preallocated bounded blocks.
The writer runs outside the cyclic callback. Block depth is admitted from 1 to
64, with a 512 KiB maximum row. No Python `Observation` objects are constructed
for this recording path. The Python recorder remains the default.

The first mdflib integration attempt revealed a real record-contract defect:
Capture emitted 64 metadata bytes while the Profile A writer layout reserved
60 bytes, overrunning the fixed row and shifting the scalar. Serialization now
uses the contract's `u32 SourceSeq`, `u32 LostBefore`, and `u32 RevisionRef`
fields; values whose source sequence does not fit are explicitly rejected.
The corrected Q2 path produced 3 native authored commits (70 bytes each), with
3 accepted, 0 lost, an admitted four-block / 280-byte pool and high-water of 2,
commit sequences 1–3, timestamps 100000–300000 ns, values 285/5/7 and quality
1. Pinned mdflib commit
`2eabc2b3ac89b4bf41d65dc0416ae1d34f1c1f16` wrote the captured bytes; an
independent `mdfreader 4.8.1` read back Commit, CaptureNs, App.Output and
App.Output.Quality exactly. The focused 14-test Capture/session/authored
regression passed in 15.731 seconds. An additional focused run fed bytes from
the actual authored `ProjectProcess` Capture FIFO into the pinned writer and
independently read back the same commit sequence, values (4/6/8), and quality;
it passed. After merging the latest capacity and
hardware baseline, the broader 26-test authored acquisition, logging, Capture,
session and Engineering regression passed in 60.626 seconds. Plan and policy
validation, structured Calibration checks, the release build, and the
independent MDF readback passed.

**MDF-001/MDF-002 remain OPEN; the new Capture delta is not Q3-qualified.** This is a short functional connected
test, not a paced 60-second capacity qualification. Authored direct Capture
currently admits one coherent task group; multi-group fanout and Profile B
authored integration are outstanding. The existing authored Acquisition
Manager remains bounded to 4,099 source slots and 8,192 queue cells, and no
32,768-channel authored multi-producer source was exercised. Mandatory Core,
CAL-D and raw CAN co-recording through this new route is also unverified.
Therefore no exact MDF-001 or MDF-002 sample-count acceptance is claimed.
The recorded Q4 attempts on baseline `88ee6e05f4f45476257ef94dd72706047dc868dc`
show MDF-001 failed at writer queue loss: 98,304/1,966,080 were transported
and 65,536 were independently verified, with 9 dropped windows. MDF-002
failed its wall deadline after transporting and verifying only 2,241,536 of
122,880,000 offered values (1.094 logical seconds). Its internally complete
prefix does not satisfy the 60-second requirement. Those full-target attempts
use the previous authored data path, not this new native Capture path; the
machine-readable source is `authored-production-capacity-linux.json`.

The first Q3 attempt stopped at its dependency preflight because the two independent pinned environments were unavailable. The exact FL and MDF/Qt pins were then provisioned separately in temporary `/dev/shm` environments without changing requirements. A subsequent complete pinned run passed on `2e7acce3dcb6a3a78bed951314f0025d33758216`; see [native data plane Q3 report](fl08-native-data-plane-q3.json). The prior baseline Q3 result remains historical and is not substituted for this run.

## Native authored paced capacity (2026-12-22)

Commits `ebd2d7f2` and `b6b7ef87` connect an explicitly paced native ProjectHost run to the existing bounded Capture blocks and pinned native MDF writer. A native commit is captured at commit time; Python receives one run summary instead of serialized per-sample rows. Q2 focused tests passed (3 tests, 10.773 s). The complete Q4 user-data profiles were attempted through this path and independently read back: MDF-001 verified 1,966,080/1,966,080 user samples; MDF-002 verified 122,880,000/122,880,000. Both had zero Capture loss and exact per-channel sample counts.

These are **not full acceptance passes**: both sessions are `INCOMPLETE` / overall `FAIL` because System Core is unavailable and Raw CAN is not admitted/offered on this authored path. Authored Profile B, native independent Measurement/Telemetry fanout and full mandatory stream integration remain absent. The Q4 measurements, exact toolchain, pool/CPU/RSS/drain details, latency counts and evidence boundaries are recorded in [native authored capacity evidence](native-authored-full-capacity-linux.json). A bounded 50 us monotonic spin guard reduced MDF-002 periods late by at least one period from 16,345 to 5,120; target timing is unqualified.

Pinned Q3 regression **PASS** on the exact evidence revision `2e7acce3dcb6a3a78bed951314f0025d33758216` (346.365 s; FL01–FL07, central with/without Function Library, 16 suites, admission and selective REG-14). This is test coverage, not a full WP acceptance claim. Python remains the reference/default recorder. Physical AMP/Ethernet, ARM, WCET and target storage qualification remain open.

## Authored native System Core provider increment

**PARTIAL / Q2 PASS.** The native authored ProjectRuntime now exposes accepted CAN RX counters from its own four-bus ingress path with its native boot identity and deployment generation. `ProjectProcess.core_counters()` checks the response boot against the current owner and rejects malformed or stale owner context. The existing `core_samples` materializer and `NativeCore` writer are reused; authored primary group sessions now enable that writer at the approved 1 Hz cadence. The provider test observed bus 0 at zero before ingress and one after a native accepted frame. MDF readback confirmed System Core fields and retained invalid quality for an unavailable CPU provider. Three focused Engineering tests passed in 14.473 s; plan, policy, structured Calibration, py_compile and diff checks passed. See [machine-readable evidence](native-system-core-authored-linux.json).

This increment does not close System Core or G5. The ProjectProcess provider is not connected through every NativeSession owner adapter, and CPU/RAM/scheduler/IPC/storage providers remain unavailable and explicitly invalid. Existing System Core/MDF and user-data qualification evidence is preserved; Q3 was not rerun for this scoped increment.

## Repository hygiene and maturity classification

Housekeeping on `vclp-development`: seven fetched remote branch tips were verified as ancestors with no unique commits and deleted; `vclp-development-support` was retained because two support CI workflows still target it. `main`, `MCU_Sim` and `vclp-development` remain. The component ownership/maturity register is [component-classification.md](../component-classification.md); it separates maturity from qualification and preserves the native recorder as candidate and Python as default. The native data path’s Q3 scope and incomplete mandatory-stream result remain unchanged.

## Connected authored System Core correction

**Q2 PASS, partial provider coverage.** The connected regression had been reading invalid System Core RX channels because `LocalProjectHost.core_diagnostics()` bypassed the native owner provider and materialized from an empty map. It now reuses `sample_runtime_core()` with the active ProjectProcess, plus existing writer loss/committed-byte counters. The owner returns four accepted-RX counters independent of DBC matching, boot identity and deployment generation; boot is fenced to the active ProjectProcess. The focused connected MDF regression now verifies valid RX counter quality/value and still verifies invalid quality for an unavailable CPU metric. Two tests passed in 11.095 s; py_compile, plan, policy, structured Calibration and diff checks passed. See [connected provider evidence](native-system-core-connected-authored-linux.json). Unsupported Core providers remain invalid and this is not complete mandatory Core/G5 acceptance.

## Authored native Raw CAN producer connection

**Q2 PASS through authored native ingress, existing NativeCanSession, native writer and independent MDF readback.** Authored `ProjectRuntime` now sends accepted ingress frames to the existing `HostRawCan` producer independently of DBC decode matching. The existing NativeCanSession start/stop control protocol is supported by ProjectProcess. A focused test captured an unmatched ID 900 frame through NativeCanSession and independently read its exact ID and `0xAB` payload from raw MDF, confirming recording independent of DBC matching. Two targeted Core/Raw/Engineering tests passed in 13.342 s with plan, policy, structured Calibration, py_compile and diff checks. Evidence: [authored native Raw CAN](authored-native-raw-can-linux.json). Combined native user Capture + System Core + Raw CAN + CAL-D operation under writer/storage failure remains open; this is not full mandatory-stream acceptance.

## Integrated authored native session

**PARTIAL / Q2 PASS.** Commits `31b57d91`, `0a219cb5`, `420f7618`, `7332035d` and `016b17ef` advance the normal authored recording path. The common `NativeSession` now pins authored stream context and CAL-D event generation to the actual ProjectProcess boot/deployment generation and fences subsequent System Core provider samples against that identity. Session identity is also attached to the shared stream context and System Core recovery index. Authored CAN ingress now preserves valid zero-length frames as DLC 0 and rejects noncanonical CAN-FD lengths before changing counters or capture.

One connected NativeSession test independently verified the authored user MDF values/quality, System Core bus RX count/quality, Raw CAN IDs and payload lengths (including an unmatched DBC ID and zero-length frame), and a CAL-D checkpoint whose event generation equals the owner generation. The same test checked consistent recording-session identity in the capture plan and Core index. The test resolver accepts `VCLP_NATIVE_PROFILE_B_WRITER` / `VCLP_NATIVE_CAN_WRITER`, then checks the normal build/output locations and system temporary directory by executable name; no production executable path is hard-coded. Three focused Capture/session tests passed on `016b17ef` in 12.448 seconds. See [integrated native session evidence](integrated-native-session-linux.json).

The broader local-project suite was attempted earlier but stopped when its existing 62-second retention admission case found only 16 MB available on the shared filesystem; its required preallocation was not reduced. Q3 was not rerun. Native Measurement and Telemetry fanout, authored asynchronous Profile B multi-group capture, calibration change history in this combined scenario, and writer-failure/restart isolation remain open. The product path and full G5/MDF-001/MDF-002/REG-14 acceptance therefore remain partial.

The existing connected loopback Engineering regression also passed on this source (`test_authored_catalog_calibration_measurement_and_recording_over_loopback`, 9.448 s), covering its authorized calibration, Measurement, recording, disconnect/reconnect, download and independent MDF checks. It is evidence for the existing Engineering service workflow, not evidence that native binary Measurement/Telemetry fanout is complete.

Two additional existing host regressions passed (14.263 s): ingress/raw capture between releases at two periods, and three native applications exchanging commits at distinct periods. They demonstrate reusable authored scheduling and ingress behavior, but they still use the existing Host service/capture path and do not close native Profile B or binary consumer fanout.

Commit `9922c522` closes a Raw CAN status-accounting gap: terminal loss now marks the common NativeSession incomplete, as do row loss, writer exit, and publication error. The focused loss-classification and connected MDF tests passed (2 tests, 4.807 s); no full-suite qualification is claimed.

## VCLP-INT-002 — Native consumer lifecycle and Engineering recording

**Q2 focused integration PASS; acceptance remains partial.** Commit
`9b976176d0874d2a97c2815c1d155c490331c914` addresses the review findings in
the retained VCPB v1 bridge. `core_diagnostics()` preserves the existing
System Core sample list; publication diagnostics are exposed in separate Host
status metadata. Native publication selection is admitted by actual producer
with the existing 64-observation VCPB limit and 256-slot union bound. Receiver
source ownership is validated separately from the active subscription set, so
queued commits survive selection changes and are filtered only after source
validation. Transport detachment is nonblocking on the owner strand, with one
bounded retired endpoint slot and explicit terminal transport/loss status.
The authenticated Engineering `record-start` command now forwards a validated
native Profile A option subset; Python remains the default and arbitrary paths
or native commands are rejected.

On that exact implementation revision, 10 binary/Acquisition tests passed in
8.163 s, five connected diagnostics/admission/lifecycle/multi-task tests passed
in 17.603 s, and the existing authored calibration/Measurement/Python-recording
reconnect/download test passed in 9.912 s with pinned `asammdf 8.8.35` and
`mdfreader 4.8.1` and independent MDF readback. The evidence is
[native-consumer-lifecycle-recording-linux.json](native-consumer-lifecycle-recording-linux.json).
The latter readback covers the existing Python recorder workflow; it does not
complete INT-001 T04.

**NativeSession MDF T04 and full Q3 are NOT RUN.** The pinned mdflib source/build
and native writer executables were absent, CMake/CTest were unavailable, and
the shared filesystem had about 14 MiB free. No substitute MDF implementation
or import-only MDF stub was used as evidence. Therefore the newly exposed
native recording control was tested for validation/forwarding, not for actual
native writer execution. WP3.09, WP3.10 and WP3.11 remain partial; INT-001 and
INT-002 are not closed. Full writer readback, integrated NativeSession stream
comparison, full suites and Q3 remain outstanding.

## VCLP-INT-003 — Authored asynchronous Profile B integration

**Q2 focused Host integration PASS; acceptance remains partial.** Commits
`75e09bd5`, `3b971b41` and `ab4f679c` connect the existing `HostProfileB` engine to actual
authored task commits. The engine now admits a bounded source-context table
using native `SourceIdentity` and publication generation, while retaining the
legacy reference-runtime overload and the existing Profile A/Profile B row
layouts. `ProjectProcess` resolves ordered Catalog slots to their actual task,
core and type. Authored ProjectRuntime group IDs 0–3 use independent existing
`HostRecordBlocks` pools; group samples use the existing logical service clock
and keep source timestamps and sequences attached to held values. The native
control boundary reports retirement drain completion so Engineering can wait
outside the owner strand. Authenticated start/add/stop/renew operations reuse
the existing recording commands and ownership checks. Python remains the
default recorder.

Focused verification on `3b971b41` passed: all 12 scalar types matched the
existing Profile B row layout over a direct C++ FIFO vector; an actual
Project-Builder native application with task owners 9, 32 and 33 fed a coherent
Profile A group and two overlapping periodic Profile B groups with independent
pools; source bits/timestamps/sequences matched authored observations; a
stalled and then closed optional reader produced bounded group-local losses
without stopping the healthy group; delayed sampling recorded one actual
attempt and explicit missed intervals without backfill. The existing authored
Capture/Publication checks, six VCPB Publication tests, four AcquisitionManager
tests, authenticated recording-command tests and the added parent-status
propagation test also passed, along with Python compilation, plan and policy
checks. Direct Profile A and Profile B FIFO evidence is not
NativeSession/MDF evidence.

**T07 NativeSession/MDF readback: NOT RUN.** The pinned native writer binaries,
`asammdf` and `mdfreader` environments were unavailable. The shared filesystem
had about 14 MiB free, so dependencies were not installed. No MDF API stub or
replacement writer was used as evidence. Focused non-MDF tests used import-only
symbols where module loading required them and did not invoke MDF APIs. The
structured Calibration checker passed its 31 criteria/vector/traceability
checks and C/C++ layout probes, then stopped because `rustc` is unavailable.
The full pinned Q3 regression was not run. See
[VCLP-INT-003 Profile B evidence](vclp-int-003-profile-b-linux.json).

WP3.02, WP3.04 and WP3.09 remain partial pending real `NativeSession`, native
writer, immutable session publication and independent MDF readback. WP3.10,
WP3.11 and WP5.03 remain partial; no full WP, G5, REG-14, REG-13 2 kHz or
physical acceptance is claimed.

## VCLP-INT-004 — Authored CAL-D and recording revision integration

**PARTIAL / focused Host artifact verification only.** Commit
`9ea54c496f87230b87ceacb4b25ec4002e8c4148` adds recording-dependent Dataset
preflight across the parent and every active authored group before candidate
registration or calibration activation. The preflight checks the immutable
Dataset digest, Catalog identity and each existing 32-entry native revision
dictionary. Only the parent reserves mandatory CAL-D capacity. Native authored
recording admission also reads back the currently active native revision before
writing an initial checkpoint.

Every completed native group now publishes an immutable segment plan. A child
Profile B plan contains its typed start-Dataset checkpoint and a bounded index
interval into the parent CAL-D history. `resolve_calibration` validates the
child manifest, parent session identity, parent manifest and immutable parent
segment plan, verifies the parent event history and Dataset artifacts, then
reconstructs the child's start and in-interval effective checkpoints. Child
groups do not create a second mandatory CAL-D writer. Child Profile A
completion no longer treats parent-owned System Core as a missing local stream.
The existing multi-group R05 runner now checks parent and child histories plus
corrupted-parent-plan rejection.

On exact source revision `9ea54c496f87230b87ceacb4b25ec4002e8c4148`, the new
stdlib-only revision-admission and parent-history tests passed, as did the
existing calibration restart test (3 tests, 0.017 s). Python compilation,
`validate_plan.py`, `ci/check_policy.py`, and `git diff --check` passed. The
structured Calibration checker passed its 11 numeric vectors and 31 acceptance
traceability checks, then could not complete its Rust layout probe because
`rustc` is unavailable.

**Actual authored A→B→A, mixed-rate FIFO, child MDF and independent NativeSession
MDF verification are NOT RUN.** The bounded environment preflight found about
13 MiB free, no CMake/CTest, no `asammdf` or `mdfreader`, no existing native
writer executable/build, and no generated `build/host` authored fixture. The
existing R05 multi-group command therefore stops at import with
`ModuleNotFoundError: asammdf`. No MDF stub, replacement writer, dependency-pin
change or reduced-capacity workaround was used. The existing actual authored
multi-task and NativeSession suites were not reported as passing. T01–T07 and
full WP3.02/WP3.04/WP3.06/WP3.07/WP3.09 acceptance remain partial pending the
pinned native application/writer environment and independent MDF evidence.
See [INT-004 evidence](vclp-int-004-authored-calibration-recording-linux.json).

## VCLP-INT-005A — Autonomous authored native owner

**PARTIAL / focused Linux Host functional pass.** Commit
`168d0cde9ff8d7bc0e17ba2a6957929858a72ff6` corrects the child startup
checkpoint tuple handling and reconstructs closed child calibration history
from the manifest-checksummed final parent plan. The focused history tests
pass for early parent segment rotation followed by later activation events,
unsegmented parent recording, corruption rejection and the actual
NativeSession checkpoint-construction helper.

Commits `97f5511fb60f2758c7a95797f10e691926f21ddb` and
`d7bdd348333839ace6cc23a576a64eccb841da5e` add an explicit trusted
local autonomous launch mode to the existing authored ProjectRuntime. Its
single owner strand advances the existing scheduler using monotonic deadlines;
the existing finite `paced-run` and manual stepping modes remain unchanged.
The ProjectRuntime also schedules admitted Profile B groups on independent
absolute monotonic deadlines, including 500,000 ns intervals. CaptureNs is
mapped from the native owner clock, while capture timing/lateness and owner
release timing are reported separately. Python's HostService now manages the
owner and drains consumers without issuing per-release `frame` calls or
per-capture `capture-group-sample` calls. Initial Dataset verification and the
first valid native publication are checked after the admitted startup RX input.
Manual release is rejected while autonomous execution is active.

The actual Project Builder test verified a native application over about
253 ms: 127 owner ticks, zero owner ticks missed, maximum observed owner
dispatch lateness 1.08 ms. During about 150 ms, a requested 500 us Profile B
schedule produced 313 scheduled captures, 308 accepted rows, two missed
deadlines, three initial unavailable samples and zero transport losses. The
8-block/592-byte pool high-water was one block. The source produced 78
distinct commit identities and all 308 captured rows retained held-value
provenance. A controlled stop fenced further releases and a second start was
rejected for the same owner process. Profile A and Profile B FIFO records were independently decoded
for row lengths, exact values, quality, timestamps, producer identities and
Dataset revision reference. The earlier millisecond-rounded poll produced
160 missed captures in the same profile; switching the owner loop to
sub-millisecond `ppoll` deadlines reduced that to a small measured count.
These are short soft-real-time Linux Host observations, not physical timing or
sustained qualification.

Verification on the exact native implementation revision included the actual
Project Builder smoke test, the autonomous owner/Profile A/Profile B FIFO and
HostService test, three calibration-history tests, plan and policy validation,
Python compilation and diff validation. The autonomous Python test required
import-only `asammdf`/Source names because this worker lacks pinned MDF Python
packages; it invoked no MDF API, and the compiled native project/owner and
Capture FIFOs were real. The ordinary no-shim test remains blocked by the
missing `asammdf` package. NativeSession/MDF readback, failure saturation,
full multi-client commissioning, Q3/Q4 and physical qualification were not
run. The structured Calibration checker passed its 11 numeric vectors and 31
acceptance traceability checks but could not run its Rust layout probe because
`rustc` is unavailable. See
[INT-005A evidence](vclp-int-005a-autonomous-owner-linux.json).

WP1.07, WP3.02 and WP5.03 remain HOST_PARTIAL. INT-005A is partial rather than
full WP acceptance. Remaining work includes pinned no-shim Engineering/MDF
regressions, independent MDF readback, stalled/closed consumer and control
channel failure tests, autonomous NativeSession lifecycle verification,
multi-task/multi-group calibration integration and all Target RT/WCET gates.

## VCLP-INT-005B — Autonomous native lifecycle and readiness

**PARTIAL / focused Linux Host functional pass.** Commits `c1e86f76`,
`c22fb216`, `25e64053`, `ce090ea3`, `ab64e147`, `797cea37` and `c3576889`
correct the autonomous Engineering service cycle, connect existing Raw CAN
commands to the native owner, retire coherent Profile A transports without
blocking the owner strand, service VCPB on FIFO readiness, report native clock
divergence and fresh source progression, adapt the existing capacity runner to
autonomous execution, and tolerate recording groups without optional parent
identity metadata. Existing scheduler, Capture, Raw CAN and publication
implementations remain in use.

Focused actual-native tests passed for authored autonomous execution and
Profile A/B FIFOs, Raw CAN DLC0/DLC8/DLC64 with matched and unmatched traffic,
closed-reader loss containment, capture retirement and same-task restart,
Measurement/Telemetry readiness servicing, and multi-task/multi-producer group
admission. Eleven Project Builder/Acquisition/VCPB tests passed at
`797cea37618e94b8c0ff4ac8500d24004461016c`; seven focused authored multi-task
and binary-format tests passed at `c3576889`. The native project and FIFOs were
real. Tests that imported MDF modules used import-only names solely to allow
non-MDF paths to load; no MDF API call or readback was counted as verified.

The autonomous capacity profile is now an option of the existing
`tests/sil/authored_capacity.py` runner, preserving the paced comparison. It
tracks actual elapsed acquisition time, owner execution/missed deadlines,
lateness, clock divergence, Capture attempts/losses, native CPU/RSS and drain
time. It retains the full MDF-001/002 offered-sample denominator. The runner
does not offer a Raw CAN workload: mandatory-stream status remains FAIL until
the approved companion stimulus is supplied and verified. Neither full 60 s
profile nor independent MDF readback was run in this worker because pinned
writers/readers and disposable storage were unavailable. See the
[INT-005B evidence](vclp-int-005b-autonomous-product-linux.json).

The actual 500 us Capture schedule, Profile A independent drain, autonomous
Raw CAN and VCPB lifecycle are functionally connected, but this is not
sustained qualification. WP1.07, WP3.02, WP3.04, WP5.03 and WP5.08 remain
HOST_PARTIAL. MDF-001/002, NativeSession MDF readback, no-stub pinned
regressions, sustained combined workload, mandatory Raw CAN profile, Q3/Q4,
and physical ARM/RT/WCET/CAN/storage qualification remain open.

## VCLP-PERF-002 — Optimized Host build and capacity isolation

Commit `2d6f6821` adds explicit reproducible Project Builder Host profiles:
Debug `-O0` remains the default and Release applies `-O2` to authored main and
auxiliary applications, `host.cpp`, and `project_runner.cpp`. Build results
include compiler identity, effective argv and executable SHA-256. The
autonomous owner now exposes accepted commit/value counters; the capacity
runner uses these for native Store measurements without Capture, supports
isolated FIFO/native-MDF/managed/product stages, collects cgroup CPU deltas,
and records writer process samples and artifact bytes. The native `ppoll`
timeout is based on a fresh monotonic sample. Autonomous Raw CAN ingress skips
the redundant time-query request and still uses the owner-returned timestamp.

The focused Builder/Device regression passed 19 tests and 2 subtests in
203.44 s with the existing pinned MDF writer paths. Scheduler and Signal Store
C++ checks passed; the latter completed 10,000 publish/read pairs with zero
allocation delta. Plan and policy checks passed. Structured Calibration passed
11 numeric vectors and 31 traceability criteria; its Rust layout probe could
not run because `rustc` is unavailable. Full Q3 was not run because CMake/CTest
are unavailable.

On the actual 1,024-channel/2-kHz authored workload without Capture, Release
raised the median accepted Store-value rate about 12.4% over Debug and lowered
median missed owner deadlines from 1,631 to 586. Against the previous full
MDF-002 baseline (74,989,568 values; 46,765 missed deadlines), two completed
60-second Release product runs independently verified 111,308,800 and
109,249,536 of 122,880,000 User values. Both had zero Capture losses; owner
logical progress was 54.35 s and 53.34 s respectively, with 11,305 and 13,313
missed deadlines. The second run drained in 0.772 s and produced 670,415,258
artifact bytes on tmpfs. Release improved verified User samples by 45.7–48.4%
and reduced missed owner deadlines by 71.5–75.8%, but MDF-002 remains FAIL.

Native MDF and managed 5-second Release stages had zero Capture loss and
drained in under 0.1 s. The separate Profile A FIFO diagnostic saturated its
64-block pool and reported 17 Release losses, so that reader path is not a
representative lossless product qualification. The observed dominant product
limitation is insufficient owner release/logical progress; the measurements do
not yet attribute a root cause to scheduler allocations, Store validation or
the writer. The full Raw CAN companion accepted 59,804 and 59,780 of 60,000
offered frames with zero Raw Capture loss. System Core still has unavailable
providers. MDF-001 was not rerun because MDF-002 did not reach its target;
REG-13, Host G5, Q3 and physical timing/storage remain open. See
[PERF-002 evidence](vclp-perf-002-optimized-host-linux.json).

Commit `f752261f` adds opt-in native dispatch timing sampled once per 64 owner dispatches; the default and official Q4 runs leave it disabled. Short instrumented Release runs measured 85.6 us average sampled dispatch duration without Capture and 257.9 us with management and Raw CAN, with a 4.19 ms sampled maximum in the combined run. The sample is scheduler `run_until` wall time including app callbacks and commit observation, not an internal root-cause split. These diagnostic measurements are recorded in the PERF-002 evidence.

The follow-up timing increment adds separately sampled native application-step,
accepted commit-observer and Profile A Capture durations to the same owner
counters, still sampled once per 64 dispatches and disabled by default. In a
5-second Release no-Capture run, 149 sampled app steps totalled 1.72 ms
(60.9 us max) and 149 commit observations totalled 11.38 ms (198.2 us max).
In a separate 5-second Release product+management+Raw CAN run, 144 sampled
steps totalled 2.01 ms (178.1 us max), 144 commit observations totalled
17.07 ms (2.20 ms max), and 141 Profile A submissions totalled 1.03 ms
(171.2 us max). This narrows the observed time to native commit observation
and its consumers in that sample, but is not a causal attribution of all
owner deadline misses; the short runs are distinct and sampled maxima are not
acquisition-window maxima. The official MDF-002 results remain tied to source
`2d6f6821`, where this optional instrumentation was disabled.

## VCLP-PERF-003 — Target-aware bounded work reduction

The host scheduler now retains lazily grown `pending` and `planned` scratch
vectors instead of constructing both on every `run_until`. The hard one-million
pending-release bound and all ordering/planning semantics remain unchanged.
The normal warmed 4-task cycle uses zero recurring heap allocations. The
reproducible 4-task benchmark source records 80,002 heap allocations over
20,000 baseline calls versus six total allocations in the optimized run (all
in its first release window, zero recurring after that). Warmed pending and
planned scratch is 1,192 bytes; release history retained capacity is another
680 bytes for the measured 17-release window. Three instrumented Host timing
runs had medians 3.46 ms before and 1.53 ms after, but broad run-to-run spread
overlaps; the allocation reduction is deterministic, while the wall-time
change is only Host characterization and not Cortex-A7/AArch64 timing.

`StoreReceiver::apply` detects strictly increasing slots during its existing
conversion pass and skips `std::sort` only for that established ordering.
Unordered and reverse-ordered commits retain the original sorting behavior;
duplicate slots remain rejected by `Store::publish_batch`. A focused regression
checks ordered/reversed input, duplicates, bad type/generation/owner and
all-or-nothing rejection. The existing runtime API and 10,000-pair Signal Store
tests also pass.

A same-build 1,024-slot, 1,000-commit `BatchRing`/`StoreReceiver`/Store
diagnostic measured medians of 101.05 ms before and 88.70 ms after (three runs
per revision), about 12.2% lower wall time on this Host. It transported and
accepted 1,024,000 values each run. Run-to-run spread remains visible, and the
result is neither ARM timing nor a full authored application measurement.

The [PERF-003 resource ledger](vclp-perf-003-resource-ledger-linux.json)
records fixed-width object sizes, logical source-level bytes, traversal and
atomic-operation counts, scheduler allocation/working-set results and static
Host disassembly. It does not claim cache/DDR traffic or dynamic instruction
counts. The [target capability matrix](vclp-target-capability-matrix-v1.json)
separates the observed x86-64 Host from documented RK3506B/RK3576 capabilities.
No ARM cross compiler, CMake/CTest or `perf` executable is available in this
environment. The 64-bit ARMv7 atomic implementation, actual Target instruction
selection, PMU/cache behavior and physical timing remain unverified. Store
atomic ordering and representation were not changed; the observed Host x86
`xchg` and locked version increments are documented as evidence for further
review, not grounds for an unproven memory-order weakening.

Two complete official MDF-002 Release/O2 product runs were then executed with
the pinned native MDF writers and independent readers on the exact source
revision `9af0453b266935eacc6c004d921f29ef1d47644e`. Both used 1,024 channels
at 2 kHz for a fenced 60-second wall-clock acquisition, the mandatory-stream
path and the historical four-bus 1,000-frame/s Host Raw CAN stimulus. Run 1
independently verified 110,851,072 of 122,880,000 User samples (90.21%); run 2
verified 108,909,568 (88.63%). Capture loss was zero in both. Owner logical
progress was 54.1265 s and 53.178 s; owner deadline misses were 11,752 and
13,643. Run 2 drained in 755.4 ms and produced 668,355,034 artifact bytes on
tmpfs. Raw CAN independently verified 59,864 and 59,776 of 60,000 offered
frames, with zero Raw CAN Capture loss. The mandatory System Core channel
definitions were present, but only 330/324 observations were valid and
3,850/3,780 were unavailable or invalid; mandatory-stream qualification
therefore remains open. Each run recorded one calibration checkpoint and two
lifecycle events. The exact second-run JSON is
[`vclp-perf003-mdf002-run02.json`](vclp-perf003-mdf002-run02.json); the
aggregate measurements and command are in the resource ledger.

The two-run PERF-003 mean was 109,880,320 verified User samples, 398,848
(0.36%) below the PERF-002 mean of 110,279,168. This does not demonstrate an
end-to-end product throughput improvement, and it does not identify a single
cause for the missed deadlines. The measured ordered-batch and scheduler
reductions remain useful bounded-work improvements, but the official workload
does not show that they resolve its producer-progress deficit. MDF-002 remains
FAIL; MDF-001 was not rerun. No CMake/CTest, ARM cross-build, physical timing,
or WCET qualification was performed. See the [PERF-003 resource ledger](vclp-perf-003-resource-ledger-linux.json),
[target capability matrix](vclp-target-capability-matrix-v1.json), and
[full second-run evidence](vclp-perf003-mdf002-run02.json).

## VCLP-CORE-001 — Native owner diagnostics and Linux Core providers

**FOCUSED AUTHORED HOST PASS — partial WP1.13.** Commit `5a453b77` adds a
bounded `core-snapshot 1` response on the existing ProjectProcess control pipe;
`da843591` carries the final generation/fault-state validation correction.
The legacy `core-counters` reply is unchanged. The versioned snapshot reads
actual owner boot, deployment generation, separate publication generation,
logical node, current lifecycle/fault state, owner dispatch counters,
autonomous ticks and skipped owner deadlines, per-logical-core scheduler
release/miss counters, four accepted native RX counts with their last source
timestamps, and the admitted task/core pairs. It is constant-size apart from
the bounded maximum of twelve project task/core pairs and does not scan the
Signal Store. Status metadata exposes the same validated snapshot separately
from the mandatory System Core sample list.

The shared `sample_runtime_core` path now uses actual node lifecycle,
task-bound logical-core deadline counters, and bus-owner-scoped native RX
counts. The RX counter increments after native ingress validation and before
any DBC-match requirement on the ordinary ingress path; the test includes an
unmatched frame. On the local authored owner, the connected NativeCore MDF
readback verified 11 valid channels: Node 0 State, Core 0 deadline misses,
four software-ingress RX counters, and parent-session Logging State, RFC-order
SessionId, Dropped, Committed, and FreeSpace. CPU/RAM, unbound node/core data,
and unsupported providers remained invalid. Logging Armed, Triggered,
PendingBytes, OldestRetained and ConfigGeneration remain invalid because the
current NativeSession boundary does not yet expose their approved semantics.

The Linux parent NativeSession now supplies actual session UUID bytes, active
recording state and `statvfs` available bytes to the existing NativeCore
writer. `NativeSegments` caches finalized User-segment bytes at commit, so the
1 Hz Core sample no longer stats every committed segment. `Committed` is
distinct from accepted Capture; the test observes zero finalized User bytes
before a segment commit. `PendingBytes` remains invalid rather than using
reserved buffer size. Provider and event-kind ownership is recorded in the
[System Core V1 provider register](system-core-provider-register-v1.json),
whose checker confirms all 76 channel UUIDs and 19 event code/name/UUID tuples
still match the frozen profile.

The focused command ran three tests: the actual authored native owner/RX and
independent System Core MDF readback regression, the Engineering status and
diagnostics regression before/during/after publication subscription, and the
NativeSegments cached-accounting test. All passed. The register check, plan,
policy, changed-file Python compilation and diff check passed. The structured
Calibration check passed its 11 numeric vectors and 31 traceability criteria;
its Rust layout probe could not run because `rustc` is unavailable. Machine
evidence: [CORE-001 provider increment](vclp-core-001-provider-increment-linux.json).

This does not close WP1.13. Only the local-owner provider subset above has
connected readback. Split-owner aggregation, independent real-monotonic 1 Hz
acquisition with a verified mapping from owner logical source time, most
Logging trigger/retention/config fields, the remaining physical/IPC/time/
power/storage providers, most mandatory event producers and empty-User-table
mandatory-only admission remain open. No target, physical, full-Q3 or
mandatory-stream acceptance is claimed.

## VCLP-CORE-001B — Expanded authoritative System Core providers

**FOCUSED HOST PASS; WP1.13 remains PARTIAL.** Commit `d3275e95`
connects the existing shared `sample_runtime_core` materializer to the Linux
Node 0 CPU/RAM provider, active NativeSession facts, cached finalized bytes,
actual active-volume state, local autonomous UNSYNC state, native owner task
and scheduler counters, and the existing four-bus VirtualCan diagnostics.
All simulated CAN TX/Error/Drop/State values are labelled as simulation and do
not claim physical controller measurements. Native RX counts are timestamped
at the authoritative owner snapshot, not at the last frame arrival. Node 1/2
OS resources remain unavailable instead of copying Linux metrics to them.

Autonomous System Core acquisition now has its own monotonic one-second
schedule, maps native owner and Linux source timestamps into the recording
clock using an explicit owner snapshot anchor, preserves source timestamps,
and counts missed intervals without backfilling. Manual/deterministic
acquisition remains on its existing logical time. A delayed actual authored
owner test independently read back three Core rows, including a missed
interval, monotonic CaptureNs, explicit local UNSYNC state and invalid first
CPU delta. The actual local authored NativeSession MDF test verified 29/76
channels with four-bus VirtualCan configured. A separate local autonomous
configuration verified 15/76. Actual RT-A and RT-B owner snapshots verified
separately retain node, boot, deployment generation, and task/core identities;
no unapproved cross-owner MDF clock merge is claimed.

The 37-test connected Engineering, authored multi-task, publication,
AcquisitionManager, provider and split-owner run passed. The plan validator,
policy checker, provider register checker, Python compile and diff checks
passed. Structured Calibration numeric and traceability checks passed, while
its Rust ABI-layout probe is NOT RUN because `rustc` is absent. Machine evidence
is [CORE-001B provider implementation](vclp-core-001b-provider-implementation-linux.json).

Open implementation dependencies include RT-node CPU/admitted-RAM providers,
physical CAN measurements, direction-specific IPC queue counters, synchronized
time epoch/uncertainty, several NativeSession logging fields, split-owner
clock-mapped Core aggregation, additional typed event producers, and
mandatory-only recording with an empty User selection. Unsupported channels
remain invalid. No physical target, full WP1.13, Q3, or mandatory-stream
acceptance is claimed.

## VCLP-CORE-001C — Mandatory-only diagnostic recording

**Focused Linux Host pass; WP1.13 remains PARTIAL.** Commit `239144ae`
adds an authenticated root NativeSession mode for an empty User selection. It
allocates no User capture endpoint, FIFO, layout or User MDF writer. The root
still owns the existing System Core, CAL-D, lifecycle, bounded Core-event and
admitted Raw CAN streams. Its final manifest contains no User segments and
checksum-lists the produced mandatory artifacts. The actual authored owner was
recorded in this mode, those MDF artifacts were independently opened with the
pinned reader, and a normal User Profile A recording then succeeded on the same
owner.

The existing monotonic Core acquisition now emits one bounded `LogGap` event
for missed diagnostic intervals and finalizes available files while reporting
`INCOMPLETE` coverage. The event readback retained the missed count and owner
boot. The existing actual Virtual CAN BUS_OFF transition was also persisted as
a typed `CanState` event and independently read back. Scheduler deadline,
Capture loss and storage transition adapters are connected, but their dedicated
fault-injection MDF readback remains open; other lifecycle/deployment/time and
physical event sources remain unsupported or unverified. Event history stays
within the existing event reservation.

The connected focused suite passed 41 tests with 2 skipped in 222.264 seconds.
Plan, policy, provider-register, changed-file Python compile and diff checks
passed. Structured Calibration's numeric and traceability checks passed, but
its Rust ABI-layout probe is NOT RUN because `rustc` is unavailable. The
provider register still matches all 76 channel UUIDs and 19 event identities.
Channel coverage remains the previously independently read 29/76 local
configured-VirtualCan and 15/76 autonomous; this increment added no periodic
providers. Machine evidence is
[CORE-001C mandatory diagnostic recording](vclp-core-001c-mandatory-diagnostic-recording-linux.json).

Split-owner RT-A/RT-B snapshots are still not included in one parent System
Core MDF. The current AuthoredDiagnostics data has separately validated node,
boot, generation and task identities, but the parent recording owner has no
verified clock mapping/aggregation adapter for those remote observations. Node
1/2 CPU and admitted RAM, physical CAN, direction-specific IPC counters,
qualified time epoch/uncertainty, power, NativeSession PendingBytes,
OldestRetained and ConfigGeneration remain unavailable or unverified. No
formal WP1.13, SC-D04, physical, or Q3 acceptance is claimed.

Follow-up commit `27f5b0ce` connected actual admitted VirtualCan drop/error
outcome objects to the same parent event stream. The mandatory-only regression
filled the existing bounded VirtualCan queue, observed a real `DROPPED` event,
and independently read back the typed Drop (kind 5) and BusState (kind 6)
records with the source boot and event timestamp. This does not represent
physical CAN controller measurements. A short follow-up run passed the
mandatory-only test; two existing connected-SIL test cases were skipped by
their fixture conditions. Full 41-test run results remain from the preceding
code commit, so the follow-up event increment is covered by its focused test.

## INT-006 — native Logging Table and session-transfer increment

Commit `7534b72b` connects versioned LoggingTable declarations to authored native
periodic Profile B acquisition groups, persists the active configuration
generation, and admits an empty User table as a mandatory-only root recording.
Unsupported source-event, change, delta, conditional and burst modes are rejected
before the session is activated. Native trigger rules and retention remain
explicitly unavailable; Python remains the default recorder.

Native root sessions now reserve their run number through the existing persistent
`reserve_run` service. Existing active session transfer accepts NativeSession as
the lease owner and exposes immutable committed segments and mandatory artifacts;
Session Library verifies mandatory and child artifact hashes and child status.
The focused run passed 21 tests (12 skipped) in 15.238 seconds with actual
pinned native writer readback. A wider 51-test run had one transient observed
failure in the existing monotonic System Core test (first RAM quality invalid);
the isolated rerun passed, and the original suite failure is retained in the
machine report. Plan, policy, provider-register, Python compilation and diff
checks passed. Structured Calibration numeric and traceability checks passed;
the Rust ABI probe is NOT RUN because `rustc` is unavailable.

Machine evidence: `vclp-int-006a-session-linux.json`. INT-006 remains PARTIAL.
Native change/delta/event acquisition, triggers, protected retention, full child
manifest transfer coverage, recovery/fault tests, and Q3/REG-14/REG-20 remain
open.

## INT-006A2 — Native Logging acquisition semantics

Commits `cddf1607`, `1cbe6295` and `908d2194` connect authored Profile B
recording to periodic latest, source publication events, typed Change and typed
Delta with hysteresis. Event rows retain the established Profile B layout and
per-value provenance; intentional event-rate suppression is reported separately
from transport loss. Integer delta uses overflow-safe signed/unsigned distance,
and the native event observer uses a preallocated slot map. Periodic Profile B
admitted after autonomous owner start now uses the native external deadline
owner. A RAM provider read remains independently usable when the CPU provider
fails, and its original source timestamp is retained.

The actual authored multi-task MDF regression verifies source-event, Change and
Delta rows with value, quality, source time, commit and child-group provenance.
It also verifies active and closed child-artifact transfer using root-relative
paths, immutable hashes and Range-Read. Direct C++/Python FIFO vectors cover
sparse event quality and signed/unsigned extreme values. The focused connected
suite passed 57 tests with 14 fixture skips in 233.547 seconds; the full run
used revision `1cbe6295`, and the final child-transfer change at `908d2194` was
verified by the actual mixed-group MDF/transfer test. Plan, policy, provider
register, Python compilation and diff checks passed. Structured Calibration
numeric/traceability checks passed; its Rust ABI probe is NOT RUN because
`rustc` is unavailable. Machine evidence is
`vclp-int-006a2-native-acquisition-linux.json`.

Native conditional acquisition and burst activation remain rejected before
endpoint activation. LoggingTable live reconfiguration, sustained REG-13 MDF
qualification and atomic reservation of all root/child OS endpoints are also
open. Python remains the default recorder. No trigger, retention, full WP,
Q3, REG-14/20 or physical acceptance is claimed.

## INT-006B — conditional acquisition and autonomous Burst slice

Commits `980ca839` and `dc99e3c0` extend the existing native Profile B path.
Boolean condition dependencies are resolved from Catalog/task ownership before
group activation and transported as bounded native slot bindings. A condition
is accepted only when it is a valid Boolean publication from the same producer
commit as the selected value; a condition owned by a different producer is
rejected at admission because no approved cross-owner freshness/coherence
contract exists. False or invalid conditions suppress event emission; for a
periodic mixed row, a gated value retains its source bits and provenance but is
marked invalid. Conditional suppression is counted separately from transport
loss and event-rate suppression.

Periodic groups now retain nominal interval, burst interval and duration in
their admitted native owner state. The bounded `capture-group-burst` control
operation activates the high-rate interval, extends the end deadline on
retrigger, and returns to nominal cadence without backfilling missed samples.
It reuses the autonomous owner clock and Profile B endpoint. Existing direct
Capture calls remain compatible. The focused authored MDF test exercises
conditional periodic and event modes, including false and true gates and
quality/provenance; invalid/stale-condition negatives remain a focused test
gap. The autonomous owner regression exercises Burst start,
retrigger and nominal-rate restoration.

The focused command below passed 57 tests with 14 fixture skips in 246.764 s
at source revision `dc99e3c0`:

`PYTHONPATH=.:tests/engineering:tests/logging TMPDIR=/dev/shm VCLP_NATIVE_PROFILE_B_WRITER=/tmp/vclp-native-dp-b VCLP_NATIVE_CAN_WRITER=/tmp/vclp-native-dp-can /workspace/.vclp-poc-venv/bin/python -m unittest tests.engineering.test_local_project_device tests.engineering.test_multitask_authored_project tests.engineering.test_project_builder tests.engineering.test_session_library tests.engineering.test_session_network tests.logging.test_plan tests.logging.test_connected tests.logging.test_retention tests.mdf.test_capture_queue tests.mdf.test_native_core_providers`

Plan validation, policy, provider-register, changed-file Python compile and
`git diff --check` passed. Structured Calibration numeric and traceability
checks passed; its Rust ABI layout probe is NOT_RUN because `rustc` is absent.
The pinned native Profile B writer and independent MDF reader were available;
the test verified actual authored MDF files. No sustained REG-13 500 Hz/2 kHz
acceptance was run.

This is a partial INT-006B increment. Existing `Rule`/`TriggerWindows` and
`Retention` are not yet connected to the native session/segment lifecycle.
Native trigger rules, software trigger source adapters, 60-second protected
pre/post windows, retention pins/exhaustion, and the corresponding full-session
reconstruction tests remain open. No trigger or retention acceptance is
claimed. Python remains the default recorder.

## INT-006B2 — Native Boolean triggers and Burst connection

Commit `477369e7` connects the existing compiled Boolean `Rule` path to the
native authored owner. Native admission accepts rules only with an already
admitted periodic Burst group. The optional VCPB bridge selects only each rule's
Boolean source slots. At the Engineering service boundary, valid publications
are evaluated with the existing debounce, holdoff and edge/level behavior;
accepted rules and authorized manual `record-trigger` requests call the
existing native `capture-group-burst` control. That control now returns the
owner monotonic activation timestamp. Persisted child plans distinguish the
source event timestamp and owner activation time and retain source boot, node,
core, task, domain, generation, release, commit, slot, type, quality, source
sequence and parameter revision. `record-status` exposes accepted Burst and
rejected rule counts. Manual native trigger replies state `retention:
NOT_ADMITTED`; native release remains rejected.

NativeSession now finalizes accepted User segment artifacts even when Capture
reports loss, while retaining INCOMPLETE session/group status. The actual
authored regression independently reads the resulting MDF and verifies that
the status was not hidden. Its table combines conditional Periodic, Source
Event, Change and Delta, an admitted Burst group, manual trigger and automatic
Boolean trigger. The same MDF readback verifies valid and stale Boolean
quality. The direct Profile B binary vector distinguishes a recorded
invalid-quality event (quality 2) from a non-firing channel (quality 0).

At revision `477369e7bc36676319d256653c66da4fbebfacef`, the 10-test authored
multi-task suite passed (43.734 s), the Project Builder autonomous Capture test
passed (9.825 s), and the existing Python reference hybrid-retention workflow
passed (12.986 s). Five Logging plan tests passed; nine native retention tests
were skipped because their native-host fixture was unavailable. Plan, policy,
provider-register and diff checks passed. Structured Calibration numeric,
traceability and C/C++ layout checks passed; the Rust probe is NOT_RUN because
`rustc` is unavailable. Machine evidence is
`vclp-int-006b2-native-trigger-retention-linux.json`.

This increment does not implement native Hybrid Retention. Native `record-start`
continues to reject retention profiles; manual native triggers explicitly
report that protection is not admitted. No native 60-second pre/post windows,
overlap merge, retention eviction, reader-lease pinning, exhaustion behavior,
or common protected-artifact reconstruction is claimed. The existing Retention
owner consumes one manifest with immutable segment time ranges, while Native
User groups and Raw CAN currently publish per-stream manifests and mandatory
Core/CAL-D/events use separate artifacts. No common cross-stream commit and
time-range protection boundary exists in the current connection. CAN/system,
application-request, calibration/parameter, time and physical trigger adapters
remain open. `System.Logging.Armed`, `OldestRetained`, and complete native
`PendingBytes` are not reported as valid. INT-006B2, WP3.03, WP3.05 and overall
INT-006 remain PARTIAL; Python remains the default recorder.

## INT-006B3 — Native multi-stream retention integration (partial)

Commits `c1c0d1f0` and `27dfa9fc` add per-segment native Profile A/B and Raw CAN time/count metadata, durable sequence and stream identity in the existing NativeSegments commit, and one root NativeSession retention inventory for admitted User/child, System Core, Raw CAN, diagnostic, event and Dataset dependencies. The existing Retention owner now tracks independent stream progress and explicit idle watermarks for sparse event streams. Trigger requests reach the existing retention owner; release requests release protected windows. Active NativeSession snapshots acquire retention reader pins and release or expire them with the existing lease. Root status reports retention outcome and marks protection/stream failures incomplete.

The Profile B and Raw CAN writer metadata scripts passed against binaries built with pinned mdflib revision `2eabc2b3ac89b4bf41d65dc0416ae1d34f1c1f16`. Ten Retention frontier/sequence tests passed. Plan, policy, provider-register, Python compilation and diff checks passed. Structured Calibration numeric/traceability checks passed, while its Rust probe is NOT_RUN because `rustc` is unavailable. Machine evidence is `vclp-int-006b3-native-retention-linux.json`.

This remains partial. The actual authored NativeSession protected-window flow, overlapping trigger retention, root/child/Core/Raw CAN/CAL-D reconstruction, rolling eviction under active download pins, and independent MDF readback were NOT_RUN. `asammdf` and `mdfreader` are absent in the available Python environments; the pinned C++ writer is available and passed direct metadata/commit tests, which do not establish MDF readback. Full aggregate rate/storage pre-admission is also open because the existing Raw CAN owner does not expose a reviewed maximum ingress-rate contract. No native retention acceptance or WP3.05 closure is claimed. Python remains the default recorder.

## INT-006B4 — Native retention correctness and authored product verification (partial)

Commit `61c2616e75933b729be2094f91c61d5115ef5d49` fixes the NativeSession
retention-owner initialization order and distinguishes total committed, retained,
evicted, missing, corrupt and orphan User segments at close. Retention event idle
watermarks now require a producer/persistence sequence fence with no pending
records. A duration-aware burst budget handles finalized multi-second segments.
Retention failures mark the root incomplete and fence additional User and Raw CAN
acquisition. Root retention bookkeeping is bounded by per-stream high-water
sequences. Session Library validates retained artifact hashes, and CAL-D, logging
and system-event dependencies are pinned against rolling eviction. Record-start
admission includes conservative User, Core, event and explicit Raw CAN frame-rate
budgets shared with admitted child groups. The default initial User segment size
is 10 seconds, as identified by ICD-08.

An actual authored NativeSession regression now runs a root User group, child User
group, System Core, Raw CAN and mandatory event/Dataset paths. In accelerated
logical time it requests overlapping triggers, observes an AVAILABLE protected
window through its end, performs active Range-Read and hash-checked download,
verifies the reader pin survives eviction, then releases the reader and observes
legal eviction. Pinned `asammdf 8.8.35` independently reads root User, child User,
Core, Raw CAN and CAL-D artifacts. The test also verifies missing initial
prehistory and rejection of an overcommitted 3,000-frame/s Raw CAN reservation.
This is logical-time functional evidence, not 60 seconds of wall-clock acquisition
or physical storage qualification. The test asserts nonzero evictions and retained
artifacts, but does not persist their exact numeric counts in its result output.

The pinned readers from `ci/mdf-poc-requirements.txt` and native writers built
against mdflib revision `2eabc2b3ac89b4bf41d65dc0416ae1d34f1c1f16` were used from
`/dev/shm` to avoid workspace overlay limits. The focused set passed 46 tests with
11 expected skips; after the final 10-second default-segment admission correction,
the authored retention test passed again. Twelve Retention/frontier and cached
segment-accounting tests passed. Plan, policy, provider-register, changed-file
Python compilation and diff checks passed. Structured Calibration numeric and
traceability checks passed; its Rust ABI probe is NOT_RUN because `rustc` is
unavailable. Evidence: `vclp-int-006b4-native-retention-linux.json`.

INT-006B4 and WP3.05 remain PARTIAL. Dataset A-to-B-to-A activation and retained
child history reconstruction, disk-full/writer/eviction failure injection, exact
segment-count reporting, wall-clock 60-second qualification, physical durability,
SC-D03, AC-3.05-01 and full WP acceptance remain open. Python remains the approved
default recorder.
