# Native VCLP Recording Engine · R01–R04 research

11 December 2026 · Reviewed VCLP baseline `c800fc9` · Proposal for review

## Recommendation

Proceed to design review for a C++ record-oriented engine. Keep MDF 4.20
and start from **mdflib v2.3.0**, pinned at
`2eabc2b3ac89b4bf41d65dc0416ae1d34f1c1f16`. Use a small native storage
adapter for bounded, whole-record or whole-block writes. Require a single
bounded ownership path to disk before integration. The stock mdflib queue
is unsuitable as that boundary, even though its throughput on this host
is promising. Seek an upstream-compatible interface before considering a
fork. Keep the existing Python engine for functional comparison and fallback
during evaluation. R05 requires explicit approval.

References reviewed: IR05/IR08, ICD-04/08/14, WP3.02/04/05/11,
System Core V1, and approved task staging and CAL-D. Four User Cores,
32,768 simultaneous recording channels, 1,024 at 2 kHz (2,048,000 user
values/s), four physical CAN-FD buses and raw recording, additional
mandatory reserves, independent subscribers, 500 µs physical G2,
and hybrid 60 s pre/post/power-off obligations remain release gates.

## R01 · Byte audit and reference timing

The [binary audit](../../../research/recording/audit_mdf4.py) walks actual
linked MDF blocks from HD, independently decodes DG/CG/CN descriptors,
checks their bounds and intervals, and reconciles every physical byte.
For these fixtures, unmapped gaps consist entirely of zero padding. The
audited 60 s input is the actual prior 30-segment run, with no compression,
invalidation or CAL digest on its user records. Its recorded values are
**UInt32**. The calculated UInt64 formula was verified in a generated
reference case. [Per-file and aggregate audit](R01-baseline-blocks.json)

| Field | Explicit bytes per value in baseline |
| --- | ---: |
| Physical scalar | 4 |
| Quality, type | 1 + 1 |
| Source timestamp, source sequence | 8 + 4 |
| Epoch, deployment generation | 4 + 4 |
| Node, core, task | 1 + 1 + 4 |
| Clock domain | 2 |
| Commit, release | 8 + 8 |
| Dispatch timestamp, capture loss | 8 + 4 |
| Boot digest halves | 8 + 8 |
| Parameter revision / invalidation | 0 / 0 |
| MDF master per 32 values | 8 / 32 |
| **Complete record contribution** | **78.25** |

Explicit non-master metadata is 74 B. With an 8 B scalar that becomes
82 B before shared time and structure. An attached parameter revision
adds 33 B per value (presence plus four 64-bit words). The original
60 s run used 960 CG/DG pairs (32 per file).

| Physical area | Bytes |
| --- | ---: |
| DT payload including master time | 528,844,800 |
| DT block headers | 23,040 |
| CN | 83,712,000 |
| TX | 24,041,760 |
| CG / DG | 99,840 / 61,440 |
| HD / FH / MD | 3,120 / 1,680 / 7,920 |
| ID / alignment | 1,920 / 4,185,600 |
| **Total** | **640,983,120** |
| **Unexplained** | **0** |

For 6,758,400 values this is 78.25 B of record plus 16.592436 B of
structure/alignment per value, or **94.842436 B/value**. The actual scalar
payload is only 27,033,600 B. Most structural bytes come from repeated
physical and auxiliary channel definitions and text at each rotation.
The ID, HD and history are per-file, data/channel group structures are per
group, CN and most TX scale with channel count, and DT payload scales with
cycle count and group layout. Physical DT bytes match the decoded fixed
record accounting in every uncompressed reference case. The audit
reports physical data blocks separately from logical record bits; compressed,
VLSD, or non-reference channel naming needs separate semantic classification
before a value-count interpretation.

The [80-case reference matrix](R01-reference-matrix.json) uses 16 physical
channels with 8 or 128 cycles, common or independently offset timebases,
grouping 1 or 16, five scalar formats and revisions on/off. At 128 cycles,
common timebase and grouping 16, without revision:

