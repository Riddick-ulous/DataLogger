# Decision C — System Core V1 and optional profiles

**Approved on 2026-12-09.** Baseline ARCH-001 Rev1.6, ICD Rev0.5 and IRR Rev1.1 at `b6ec9ef1faa0dbf2231c505f9c754d9b192eeb08`. GAP04/F requires logger status as system signals. GAP09/F requires every logging table, including an empty user selection, to retain a mandatory system channel set and core events. AR45 confirms mandatory data plus optional bounded diagnostics/profiling. AR48 and IR05 put system and event capacity above the 32,768 user channels and 2,048,000 user values/s. ICD-08 and AR09 require 60 s pre/post and power-off capture, MDF4, explicit loss, recovery and an independent reader. ICD-08 and GA-001 also require session metadata and reconstruction of historical dataset/manifest checkpoints. Original timestamps and quality remain available with 100 µs logging resolution and a sequence for ties.

The draft list in ARCH-001 under GAP09 and ICD-08/11 GA-001 p.24 names boot/reset, watchdog, deadlines, CAN RX/TX/errors/overflow/bus-off, queues/RAM/CPU, time/master, logger state/drop, storage, supply/battery, calibration/deployment and initial manifests/dataset checkpoints. GA-001 names ten logger status fields. ICD-11 additionally names WCET/jitter, wire bytes, clock drift/uncertainty and temperature under diagnostics. The confirmed obligation applies to coverage. Exact UUIDs/types, enumerations, rates, owners, retention metadata and budgets below are proposals. See the [source inventory](system-channel-inventory.md).

## Catalog and sampling proposal

Profiles have independent UUID/version plus a manifest hash. Use UUIDv5 with namespace `2f10016e-3c29-47e7-9fc9-d21caef09a4b`. The table's canonical name is the exact case-sensitive UUID key after replacing a placeholder with its decimal slot, without leading zero. The same names apply across software releases and board variants. Stable logical ECU-local slots are node N=0 Linux, 1 RT-A, 2 RT-B, core C=0..3, native bus B=0..3, and ordered IPC queue Q=0..7 (`2*C` system-to-user, `2*C+1` user-to-system). Session/ECU identity distinguishes instances of the same logical profile. Single-instance channels have no placeholder. A rename retains UUID. Incompatible type/meaning gets a new identity and an explicit migration. Profiles are single-instance Catalog schema references. Optional profile UUID examples and stable expansion vectors appear below. Deployment binds exactly one owner per expanded name and records capability availability before admission.

All periodic rows use **1 Hz latest**, with an independent sample timestamp for the MDF time axis. Each owning producer stamps its observation at window close, completed atomic status snapshot, or actual capture for a direct measurement, in its local monotonic domain with epoch and boot ID. Preserve source/receive times as applicable. Cross-domain mapping is versioned. Mark `TIME_UNCERTAIN` if mapping is unavailable and keep the original domain. A row is `VALID` only with a real observation. Repeating a retained value preserves source time and becomes `STALE` when compatible age is strictly over 2 s. After a declared producer fault, clear VALID and retain diagnostic last value until recovery. After boot/epoch discontinuity invalidate the old context and mark the first new value SOURCE_RESET if producer boot changed. Report missing capability through manifest and an invalid typed sample with no source time. Mark GAP on lost source records, RANGE on measurement/range faults, reserve bit 7, and use no substitution for core telemetry. The clock's uncertainty is a value only when the time service knows it. CAN occupancy is measured busy time per window including arbitration and data phases, valid only with supported observation instrument. No fabricated zero, fresh timestamp or bus rate.

Core rows inherit priority **P1 periodic mandatory** and retention **R**. R means pre/post window protection, the 60 s backup obligation, session retention as defined by the logging policy, preservation in finalized MDF/session artifacts, no silent eviction and explicit unavailability under faults. No independent permanent recorder or new retention TTL. Product designs may not omit rows when a capability is absent. Any genuinely absent optional sensor produces the invalid state above. Native CAN and the four RT user-core slots are required capabilities of P1 target. Diagnostics producers sample authoritative status on their own system/service context, and RT cores expose only bounded owned counter snapshots.

| Canonical channel / UUID key | Type and unit | Owner and observed meaning | Scope/capability | Source |
| --- | --- | --- | --- | --- |
| System.Node.{N}.State | u8 enum SYS | Node health service, local ICD-11 lifecycle state | 3 nodes | ICD-11, GAP09 |
| System.Node.{N}.CpuBusy | u32 ppm | Node health, total busy core-time / available core-time over last second | 3 nodes, scheduler/OS counters | GA-001, AR45 |
| System.Node.{N}.RamUsed | u64 B | Node health, physical used bytes in admitted memory region at observation | 3 nodes, memory inventory | GA-001, AR45 |
| System.Core.{C}.DeadlineMiss | u64 count | User scheduler, cumulative misses incl. skipped releases since boot | 4 user cores | ICD-02/11, AR23/45 |
| System.Ipc.{Q}.HighWater | u32 entries | Reporting system core, lifetime peak occupied entries since ring reset | 8 signal/event directions, ICD-03 | GA-001, ICD-03/11 |
| System.Ipc.{Q}.Dropped | u64 count | Reporting system core copies owner counter, cumulative rejected records since ring reset | same 8 queues | ICD-03/11, GAP09 |
| System.Can.{B}.Load | u32 ppm | CAN driver occupancy, fraction of observed busy time in last second | 4 buses, supported occupancy observation | GA-001, AR03/40 |
| System.Can.{B}.Rx | u64 count | CAN driver, valid completed RX frames since boot | 4 buses | ARCH GAP09 draft |
| System.Can.{B}.Tx | u64 count | CAN driver, confirmed TX frames since boot | 4 buses | ARCH GAP09 draft |
| System.Can.{B}.Errors | u64 count | CAN driver, controller error indications since boot | 4 buses | GA-001, ICD-11 |
| System.Can.{B}.Drops | u64 count | CAN driver, explicitly counted rejected or lost frames since boot; mark GAP if exact count unknown | 4 buses | ICD-05/11 |
| System.Can.{B}.State | u8 enum CAN | CAN driver, ISO controller state | 4 buses | ICD-05/11 |
| System.Time.{N}.State | u8 enum TIME | Time service, local sync/holdover state | 3 nodes, local clock | ICD-06/11, GA-001 |
| System.Time.{N}.Uncertainty | u64 ns | Time service, current declared upper error estimate | 3 nodes, valid mapping estimate | ICD-06/11 |
| System.Time.{N}.Epoch | u32 count | Time service, local epoch ID in current time domain | 3 nodes | ICD-06, GA-001 |
| System.Logging.State | u8 enum LOG | Logger, lifecycle status | Linux capture/writer | GAP04, GA-001 |
| System.Logging.SessionId | array[16] u8, unit 1 | Logger, RFC UUID byte order, invalid when no session | Linux capture/writer | GA-001 |
| System.Logging.Armed | bool 1 | Logger, trigger engine armed | Linux logger | GA-001 |
| System.Logging.Triggered | bool 1 | Logger, active protected capture window | Linux logger | GA-001 |
| System.Logging.PendingBytes | u64 B | Logger, bytes queued for persistence | Linux logger | GA-001, ICD-08 |
| System.Logging.Dropped | u64 count | Logger, positive number of rejected observations since session start | Linux logger | GA-001 |
| System.Logging.Committed | u64 B | Logger, confirmed finalized segment bytes this session | Linux logger | GA-001, ICD-08 |
| System.Logging.FreeSpace | u64 B | Logger, available bytes for session volume | Linux storage status | GA-001, ICD-08 |
| System.Logging.OldestRetained | u64 ns | Logger, timestamp in session clock as a value, invalid if empty | Linux logger + session time mapping | GA-001 |
| System.Logging.ConfigGeneration | u32 count | Logger, active capture configuration generation | Linux logger | GA-001 |
| System.Storage.State | u8 enum SSD | Storage owner, state of logging volume | storage adapter | ICD-08/11, GA-001 |
| System.Power.Supply | u8 enum POWER | Power service, supply selection and health | main supply/backup status | ICD-11, GA-001 |
| System.Power.InputVoltage | u32 mV | Power service, main feed observation | sense channel if fitted | GA-001 supply |
| System.Power.BackupSoC | u32 ppm | Power service, reported usable charge fraction | fuel gauge if fitted | ICD-11 battery |