| Format | File bytes | Effective B/value | Record B/value |
| --- | ---: | ---: | ---: |
| UInt8 | 213,264 | 104.13 | 75.5 |
| UInt16 | 215,312 | 105.13 | 76.5 |
| Float32 | 219,408 | 107.13 | 78.5 |
| Float64 | 227,600 | 111.13 | 82.5 |
| UInt64 | 227,600 | 111.13 | 82.5 |

Float64 with revision and common timebase is 313,232 B (152.95 B/value).
Splitting independent timebases with revisions is 333,992 B (163.08);
the loss of time sharing costs 7.5 B/value in the records plus more groups.
For 8 cycles the grouped Float64 file is 69,200 B without revisions
(540.63 B/value), which illustrates rotation/initialization sensitivity.

The previous [connected Python profile](../WP5.03-sustained-native-mdf-linux.json)
reports native staging/SPSC/Capture and binary export separately from
Python pipe reading and decode. The 60 s run spent 14.52 s in channel
construction and conversion, 7.71 s in block append, 4.20 s in file save
and roughly 1.27 s in manifest/sync residual. The larger attempted rate
saturated the asynchronous writer. The [short main-thread profile](R01-python-profile.json)
counts text parsing and Observation construction for the text variant;
existing worker timers group NumPy conversion and channel creation, and
mdflib comparisons below exclude independent readback. The reference
timings do not isolate device writes from OS cache or NumPy casting from
all other channel construction. Avoid treating their sum as a serial
end-to-end time because the worker overlaps the producer.

## R02 · Proposed Recording Metadata Contract v0.1

This is a research-only semantic proposal. Use **standard named physical
MDF channels** for ordinary measurements. The recording manifest binds the
profile version, Catalog hash, segment hash, plan hash, context dictionary,
revision table, mapping segments, verified dataset artifacts, and gaps.
Every file can be analyzed for ordinary measurements independently.
A verified segment plus its referenced artifacts suffices for complete
VCLP provenance. Dictionary index 0 denotes an explicitly absent identity
only where allowed; never means “current”. Other indexes name immutable
entries and are scoped by the manifest. Reject unknown layout versions or
dangling references for a provenance claim.

| Level | Fields and reconstruction |
| --- | --- |
| Catalog | Stable signal UUID, declared name, scalar type/bit width, signedness, unit and conversion. Map a named MDF channel to its Catalog entry. A conversion/type change closes the old definition and creates a new context/group. |
| Session / segment | Session identity, Catalog and deployment references, checksums, profile, source/revision dictionaries, recorded gaps and CAL-D anchors. Store boot/session identity separately from a display name. Segment repeats the necessary dictionary references and dataset checkpoints. |
| Source context | Node, core, task, boot UUID, generation, clock domain and epoch, clock mapping and validity. Lookup by context ID. Boot, ownership, epoch, mapping discontinuity or redeployment closes a synchronous group or routes a new one. B rows can switch per-value context. No silent stitching. |
| Channel group | Order, alignment, time coordinates, synchronous source and shared-field eligibility, sample format, compression declaration and stable column-to-Catalog mapping. Equality of timestamps is insufficient proof of coherent commits or equal source sequence. |
| Record | Capture time, actual dispatch, actual source time/sequence, commit/release, gap count and exact release revision only when semantics allow sharing. Standard floating MDF master helps generic tools. Integer coordinates remain authoritative. |
| Sample | Typed bits, source-quality byte, local-quality/state byte. B also has the actual value's source context/times/release identity. Held data repeats its original provenance/revision and is marked held. Invalid/stale/fallback are explicit. |
| Event / checkpoint | Loss/rotation/restart, System Core, CAL-D activations, D3/D4 and CAN/raw. Anchor each segment and retain verified artifacts. Release-specific revisions remain authoritative if tasks overlap an activation. |