Counter scope resets at the stated boot, ring or session boundary. A status sample with no applicable session is invalid for session-scoped fields. ppm is 0..1,000,000. Proposed enum encodings in ascending code order starting at 0: SYS = OFF, BOOT, SELFTEST, READY, RUNNING, DEGRADED, UPDATE, BACKUP, SHUTDOWN, FAULT, RECOVERY; CAN = STOPPED, ERROR_ACTIVE, ERROR_PASSIVE, BUS_OFF; TIME = UNSYNC, ACQUIRING, LOCKED, HOLDOVER, PARTITIONED; LOG = IDLE, ARMED, RECORDING, FINALIZING, DEGRADED, FAULT; SSD = OFFLINE, READY, SLOW, FULL, FAULT; POWER = MAIN, BACKUP, LOW, OFF, FAULT. Unavailable data clears VALID, with no sentinel enum code. Per-app lifecycle and calibration/IPC transitions use events. CAL01–27 handling remains a separate service.

## Mandatory event schema V1

MDF typed event group plus UUID-bearing manifest and SHA-256 attachments/sidecar for complex data. Use the same semantic fields across writers. The following is the proposed exact little-endian flat logical record for budgeting/interoperability, with no host Struct casts or pointers.

| Offset | Fields |
| --- | --- |
| 0–7 | u8 version=1, u8 ICD-01 quality, u16 kind, u16 flags, u16 detail |
| 8–15 | u32 configuration generation, u32 clock epoch |
| 16–31 | u64 first source_ns, u64 producer sequence (modulo u64, monotonic within boot) |
| 32–47 | 16 bytes producer boot UUID (RFC UUID byte order) |
| 48–63 | u16 time domain ID, u8 source node, u8 core or 255 for none, u32 count, u64 last source_ns |
| 64–79 | 16 bytes subject UUID (app/group/transaction/queue/bus etc. as declared, zero for unattributed gap) |
| 80–111 | SHA-256 of exact referenced artifact, zero when absent |
| 112–127 | u64 argument0, u64 argument1, meaning from the kind table |
| 128–143 | 16 bytes Catalog producer UUID (RFC byte order) |

Flags bit 0 source time known, bit 1 aggregated, bit 2 artifact hash present, bits 3–4 severity (0 info, 1 warning, 2 error, 3 critical), bit 5 sequence range known for CAN drops, bit 6 count unknown, bits 7–15 zero. Sequence orders stored records by producer and boot and advances on a dropped record; aggregates occupy one sequence with count covering the original indications. Count=1 for individual records; first and last time equal. A zero value is permitted with the corresponding validity flag; without known time record TIME_UNCERTAIN, retain order and log the receiver timestamp separately. Event local source clock, Quality and retention use the Core defaults except no periodic staleness is inferred for historical events. Artifact references resolve to the original immutable bytes and versions. Exact source ns is kept in the typed payload alongside the 100 µs MDF time and sequence.

Every event uses UUIDv5 of the literal event name in the profile namespace. Detail=0 for V1; meanings of arguments and units are below. Transition arguments store old/new states as canonical numeric values from their referenced schema when not one of the enums above. Unused arguments are zero. References, presence, transition schema and subject bindings are required in the versioned profile manifest. Each critical event is kept individually. Aggregate ordinary counter indications in a 100 ms producer window by kind/subject/generation/domain/epoch/detail with count, time interval and total; retain lifecycle/transaction/state changes individually. Rate reservations below apply after aggregation. Unknown count uses count=1 with GAP and bit 6 set. Sequence, counter discontinuity and event-loss interval all remain queryable. RT producer enqueue is bounded; Linux persists data and finalizes files.

| Kind / UUID key | Owner and subject | argument0 / argument1 and hash where required | Priority |
| --- | --- | --- | --- |
| 1 System.Event.BootReset | Node lifecycle / node | reset reason / local boot counter | P0 |
| 2 System.Event.Watchdog | Watchdog / node or app | transition / cause code | P0 |
| 3 System.Event.DeadlineMiss | Scheduler / task | max lateness ns / release ID (last) | P1 |
| 4 System.Event.CanError | CAN driver / native bus | controller error code / controller status | P1 |
| 5 System.Event.CanDrop | CAN driver / native bus | first / last affected raw sequence when flag bit 5 is set | P1 |
| 6 System.Event.CanState | CAN driver / native bus | old / new CAN code including bus-off | P0 |
| 7 System.Event.BufferFault | Queue or storage owner / queue or volume | peak entries or pending B as declared / rejection reason | P0 |
| 8 System.Event.StorageState | Storage / volume | old / new SSD code | P0 |
| 9 System.Event.TimeMaster | Time service / time domain | old / new manifest master ID | P0 |
| 10 System.Event.TimeQuality | Time service / time domain | old / new TIME code | P0 |
| 11 System.Event.Power | Power service / supply | old / new POWER code | P0 |
| 12 System.Event.AppLifecycle | Runtime / app | old / new lifecycle state | P1 |
| 13 System.Event.Calibration | Calibration engine / tx ID | phase / outcome, artifact hash required | P0 |
| 14 System.Event.Deployment | Deployment / tx ID | phase / outcome, artifact hash required | P0 |
| 15 System.Event.Manifest | Logger / session | schema revision / checkpoint sequence, artifact hash required | P0 |
| 16 System.Event.Dataset | Dataset service / dataset group | schema revision / checkpoint sequence, artifact hash required | P0 |
| 17 System.Event.IpcFault | System core / ring | reason code / last known queue sequence | P1 |
| 18 System.Event.LoggingState | Logger / session | old / new LOG code | P0 |
| 19 System.Event.LogGap | Logger / affected producer or channel | count of missing observations if known / reason | P0 reserved |

Initial Manifest and Dataset checkpoint occur on session open with active hashes, on change and as required to reconstruct pinned or independently recoverable history. Propose a checkpoint reference at each completed segment boundary, with immutable data stored once by content hash. Use whole-second periodic rates above, independent of flow events. Base catalog codes for event arguments are proposed as follows, starting at zero in the listed order: reset = UNKNOWN, POWER_ON, WATCHDOG, REQUESTED, BROWNOUT, SOFTWARE_FAULT; fault reason = UNKNOWN, FULL, OVERFLOW, IO, TIMEOUT, PEER_RESET, GENERATION_MISMATCH, LOST_ACCOUNTING; watchdog transition = ARMED, EXPIRED, RESET, RECOVERED; app state = LOADED, READY, RUNNING, FAULT, SHUTDOWN, UNLOADED; transaction phase = STAGE, VALIDATE, PREPARE, ACTIVATE, VERIFY, COMMIT, ABORT, ROLLBACK, RECONCILE; outcome = STARTED, SUCCEEDED, REJECTED, FAILED, IN_DOUBT. CAN controller details retain raw vendor codes with the driver schema attached. The BufferFault subject declares whether argument0 is entries or bytes. Master IDs resolve through the session manifest. Event support follows the named owning subsystem. A missing hardware feature stays in the capabilities manifest and emits a diagnostic at startup. There is no fake transition.

## Optional profiles

**Extended Diagnostics V1** (P2, R only for admitted recorded sessions, otherwise no retention promise). Off until explicitly configured. Inherit Core timestamp, validity and staleness rules. Additional periodic channels:

| UUID key | Type/unit | Owner and semantics | Rate and capability | Source |
| --- | --- | --- | --- | --- |
| System.Extended.Core.{C}.MaxExecution | u64 ns | Scheduler, longest measured execution in prior second | 1 Hz / instrumented core | ICD-11, AR45 |
| System.Extended.Core.{C}.MaxReleaseJitter | u64 ns | Scheduler, maximum release lateness in prior second | 1 Hz / instrumented core | ICD-11, AR45 |
| System.Extended.Node.{N}.WireBytes | u64 B | Link monitor, wire bytes measured since boot | 1 Hz / monitored node | ICD-11 |
| System.Extended.Node.{N}.ClockDrift | i32 ppb | Time service, signed local estimate | 1 Hz / estimator available | ICD-06/11 |
| System.Extended.Node.{N}.Temperature | i32 m°C | Node health, configured primary thermal sensor | 1 Hz / sensor available | ICD-11 |