Numbers in the following tables are little-endian. No implicit C padding
is carried on disk. Optional packed quality must prove exact reconstruction
and express flags and fallback. Baseline uses separate single bytes.
MDF invalidation may be emitted separately for reader display but cannot
stand in for VCLP quality. Proposed local-state bits 0–3 indicate held,
local gap, fallback and time uncertainty respectively, bits 4–7 zero.
Original source-quality codes remain byte-identical. An invalid original
value continues to carry its source quality; absent data needs an explicit
validity bit/model. Fallback selects the actual fallback provenance, with
the configured primary in the plan. A fallback or mixed source that breaks
A sharing routes to B/C or a newly admitted group rather than overwriting
context. The benchmark varies local quality as test data only.

**A · Synchronous Native Record.** Common source context is fixed by the
group. Share only if execution scope, commit, generation, dispatch and
all shared source fields are proved identical by capture/admission.
Offsets: 0 MDF master f64 seconds; 8 capture ns u64; 16 dispatch ns u64;
24 source ns u64; 32 commit u64; 40 release u64; 48 source seq u32;
52 lost-before u32; 56 revision ref u32. From 60, each physical scalar
takes W bytes followed by a source-quality and a local-state byte. If
individual source time/sequence or calibration revision differs, classify
as B unless the differing fields have an explicit independently proved
representation. Loss counters saturate only with an explicit unbounded
gap/overflow event. Report terminal loss even with no next record.

**B · Periodic Mixed Signals.** Offset 0 MDF master and offset 8 exact
capture ns, then N repetitions of W bytes and the following 50 B of
provenance at offsets relative to the end of each W-byte scalar:

| Offsets | Contents |
| --- | --- |
| 0, 4 | Context ID and source sequence, u32 each |
| 8, 16, 24, 32 | Source timestamp, dispatch, original commit and original release, u64 each |
| 40, 44 | Revision ref and lost-before, u32 each |
| 48, 49 | Original source quality and local-state byte |

Preserve invalid and held flags even if a generic reader plots a number.
Source age is computed only if capture and source time map into the same
verified domain; otherwise use uncertain age. Capture slots from independent
signals cannot be assigned a fictitious common publication or source time.
Never substitute scheduled task times for observed dispatch. Optional u32
time offsets can be a separately versioned encoding only with a known u64
anchor, explicit units and checked range; defer until interoperability
and overflow boundaries are tested. Exact u64 time fields are the starting
point with a standard floating MDF master alongside them.

**C · Events/change/raw.** Separate approved recorder reservations. Preserve
standard CAN Bus Logging channels and native payload. An example 112 B
budget uses offsets 0 master, 8 exact capture ns, 16 source ns, 24 seq u32,
28 CAN ID u32, 32 context u32, 36 bus u8, 37 DLC, 38 length, 39 flags,
40 source quality, 41 local state, 42 reserved u16, 44 up to 64 payload
and 108 four reserved bytes. The exact bus/channel interoperability of
this proposed profile requires testing. A 192 B event reserve example
includes the existing 144 B Core V1 event, exact master/capture fields
and identification/correlation allowance. CAL-D anchors reference full
verified revisions. D3/D4 keep actual lookup output, inputs, ordinal and
release outcome; their optional rates come from independent admission.
Explicit event/D3/D4 byte and burst budgets must be proved per workload.
Signed, enum and Boolean widths follow the Catalog; Float64 retains
bits rather than passing through an integer conversion.

[Exact matrix and budgets](R02-budgets.json) contains groups
1/16/32/64/128/256/512/1,024 and all four supported scalar widths. A uses
`60 + N*(W+2)`, B `16 + N*(W+50)`. Thus A for F32 at N=1/16/32/64/
128/256/512/1024 is 66/9.75/7.875/6.9375/6.46875/6.234375/6.1171875/
6.05859375 B/value. F64 at 1,024 is 10.05859375 B/value. Mixed F32 B
at N=32 costs 54.5 B/value; independently sourced groups can dominate
capacity. A curated high-speed homogeneous workload meets the 5–10
B target for some widths; layout choice may not change semantics solely
to fit a target. File overhead and any extra invalidation bits are
additional. Runtime planner chooses A for proved coherence, B for
sample-and-hold or independent signals, and C for event/raw capture.

## R03 · Candidate libraries and measured results