**Development Trace V1** UUID key `System.Development.Event.TaskTrace`, event code 128 with the same envelope. Scheduler owns it per admitted instrumented task. Subject is task UUID, args are release ID and duration in ns, detail=0 for complete release and 1 for skipped release. Admit up to 128 events/s across the profile. P3, explicit temporary trace session or opted-in logging with R, no permanent flight recorder. Preserve event timestamp/quality with the Core event rules. Budget and report probe overhead and any drops. Activation requires target instrumentation and can be refused under load. Separate profile switches prevent optional traces from shrinking Core or user guarantees.

Profile UUID keys are `profile:SystemCore`, `profile:ExtendedDiagnostics` and `profile:DevelopmentTrace`; version is separately encoded as major=1/minor=0. Normative examples of the UUIDv5 expansion follow.
- `profile:SystemCore` → `cb34c185-00ea-5491-b510-e482e4fd3535`
- `profile:ExtendedDiagnostics` → `60c08f3b-c5a0-5f81-a9ad-cc21d029c880`
- `profile:DevelopmentTrace` → `2395dfd6-2857-5ffd-b461-74c35ff2af97`
- `System.Node.0.State` → `9ab1f7cb-fb34-5d09-98ad-da6d913a0692`
- `System.Can.3.Load` → `f0ed8035-79ce-57da-ad6f-82d306202450`
- `System.Event.Dataset` → `31fc0c9d-0b08-5110-aff5-2336f3519a64`

## Additional recording and CPU budget

The reference one-ECU deployment has 76 periodic entries: 9 node-health + 4 scheduler + 16 IPC + 24 CAN + 9 time + 10 logger + 1 storage + 3 power. Budget 64 B per periodic record including a maximum 16-byte value and timing/quality metadata. Budget 192 B per event including the 144-byte payload and 48 B for record framing/axes. These are engineering reservations for the example, with actual MDF metadata, block and filesystem overhead measured during acceptance.

| Profile | Periodic samples/s | Admitted event envelope | Modeled B/s | 60 s bytes |
| --- | ---: | --- | ---: | ---: |
| Core V1 | 76 | 256 ordinary + 32 critical + 16 gap/recovery per s | 63,232 | 3,793,920 |
| Extended V1 | 17 | none | 1,088 | 65,280 |
| Development Trace V1 | 0 | 128/s | 24,576 | 1,474,560 |

Periodic Core alone is 4,864 B/s. Core with all event reservations is 505,856 bit/s logical and 227.64 MB/hour before the storage margin. Propose reserving 80,000 B/s of writer capacity for Core (4.80 MB per 60 s, 9.60 MB per combined 120 s). Keep a separate attachment/checkpoint and segment-metadata reservation. For the reference configuration, 4 MiB of new attachment bytes per rolling 60 s adds at most 4.19 MB per 60 s, making 8.99 MB total. A deployment exceeding that example must reserve its actual project artifact budget before admission. Dedup identical content hashes; preserve referenced attachments even when their first write predates the retained window. Account for metadata, indexing, pinning and finalization in the storage model.

Propose per-1s burst headroom of 256 ordinary, 32 critical and 16 recovery records in separate bounded lanes. Reserve each lane for its declared traffic before admission. Ordinary diagnostics may be summarized in the stated time window. Regulated calibration/deployment and transitions that require a complete audit reserve capacity before accepting work. Hardware faults cannot be rate-limited at source. Explicitly record any overload span, sequence and known or unknown loss using the recovery lane. Preserve cumulative counters and give a reserved gap latch per producer priority until drained. If hardware loss or power cut occurs before that latch is persisted, mark the session interval incomplete using the last verified segment bounds. Protect mandatory and user capture from optional profile overload. Check max producer burst and maximum permitted drain latency per deployment. Event lanes and their thresholds are proposals for measurement and approval.

If these records are forwarded off source nodes, account for every directed link separately. For a planning illustration, 304 event and 76 periodic records in 40 packets/s with 114 B of wire overhead/packet adds 4,560 B/s, or 542,336 bit/s including the modeled record load. Actual packet/burst distribution, transport metadata and retries require admission under ICD-04/14. Attachments use the existing bounded bulk path. This plan has no guaranteed new network stream.

CPU is modeled as `76*Csample + 304*Cevent + batches*Cdrain + Cmetadata + Ccheckpoint + Cwriter` per second, plus per-source measurement and queue/cache costs. With 2 µs/sample, 5 µs/event and 20 µs/drain × 40, the direct processing sensitivity example is 2.472 ms CPU/s (0.247% of one core), excluding metadata, checkpoints, writer and interference. These are example coefficients, not measurements. Add the independently measured producer counters, DMA/cache work, serialization, MDF encoding, fsync, power reserve and optional instrumentation before accepting. Reserve peak work using burst service, not just the mean. Diagnostics/aggregation use producer-owned fixed counters and system/service cores. No file I/O or periodic diagnostics work is scheduled on the four reserved user cores.

## Options, acceptance and changes

| Option | Trade-off |
| --- | --- |
| Versioned Core V1 plus independently admitted Extended and Trace (preferred) | Comparable recordings across deployments, stable schema, bounded optional work. Needs owner/capability binding and a combined target budget. |
| All diagnostic and trace fields permanently mandatory | More detail without asking for profile activation. Costs extra CPU, space and event bandwidth in every session. |
| Deployment-specific concrete profiles with mandatory categories only | Easier variant selection. Tools cannot rely on the same core schema or exact minimum capacity across deployments. |

After approval add IDs, version/schema and overlay rules to ICD-01, ICD-08 and ICD-11/GA-001. Specify producer/domain mapping in ICD-05/06/09, calibration/deployment checkpoint linkage in ICD-07/09, observation and queue interfaces in ICD-02/03, and burst/CPU/storage admission in ICD-14. No on-wire encoding changes are proposed without a separate ICD-04 review. Update the AR45/48/GAP09 detail and MIP acceptance references through the approved revision process. Affected WPs include WP1.02, WP1.10, WP1.13/14, WP2.05/06/08/14, WP3.02–07, WP3.09/12/13 and WP5.07–10.

Proposed acceptance tests:

1. Generate profile keys twice from differently ordered declarations and match literal UUID vectors, counts, enum/type/owner bindings and hashes. Verify profile-version compatibility and missing hardware capabilities without fake valid observations.
2. Start a session with an empty user table. Attempt mandatory channel removal and duplicate an identical/semantically distinct subscription. Verify exact Core admission and separate optional budgets. Assert the existing user budget still passes together with Core.
3. Independently reopen MDF and match every mandatory timestamp domain, source value/Quality, group count, event envelope, hash and epoch/sequence. Inject unsync, missing, stale, boot reset, bus-off, storage full, timeout and queue overflow. Check canonical log-gap records and exact or explicitly unknown loss. Enable Extended/Trace and prove optional loss cannot starve the admitted mandatory or user capture.
4. Run MDF-001/002/003/004 with the Core profile, trigger protection, standalone checkpoint reconstruction, concurrent download, interrupted segment commit and bounded power-off. Measure sustained/peak record and byte throughput, burst depth, overhead, memory/SSD and source/WCET impact on target hardware under G2 and IR05 load.

Approve the 76-channel selection and rates, UUID/schema and capability rules, event envelope, loss policy and reservation model as one proposal. Target measurements still govern admission and final capacity evidence.

## Calibration recording supplement

[CAL-D](DR-native-structured-calibration.md#cal-d--recording-and-reconstruction)
uses the existing System Core V1 Calibration and Dataset events. It adds
separately admitted activation evidence, immutable artifacts and segment
anchors. D3/D4 observations are opt-in and independently budgeted.
The 76 periodic channels, 19 event types and guaranteed user budget apply.