| Candidate | Verified in this run | Open points and release implications |
| --- | --- | --- |
| [mdflib v2.3.0](https://github.com/ihedvall/mdflib/tree/2eabc2b3ac89b4bf41d65dc0416ae1d34f1c1f16) | Actual GNU/Linux native release build, stock MDF 4.20 scalar channels and shared master, four example CAN buses with CAN-FD/EDL/BRS and a marker, mixed widths, 32,768 named channels with two samples each, file finalization and independent readback. | MIT, with zlib and Expat license/notice obligations. Source contains CAN/VLSD, invalidation, events, compressed writing and reader support. Full CAL-D, invalidation equivalence, compression throughput, simultaneous reading and 4.30 write interoperability remain unqualified. Cross-target ARM/AArch64 build and storage still need evidence. |
| [mdfr 0.8.6](https://github.com/ratal/mdfr/tree/138404734b27ebbf01a1b4ae2a978a7277bb6cf9) | Rust 1.90.0 builds core and emits an uncompressed MDF 4.30 file with integer master, named Float64 and UInt8 quality. Both independent readers verified all 4,000 rows. | GPL-3.0 is a production distribution decision. 1.85.1 fails on unsigned `is_multiple_of`. Source has a streaming payload API, SPSC, checkpointing, recovery and compression features. These were inspected, not stress-qualified. Keep research linkage local and do not distribute the combined binaries. |
| asammdf 8.8.35 | Python functional reference, compact vectorized comparison and independent check of native CAN/event files. Existing VCLP reference implements checksummed segment recovery. | The measured reference path's object conversion, auxiliary channels and high metadata costs differ substantially from compact schema. Keep as an oracle. |
| Direct native MDF implementation | Scoped comparison considered. | A fully independent writer would inherit format, bus/VLSD and recovery obligations. No full direct writer benchmark here. Evaluate a bounded compact record adapter first. |

The exact build environment is recorded in [environment.json](environment.json).
On GCC 14.2 the unmodified tag needed forced `cstdint` inclusion because
upstream `itimestamp.h` uses fixed-width types without directly including
the header. Build uses Release, GNU C++17 for library, C++20 with
`-O3 -DNDEBUG` for harness, zlib 1.3.1 and Expat 2.9.0. No upstream
source edit or permanent fork is required for these runs.

**Writer path.** On the stock API the synchronous group requires 3N+8
setters and one `SaveSample`. The latter copies the group's sample
buffer into a vector and copies the lvalue record into a mutex-protected
deque. The uncompressed worker copies its front into a local record,
then emits the record with buffered stdio and patches block sizes at
finalization. That is at least three full-record copy passes within
these visible C++ operations, excluding setters, stdio and kernel
copies. The worker's wait loop has a 10 s timed wakeup and its internal
queue is not bounded by the prototype pool. Instrumented global
`operator new` observed 94,310 allocations and 560,872,045 requested
bytes ingest through finalize at 60 s / 512k. That is inclusive of
harness allocation and both threads, excludes malloc/library allocator
internals, and is not peak memory. A bounded upstream-style block
interface should retain complete admitted rows and move them directly
into DT/DL or a documented bounded native API. Comparing move-only queue
changes and native block writes is an R05 implementation choice pending
review. A faster scalar setter alone does not close the ownership gap.

The CAN smoke exposed a blocker for the candidate default path: a
fixed-length mode trial with a long CAN-FD payload aborted in the allocator.
The checked-in harness solely selects MLSD. There asammdf verified all
four IDs, bus numbers, payloads, flags, DLC/physical length and marker.
mdfreader independently verified IDs but had format metadata warnings and
did not qualify the complete CAN payload. This is a gate for candidate
storage selection and independent-reader matrices, not a CAL-D result.
Missing File History also caused a reader failure in an early scalar
trial. Adding standard FH made the scalar screening files interoperable.
Retain these edge cases as release regressions.

| Stock-library trial (uncompressed) | Rows / channels | Finalized values/s | File / effective bytes per value | Coverage |
| --- | --- | ---: | --- | --- |
| 60 s at 512k offered, Float32 | 30,000 × 1,024 | 511,128 | 186,752,384 B / 6.0792 | 6 selected channels, every cycle and quality, no record loss |
| 10 s at 2.048M offered, Float32 | 20,000 × 1,024 | 1,971,905 | 124,712,384 B / 6.0895 | 6 selected channels, every cycle and quality, no record loss |
| 32,768-channel capacity | 2 × 32,768 (64 groups) | 132,729 | 20,711,624 B | All named physical channels and samples |
| Short matched asammdf compact | 2,048 × 512 | 8.41M | 6,743,920 B | All 512 channels, same deterministic context, values and per-sample quality |
| Short matched mdflib compact | 2,048 × 512 | 15.36M | 6,731,328 B | All 512 channels, same deterministic context, values and per-sample quality |

Wall time includes generation, initialization, finalization and file fsync.
Readback is separate and excluded. Matched pair uses compact schema in both
writers, buffered page cache and file sync. Neither short harness does
Capture, authenticated session admission, manifest commit or a device
power-cut. Python comparator vectorizes the generator. For the 60 s
case native CPU is 1.69 s with wait4 max RSS near 68,396 KiB,
ingestion 59.998 s, finalize 23.6 ms and file sync 45.8 ms. For the
2.048M case finalize takes 332 ms and file sync 36 ms. Per-case wait4
RSS can include pre-exec inherited reader high-water in the matrix.
The two-second high-rate screening confirms burst headroom and 2.0M
finalized values/s, but the 10-second run falls below 2.048M inclusive.
This does not satisfy the final VCLP throughput requirement. Screen cases
include 32/128/512/1,024 per group, mixed and floating scalar variants,
and a short 4,096,000 offered values/s stretch. We did not perform a full
60 s at 2.048M due to temporary storage and memory margins on this host.
[Screening](R03-screen.json) · [10 seconds](R03-fast.json) ·
[60 seconds](R03-sustained.json) · [Matched pair](R03-compact-comparison.json)
· [Interop](R03-interop.json)

Relative to the original 94.84 B/value connected Python run, the compact
Float32 native example is about 6.08 B/value, roughly 15.6× smaller.
This is a storage comparison across different semantics and layouts.
The source is homogeneous, uses declared boot/context and no active CAL
revision, and does not exercise B's independent times or a complete mixed
vehicle trace. The matched compact pair above is the relevant library
comparison. No benchmark relies on compression.

## R04 · Block pipeline and qualification

The [native harness](../../../research/recording/native.cpp) builds an
immutable group plan and typed value offsets once. Its block records
omit the MDF master (52 B shared fields plus each value and two quality
bytes). This master is generated by the MDF consumer from the stored
exact time. No Python or string work is performed per record in this
prototype. The fixture generates deterministic source rows rather than
connecting a deployed Capture/RPC interface. First target the record
builder as one pass out of the committed Capture view. Preserve scalar
bit width; no full-block transpose unless measured useful.

Release/acquire over monotonic head and tail counters transfers exclusive
ownership in a coherent host SPSC. Free → Filling is producer-exclusive;
publication moves an immutable used prefix into Queued. The consumer
verifies sequence, reads it in Writing, then publishes Released on tail.
The producer reuses it only after observing that advance. The pool is
preallocated, the writer can sleep, and all wait/join operations happen
outside the producer. Full pool or stopped writer drops whole records.
The next accepted record carries a gap; separate terminal accounting
also covers gaps without any following record. Failure marks INCOMPLETE,
distinguishing producer drops from blocks accepted then lost behind a
failed consumer. Conversion/record assembly has one copy into each pool
record; transfer to consumer has zero payload copies. Stock API still
makes the additional copies described above. A real direct bounded sink
should need one pack plus a file/OS transfer, excluding disk DMA and
readback, subject to verification.

| R04 host run | Result |
| --- | --- |
| 64 KiB / 16 MiB pool, 2.048M offered for 10 s | 1.976M finalized values/s, 3 blocks peak, 0 drops, producer p99 28.9 µs, max 550 µs, 0 producer C++ allocations in instrumented window |
| 64/256/512/1,024 KiB with respective 16/32/64/128 MiB pools | All four 2,048-row screens lossless, independent full sample verification. Producer allocation count 0. Preallocation dominates larger short profiles; rate alone does not rank sizes. |
| 350 ms consumer stall, unpaced (64 KiB / 16 MiB) | 256 blocks full, 12,880 dropped records, retained rows and gaps verified, INCOMPLETE. Producer p99 1.443 µs and max 33.2 µs in this measured run. |
| Consumer stops after four blocks | 1,968 lost records, including 1,371 producer drops. INCOMPLETE and retained rows verified. This is controllable failure injection, independent of OS device errors. |
| Abrupt process termination before finalization | Existing scanner observed an open segment and no committed manifest entry. No claim to recover rows from that file. |

[Pool and segment matrix](R04-pool.json) · [Paced pool](R04-fastpool.json)
· [Process interruption](R04-crash.json). Use 64 or 256 KiB blocks and
16–32 MiB starting pool for validation. A 16 MiB pool buys about 0.90 s
at the padded fast example's 18.72 MB/s if entirely available. Reserve
separate blocks and counters for mandatory System Core/CAL/terminal
events; user bursts must not consume them. This separation is a design
rule, not verified by the single-group pool prototype. The stock
library consumes CPU and RAM beyond the pool. Actual disk write failures,
finalize-specific timeout, physical stalls and restart/drain with all
mandatory streams still need native integration tests. A larger pool
absorbs transient bursts but cannot cure inadequate sustained capacity.

The matrix varies record counts representing 1/2/5/10/30 s at 500
rows/s. These are isolated unpaced files, with no background reader or
wall-time rotation. For 512 Float32 channels at this logical rate,
file size was 1.883/3.449/8.147/15.977/47.297 MB; finalization increased
from about 0.6 ms to 36.6 ms. At 1 s the file costs 7.36 B/value and at
30 s 6.16. Start testing **5 s rotating segments** independent of block
size, with a shorter choice near power events and secure pre-trigger
pinning. Measure finalization queue, download interference, reader
latency, storage thermal behavior and crash exposure before setting a
default.

## Combined architecture and resource envelope

```mermaid
flowchart LR
  U[Four User Cores] --> S[Signal Store]
  S --> C[Capture]
  C --> A[Acquisition Manager]
  A --> E[Engineering]
  A --> T[Telemetry]
  C --> P[Recording Planner]
  P --> B[Record Builder]
  B --> Q[Bounded native block pool]
  Q --> W[Asynchronous MDF4 writer]
  W --> H[Hybrid storage and retention]
  H --> D[Download and independent recording readers]
  C --> M[Independent recording subscribers]
```

C++ on the native data path, Python only for tooling/reference, MDF 4.20
with proposed A/B/C metadata. No new AMP/IPC contract. Per-core publications
use approved boundaries, and producer hooks never wait for the storage
consumer. On physical ARM prove cache coherency and ownership of all
shared objects under IRQ/load before promotion; acquire/release evidence
on a coherent host does not qualify noncoherent AMP. Bound writers and
download readers below admitted storage sustained service rate.
Commit only after the existing temp file, hash, file fsync, rename,
directory fsync and atomic manifest steps. Dataset artifacts must be
verified before any segment can be independently accepted. Power loss
can only recover verified committed data and an explicit gap or open
segment disposition. No default proprietary raw staging on SSD.

| Illustrative budget | User MB/s | Total MB/s padded | 60 s each | Upper sum for three nonoverlapping 60 s windows | Concurrent bandwidth with 30 MB/s download |
| --- | ---: | ---: | ---: | ---: | ---: |
| 32,768 × 1 Hz, F32 A groups of 512 | 0.200 | 8.379 | 503 MB | 1,508 MB | 38.38 MB/s |
| 1,024 × 2 kHz, F32 A | 12.408 | 18.719 | 1,123 MB | 3,369 MB | 48.72 MB/s |
| Mixed example | 1.356 | 4.944 | 297 MB | 890 MB | 34.94 MB/s |

All figures are decimal. The mixed example has 256 F32 A channels at
500 Hz and 1,024 F32 B channels in groups of 32 at 10 Hz. Each row
adds illustrative 20k raw frames/s ×112 B, 76 Core channels ×112 B/s,
1,000 CAL/other events/s ×192 B, a 5 s segment's amortized MDF
metadata, then a 25% margin. Metadata estimates come from the physical
native capacity and fast-run files after subtracting their modeled record
bytes. The sparse 32,768-channel shape adds about 20.31 MB per segment,
or 4.06 MB/s at five seconds. The mixed row uses an approximate linear
per-channel cost, which may underestimate B-specific auxiliary channel
definitions. Adjust rotation and measure this shape separately. At the
illustrative padded rates the three rows need about 30.16, 67.39 and
17.80 GB per hour respectively. These raw/event
numbers are scenario inputs. The released mandatory profile and physical
four-bus admission must determine actual maxima. An all-F32
2.048M/s profile in B is about 110.6 MB/s for user values before reserves
and margin. Engineering needs its own CPU, memory, network and queue
admission; the download assumption is a storage stress input. Copy budget
for A fast alone is 12.4 MB/s for each full pass, plus per-field build
and kernel/device costs. With 1.49 aggregate host CPU seconds per 10.39
seconds in the short stock test, the measured kernel/library/harness
load is about 14% of one host core. No extrapolation to target CPU
admission. At fast-profile rate, a 512 MiB RAM-only ring cannot hold
even one padded 60 s window. Keep only the admitted short pool in RAM,
pin verified prehistory on SSD and account for post- and power-off
windows separately. Calculate actual UPS energy, sync latency, retention,
thermal throttling, wear and SSD write amplification on hardware.
Never silently shorten the windows.

## R05 · Implementation plan and explicit engineering gates

| Increment | Depends on | Work and evidence | Complexity |
| --- | --- | --- | --- |
| 1. Bounded MDF adapter | R05 approval, IR08 and WP3.04 | Prototype upstream-compatible whole-record submission or constrained synchronous block writer. Establish actual library allocation and queue limits, short-write/device-error handling, named types, CAN modes and independent readers. Compare equivalent sync/finalization and loss. | High |
| 2. Schema + planner | Approved versioned schema and 1, WP1.03/3.02 | Compile fixed offsets and transition rules, prove semantic A eligibility. Cover B independent/held provenance and C raw/events. Run exhaustive reconstruction before release. | High |
| 3. Native shadow recorder | 1/2, existing Capture/Store contracts | Feed real committed runtime output to isolated native recorder alongside Python oracle. Preserve subscriber admission and independent engineering. Compare full types, quality, timestamps, boot/epoch and loss counters. | High |
| 4. Calibration + retention | 2/3, WP3.05/07/11 | Verify CAL-D and D3/D4, concurrent revision releases, no-publication activation, segment anchors, pre-trigger and storage recovery, parallel downloads. Exercise all event reservations and durable errors. | High |
| 5. Mixed load and target | 3/4, WP5.08/09 | 32,768 channels and 2.048M user values/s sustained with full reserves, real CAN/DAQ, RAM and CPU admission, ARM/AMP/G2 and SSD power-cut. Gate any default or migration switch on evidence. | High |

Before R05, approve **(1)** candidate library at the pinned revision and
the boundary for an upstream-compatible bounded bulk adapter (or decide
whether a limited maintained patch is acceptable if no upstream API exists),
**(2)** the initial versioned A/B/C field semantics and sidecar/reader
contract, and **(3)** use of shadow-mode native versus Python verification,
with provisional block/segment profiles and a separate acceptance gate
before a default switch. If Rust becomes a production choice, explicitly
review GPL-3.0 redistribution and supported toolchain. Compressed or
64-byte indexed CAN modes, MDF 4.30, physical recorder admission and
storage profiles need independent qualification. No production migration
or published-contract change was performed in this programme.
