# Native structured calibration

## ABI and numerical approval

The user approved the ABI 1.2 append, local image version 1 and initial Binary64
rules at reviewed HEAD `7372ac4`. Standard host limits are configurable
admission profiles. Future element formats remain extensible. Apply the numeric
envelope to query inputs. Disabled diagnostics avoid record construction,
copying and transport. Validate application's diagnostic revision, instance,
intervals, indices, weights and flags. Mandatory transaction audit applies
even with MDF inactive. Recording additionally requires checkpoint/event
reservations. The under-50-ms objective remains provisional.

## Authority and scope

The user approved the four-path architecture on 2026-12-10, reviewing
`535356e3f96a2937aedb6030dc65669c11020833`. This replaces the earlier
recommendation to copy full maps in the cyclic `param_read()` path.
References are AR14/21/22/25/27/42, IR06/07, CAL01–27 and ICD-01/02/03/06/07/08/09/12/14.

| ID | Approved path | Independent resource boundary |
| --- | --- | --- |
| CAL-A | Apply one locally resident immutable revision throughout a native task release. | User Core memory and bounded task execution. |
| CAL-B | Transfer and activate complete datasets on demand. | Control-plane bandwidth, validation and inactive banks. |
| CAL-C | Apply authorized bounded cell, axis and region patches. | Engineering traffic, preparation capacity and activation opportunities. |
| CAL-D | Record activations and reconstruct history independently of cyclic measurements. | Mandatory journal/checkpoint capacity and separately admitted diagnostics. |

Sections below distinguish **derived specification** from **proposed defaults**
and **approval gates**. Existing scalar ABI, dataset identity, task publication,
distributed commit/reconciliation and System Core V1 continue to apply.
Native memory pointers stay inside their address space. XCP writes stay disabled
until transaction integration and corresponding security acceptance.

<a id="cal-a--native-calibration-application"></a>

## CAL-A · Native calibration application

### Access architecture

| Option | Cost and compatibility |
| --- | --- |
| Runtime-mediated lookup on the pinned local image | Bounded search and constant result transfer, one authorization point and diagnostics based on the actual lookup. Requires an additive SDK entry. **Selected design.** |
| Generated SDK lookup over a caller-owned image | Can specialize dimensions and algorithms. Requires copying the image or obtaining a view, transfers work into every app, and complicates instrumentation. Generated wrappers are useful for typing and custom algorithms via bounded individual reads. |
| Direct borrowed read-only view | Low call overhead. Exposes layout and native lifetime, increases stale-pointer risk and requires enforceable read-only placement across target environments. Defer this ABI option. |

The derived contract uses runtime-mediated copy **of only the result** for
standard lookup. Explicit axis/cell reads support custom algorithms. Optional
whole-object copy uses separate admission and cannot be substituted for an
ordinary lookup. No allocation, locks, retries, IPC, remote access or network
is required in a cyclic lookup. All objects are prepared locally before
activation. Lack of a resident image yields `STALE`.

### Local representation

The Catalog remains authoritative for UUID, kind, value and axis metadata,
units, ranges, capabilities and dependencies. A generated deployment binding
contains the local token, full generation, admitted kinds, object bounds and
operations. Dataset SHA-256 identifies the logical canonical revision. A
prepared bank binds that hash and deployment/Catalog identity to a complete
slot directory and native images. Neither an address nor a token is a durable
identity or a wire reference.

Proposed profile 1 uses finite IEEE 754 binary64 axes and values to fix a single calculation and cross-language interchange format. A binary32 storage profile would reduce bank sizes but would add conversion and precision rules, so it remains a separate future option. Existing
scalar types and scalar copy semantics remain supported. An application can
bind fixed dimensions or up to declared maxima with variable actual extents,
checked at prepare and exposed via the header. Each bound axis has at least one
element. Exact declared units and range metadata are validated at preparation,
including axis edits. Conversion is a Catalog migration at the control
boundary. Future structured element formats require a layout/version extension.

Local object image version 1 uses little-endian fields and an 8-byte aligned
base. Byte offsets are from the start of this image.

| Offset | Type | Field |
| ---: | --- | --- |
| 0 | u16 | Layout version, 1 |
| 2 | u8 | Kind, 1 curve or 2 map |
| 3 | u8 | Flags, bit 0 permits X extrapolation, bit 1 permits Y extrapolation |
| 4, 8 | u32 each | X and Y element count, Y=0 for curve |
| 12, 16, 20 | u32 each | X, Y and values offsets, Y offset=0 for curve |
| 24, 28 | u32 each | Total byte size and zero reserved |

X starts at 32. Y, when present, follows X. Values follow the last axis.
A curve has `nx` values. A map has `nx*ny` values indexed as
`values[ix*ny+iy]` (Y contiguous). The arrays are packed 8-byte elements.
There is no trailing padding. Sizes are verified with checked arithmetic before
converting to u32. Unknown flags, inconsistent offsets, invalid shapes or a
size beyond the admitted bound reject preparation. This image is local to the
versioned SDK profile. Transfer, storage and hashes use the canonical dataset.
A big-endian target requires a separately specified and qualified SDK profile.

<a id="proposed-additive-sdk-profile"></a>

### Additive SDK profile

Retain `vclp_get_api_v1`, the current ABI 1.1 prefix and application
descriptor. Table minor 2 appends these function pointers, in order.
The app declares its required API field-end through the approved deployment
metadata. Version, table size and non-null entry are checked before use.
The scalar prefix stays at its existing layout.

```c
vclp_status_t (*param_lookup)(vclp_ctx_t *, vclp_handle_t,
                              double x, double y, uint32_t instance, double *out);
vclp_status_t (*param_part)(vclp_ctx_t *, vclp_handle_t,
                            uint32_t part, uint32_t ix, uint32_t iy,
                            void *out, uint32_t len);
vclp_status_t (*param_trace)(vclp_ctx_t *, vclp_handle_t,
                             const void *record, uint32_t len);
```

With the existing 8-byte header and uniform function pointer size/alignment:

| ABI model | Existing prefix | New field offsets | New table size / alignment |
| --- | ---: | --- | --- |
| AAPCS32 ILP32 | 32 | 32, 36, 40 | 44 / 4 |
| LP64 | 56 | 56, 64, 72 | 80 / 8 |

Existing fields and descriptors retain their offsets. Older apps use the
same prefix. An app requiring an unavailable entry fails loader admission
with `INCOMPAT`. C bindings use fixed-width integers and checked pointer/size
pairs. C++ wraps them with typed handles, fixed-size outputs and exception-free
ABI calls. Rust uses `repr(C)`, `extern "C"`, fixed-width types, no unwinding
across the boundary and a hook-scoped context wrapper. Generated binding types
distinguish scalar, curve and map and preserve their Catalog UUID and local
generation mapping. Scalar calls continue through `param_read`.

- `param_lookup` returns one host-native binary64 in an aligned output.
  Pass Y=+0 for curves. Other Y inputs are invalid in a curve call. Pass the admitted
  nonzero instance ID for diagnostics, or 0 for no observation.
- `param_part` selectors are 0 header (32 bytes, ix=iy=0), 1 X axis element
  (8 bytes, ix selects, iy=0), 2 Y axis element (8 bytes, iy selects, ix=0),
  3 value (8 bytes, iy=0 for curves), 4 full local image (exact header size
  field, ix=iy=0). Reads do not imply a lookup or generate Active Cell data.
  Axis/value outputs are host-native binary64. Header/image outputs are the
  defined local byte layout.
- `param_trace` submits a custom lookup observation for a nonzero admitted
  instance. Caller supplies a readable 96-byte record aligned to 8. This
  layout is also the internal normalized diagnostic record. Revision bytes
  are raw SHA-256 in hexadecimal digest order. At offsets 0–31 lies the
  revision, followed by five binary64 values at 32/40/48/56/64
  (X, Y, X weight, Y weight, result). At 72/76/80/84 are u32 X-low, X-high,
  Y-low, Y-high. At 88 is u32 flags and at 92 is u32 instance.
  Flags bits 0–3 mean X-clamp, Y-clamp, X-extrapolation, Y-extrapolation.
  Bit 4 means custom. All other bits are zero. Absent Y has indices and
  weights zero. The runtime verifies revision, admitted instance, axis
  indices, allowed flag combinations and finite fields, and marks custom
  records as app-reported. The custom observation must describe an actual
  two-point curve or four-corner map lookup in this profile. Algorithms
  using another footprint may use D3 and omit D4. Standard records are
  built from the actual runtime lookup, with bit 4 clear.

The new functions are admitted for step hooks. Optional initialization
access would require explicit hook admission. Existing scalar initialization
behavior remains. Reject wrong kind, reserved fields, coordinates, nonfinite
inputs or bad size with `INVALID`. Use `NOT_FOUND` for missing binding,
`STALE` for a retired deployment or missing snapshot, `DENIED` for missing
capability or wrong hook, `UNSUPPORTED` for an unimplemented format,
`NO_RESOURCE` for exhausted call or copy budget and `FAULT` for an unexpected
invariant violation. Failed reads leave the caller output unchanged. An optional
trace drop does not fail a valid lookup and is counted, with a diagnosable gap.

### Numeric rules and vectors

Proposed defaults are strictly increasing axes, linear curves, bilinear maps
and clamping. Clamping avoids unconstrained outputs beyond calibrated
intervals. Extension along the first/last interval is opt-in per axis,
suitable for objects whose engineering range explicitly allows it. A singleton
axis has equal low/high index 0 and weight 0, with clamping flagged when the
input differs from the axis point. Singleton axes cannot enable extrapolation.
Empty, duplicate, descending and nonfinite axes, nonfinite cells, NaN and
infinite lookup inputs are rejected.

Search bounded lower-bound style with at most `ceil(log2(n))+1` comparisons
per axis, plus two endpoint comparisons. An exact interior hit selects
`[k,k+1]` with weight 0. An exact last point selects `[n-2,n-1]` with
weight 1. Outside the table use the edge interval; clamp weight to 0 or 1
by default and set the matching flag. The extrapolation profile retains
the computed weight outside 0–1. Use distinct flags per axis.

For nonendpoint weights, evaluate `t=(q-a0)/(a1-a0)` and
`lerp(v0,v1,t)=v0+(v1-v0)*t`. Return the exact selected cell for weight
0 or 1, including its sign of zero. Bilinear evaluates two X interpolations
at Y-low and Y-high and then interpolates those results along Y. Each
primitive uses binary64 round-to-nearest ties-to-even, with gradual
underflow, no FMA contraction and no reassociation. The initial proposed
numeric envelope requires axis knots, cell values and inputs to have
magnitude at most 2^200 with adjacent spacing at least 2^-200. These bounds
keep differences, ratios and even two-axis extrapolation intermediates
finite (worst absolute exponent bound below 1010). Normalize or reject
objects exceeding this envelope before activation. A nonfinite result is
`FAULT` under this profile. Standard lookup does not range-clamp the
interpolated result to cell metadata. Control-plane range admission and
application output safety policy are separate.

| Fixture | Input | Expected |
| --- | --- | --- |
| Curve X=[0,2,6], V=[0,4,8] | X=4 | indices 1,2, weight 1/2, result 6 |
| Same curve | X=-1 / 8 | clamp to 0 / 8, flag X-clamp |
| Same curve, extrapolation admitted | X=-1 / 8 | -2 / 10, flag X-extrapolation |
| Same curve | X=2 / 6 | intervals [1,2] / [1,2], weights 0 / 1, outputs 4 / 8 |
| Map X=[0,2], Y=[10,14], V=[0,8,4,20] | X=1, Y=11 | X weight 1/2, Y weight 1/4, corners 0,4,8,20, result 5 |
| Same map | X=-1, Y=12 | clamps X, Y weight 1/2, result 4 |
| Map X=[2], Y=[10,14], V=[5,9] | X=0, Y=11 | X is clamped singleton, Y weight 1/4, result 6 |
| Curve X=[0,2], V=[1, 1+2^-52] | X=1 | ties to even, result 1 |

<a id="ownership-scheduling-and-admission"></a>

### Ownership, scheduling and admission

The invoking runtime pins the active bank once before running the hook.
All scalar/structured objects come from the pinned revision throughout a
release. On a given runtime, activation before pin affects that release;
activation after pin affects the next eligible release. Multicore overlap
can leave an older release on the old revision. Report actual activation
boundaries with owner and epoch. Do not promise simultaneous cross-node
visibility. Every object and dependency in the locally admitted group is
published through one bank identity. No release can observe half an axis
or values from competing revisions.

The coordinator prepares a complete inactive image outside the RT path,
validates it, then requests publication on the dispatch owner. A coherent
host can use ownership handoff with release/acquire publication. Reuse
requires release/acknowledgment from all admitted readers, including any
admitted same-address-space diagnostic snapshots. If a reader still owns
the inactive candidate bank, reject/defer preparation outside the RT path
with `BUSY`; no cyclic wait. A crashed owner requires existing lifecycle
recovery before reclamation. AMP uses local images and the approved ownership
transfer, cache maintenance and barriers, with no pointer transported across
address spaces. Cache placement, cross-core publication mechanism and
noncoherent target costs remain qualification gates.

Proposed **host starting profile**, configurable through deployment admission
rather than hard architectural ceilings:

| Quantity | Starting profile |
| --- | --- |
| Cores and tasks | Each of the four existing User Cores is admitted independently. Aggregate simultaneous live images and scheduled releases. |
| Banks and objects | Two local banks, up to 128 KiB per bank including slot directory and metadata, up to 64 objects per core/profile. Reserve transient verification buffers separately. |
| Dimensions | Up to 64 curve knots, 32×32 map. A maximum map image is 8,736 B and a 64-knot curve is 1,056 B. All per-object and aggregate memory limits apply. |
| Per release | Up to 16 standard lookups and 32 partial reads; optional full copy disabled by default, or at most one with separately admitted byte budget; larger profiles need explicit checks. |
| Diagnostics | Off by default. Admit up to 8 emitted records per release in an initial profile, bounded ring and other rate controls. Count attempts and accepted records. |
| Preparation | One inactive-bank preparation per owner, independently bounded chunks, memory and bandwidth. Admission checks all affected cores before scheduling. |

Budget both banks, slot directory, staging, validation scratch, release
snapshots, alignment, ring storage and host memory separately. Estimate task
cost as `entry + Σ(lookup validation + axis comparisons + bounded FP + trace)
+ partial reads + admitted copy bytes × measured byte cost + release/commit`.
Budget diagnostics reservation and preparation interference separately from
dispatch. At 32 knots per axis the search admits at most 12 inner plus 4
endpoint comparisons per lookup. Report measured host distributions as host
only. Before target admission qualify maximum cost on ARM with concurrent
cores, worst cache placement, cold/warm paths, FPU mode, interrupts, CAN,
IPC, Capture and storage. Reject budgets without sufficient margins. Preserve
the four User Cores and physical 500 µs CAN-to-User-Store requirement.

<a id="cal-b--complete-dataset-transfer-and-activation"></a>

## CAL-B · Complete dataset transfer and activation

Use the immutable dataset and Catalog encodings from ICD-07, resumable
content-addressed staging from ICD-09, and existing authorized calibration
transaction service. These are logical interfaces. This revision assigns no
new deployed control or IPC wire encoding.

1. Stage by declared digest and length under admitted storage limits.
   Resume chunks by verified offset and reject conflicting overlaps.
   Reuse verified artifacts only after checking digest, Catalog and access.
   Incremental transfer can skip objects/chunks already known by content.
   Verify the final reconstructed canonical dataset against its digest
   before exposing it as staged. A hash authorizes neither access nor activation.
2. Validate target compatibility against deployment, boot, Catalog and
   relevant group, expected base and dependency revisions. Verify size,
   schema, axes, units, range, owners, model dependencies, available memory
   and other resource admissions. Check role/capability at stage, prepare and
   activate. Bind authorization to the authenticated session principal.
3. Build the inactive image including every related axis, cell and dependent
   object. Retain the active bank on validation/prepare failure. Activate
   at an admitted boundary using the existing transaction phases. Read back
   active revision, deployment, boot, actual local activation time, mapped
   session time, epoch, quality and result from each required participant.
   Follow the existing journal and reconciliation path if activation is
   uncertain. After boot/deployment changes retire stale prepared work;
   re-admission against the new identity is required before reuse.
4. Commit successful outcomes and retain activation history and the previous
   valid artifact. Rollback is a new authorized transaction selecting an
   earlier compatible revision. Freeze creates a named immutable reference
   to a verified revision. Transfer, working edits, activation and freezing
   are distinct operations. A name/reference is separate from the digest.

For multi-MPU operations retain ICD-06/07 scheduled apply with LOCKED common
domain/epoch, readiness, measured lead time and admitted task phases.
Before irreversible arm use existing Abort; after arm use existing
verification and Reconcile rules. No new distributed commit, rollback or
partition semantics arise from sharing the local image format.

<a id="cal-c--online-cell-and-region-calibration"></a>

## CAL-C · Online cell and region calibration

Use the same transaction service with a bounded normalized patch as input.
A patch represents intent against an immutable base. The service materializes
and validates the resulting revision and prepares locally resident content.
The editor transmits only edited regions and metadata.

### Logical patch version 1

Use the Catalog's canonical JSON rules for identity. UUIDs are canonical
lowercase strings. SHA-256 references are 64 lowercase hex characters.
Use integers for indices/counts, with unsigned u32 bounds. Reject unknown
keys and duplicate keys, invalid finite numbers and unsupported operation
versions. A byte count, edit count and expanded-cell budget are admitted
before expansion. Authenticated actor/session identities come from the
existing control service, with body declarations matching that context.

| Field | Type and contract |
| --- | --- |
| `schema`, `tx_id`, `actor_id`, `session_id` | Schema u32=1; transaction and session UUIDs; actor is the authenticated principal's canonical service identity. |
| `deployment_hash`, `catalog_hash`, `group_id`, `base_hash` | Deployment/Catalog/dataset SHA-256 and group UUID. A transaction spans one admitted consistency group. Deployment admission resolves the required participants. |
| `expected_objects`, `expected_dependencies` | Lists of unique pairs `object_id, revision_hash`. The coordinator verifies all writes and the full authoritative read/dependency set, including source regions used by derived operations. |
| `edits` | Ordered nonempty list of entries with `object_id, plane, origin, shape, op, values`. Plane is `cell`, `x` or `y`. Axis origin/shape have one component; cell coordinates are `[ix]` for curves and `[ix,iy]` for maps. Origins are zero-based, shapes positive, intervals half-open. Cells use X-major/Y-contiguous packing. |
| `values` and `op` | `set` consumes one value per addressed element; `add` and `multiply` consume one finite typed operand broadcast within the selection or one operand per element, with range checks on results. All values use the exact Catalog units and type rules. `multiply` factors are dimensionless. Axis edits use `set` in the initial profile. |
| Service reply | Tx UUID, outcome, reason/conflicting IDs and current revisions where authorized, resulting revision hash when materialized, and confirmed effective activation evidence when known. After possible partial activation use existing Reconcile status. |

Overlap between edits in one patch is rejected in the initial profile. All
coordinates refer to the unchanged shape in the expected base. Resizing is
a complete dataset operation under CAL-B and may require deployment
re-admission. Axis changes validate the entire resulting axis and any
dependent objects. Validate and expand in the control plane. Apply arithmetic
with checked ranges and the admitted type rules. The numeric kernel above
defines the binary64 arithmetic for the starting structured profile.

Direct entry and paste normalize to `set`; increment/decrement normalize
to signed `add`. For copy/paste the service snapshots authorized source
values, verifies shape/unit/type compatibility and adds source revisions
to the read set. Initial versioned backend recipes for preview are
`linear-fill-v1` (interpolate between selected row or column endpoints in
physical axis coordinates, retain endpoints, require at least two knots)
and `mean3-v1` (average center and up to two adjacent selected cells along
one chosen axis, in low-to-high order, using only the original selection).
Reject missing axes, inapplicable selections and invalid results. The
backend returns a normalized `set` patch bound to that preview revision
and read set. Tool clients present the change and submit it through the
transaction path. Preview and activation use the same validation rules.

### Concurrency and performance

Disjoint write/read sets can be staged concurrently. A coordinator can rebase
onto current Active when every expected written and dependency object still
matches and all group constraints pass again. It records both requested and
effective bases. Changed written object or dependency is a conflict, even
for two different cells in that object in the initial implementation. Return
current revisions to authorized sessions for explicit compare/retry. Reject
stale unknown/retired deployment or group without rebase. No last-writer-wins.
Each patch is all-or-nothing at the local activation boundary. Existing
optional leases can protect edit scopes but do not replace revision checks.

Deduplicate by transaction identity, authenticated owner/session and
canonical request digest. Replays of the same request return recorded
status without another activation. Reusing an identity with different
content or ownership is rejected. Persist request identity and decision with
the existing journal. On restart use journal plus verified active revision
or Reconcile instead of replaying an uncertain change. Undo and redo submit
new authorized inverse or forward patches against current compatible
revisions. Rollback follows CAL-B. Unfrozen working revisions are uniquely
traceable, including any revision briefly active between measurement samples.
Freeze names a selected immutable revision. Tools keep editable views
separate from Active and from frozen references.

| Bank strategy | Trade-off and choice |
| --- | --- |
| Complete double-buffered local images | Simple fixed ownership and atomic bank switch with predictable reads. Offline image construction can consume bandwidth. **Initial implementation.** This does not imply a full dataset upload per cell edit. |
| Immutable object replacements plus revision directory | Reduces preparation copies. Requires multi-object pointer publication and retirement accounting. Candidate for measured preparation bottlenecks. |
| Bounded copy-on-write storage | Can reduce copying of large sparse edits. Adds allocation/pool fragmentation, reclamation and verification complexity. Defer pending measurements. |

Proposed host patch profile is at most 64 edits, 4,096 expanded elements and
256 KiB canonical request, independently admitted per group. Also bound
staged transactions, journal reservations, chunk I/O, concurrent prepares
and durable history. Baseline for interactive performance is **under 50 ms**
from a valid local command accepted at the backend to return/receipt of the
actual confirmed activation. Measure outside RT, with clocks on the same
host or mapped with uncertainty. Include queueing, authorization, validation,
inactive image preparation, boundary wait, readback and confirmation
serialization. Report rejection latency separately. Record task period,
load, edit/region sizes, image sizes, client concurrency, storage mode and
available bank count; publish p50/p95/p99/max and misses. This is a proposed
engineering objective, not a hard real-time acceptance criterion.

<a id="cal-d--recording-and-reconstruction"></a>

## CAL-D · Recording and reconstruction

| Capability | Contract |
| --- | --- |
| D1 Initial checkpoint | At session/retained pre-trigger start record verified active state for every admitted group, including Catalog/deployment and time-domain association. Seed before accepting the interval as reconstructable. |
| D2 Change history | Record each successful activation as a calibration outcome and corresponding dataset checkpoint regardless of signal publication. Include cell/region/axis edits, full activation, rollback and multiple activations between samples. Record a fresh state at boot/deployment/epoch transitions. Failed or aborted attempts remain audit events and do not advance active history. |
| D3 Operating point | Opt-in configured sampling of actual X/Y, interpolated output and dataset hash, with an object UUID and binding/task context. Use source-event or periodic latest-value capture with quality/age; never claim each periodic repeat is a new lookup. |
| D4 Active Cell | Opt-in versioned observation from the actual lookup: indices, per-axis weights, selected boundaries, clamp/extrapolate flags, revision and value. Standard weights and corner order come from CAL-A. For display, the four corner weights in (X-low,Y-low), (X-high,Y-low), (X-low,Y-high), (X-high,Y-high) order are (1−tx)(1−ty), tx(1−ty), (1−tx)ty, tx·ty. Use the actual runtime result rather than recomputing it from display weights. Custom records are explicitly marked app-reported. A full table read produces neither D3 nor D4. |

Use the approved System Core V1 Dataset event (kind 16, subject=group UUID,
schema revision/checkpoint sequence) and Calibration event (kind 13,
subject=transaction UUID, phase/outcome). Their artifact is the verified
dataset hash as in the existing MDF integration. Keep a versioned audit
entry in a manifest-indexed attachment or sidecar with tx, actor/group,
base/target hashes, requested/planned boundary, actual timing, boot,
deployment, Catalog, participants and outcome. Correlate by tx, participant,
boot/epoch, producer sequence and group checkpoint sequence. Retain the
existing fixed event envelope. The session manifest declares the audit
schema and integrity references. A phase with no verified artifact is
preserved in the transaction audit; do not emit a false artifact hash to
satisfy event kind 13.

Record full content-addressed revisions as the initial implementation.
Store each verified canonical artifact once per retention scope, then
emit references per activation. Before manifest publication verify and
persist referenced Catalog, dataset and audit data with existing durability
sequencing. Bounded delta encoding can reduce bytes for high edit rates but
requires approved versioned patch replay, chain limits, integrity and
periodic complete checkpoints. No default cyclic logging of table contents.

Each independently recoverable segment anchors the state of all admitted
groups at its start and references every subsequent change in that segment
until the next boundary. A reader can reconstruct the interval with the
segment, its verified manifest entry and referenced immutable attachments
or sidecars, without earlier MDF segments. Re-emit anchors on rotation
without changing active revision. An anchor captures state immediately before
changes owned by the new segment at its start boundary. For simultaneous events use a strictly
advancing activation sequence per group/owner stream. Order first by
stream identity (domain/epoch, deployment, boot, group and owner) and then
actual mapped activation time and activation sequence for within-stream
ties. Apply transitions at their actual effective boundary. Never derive
a total order across unrelated or uncertain time domains. Preserve local
tick, session mapping quality and uncertainty. Distinguish rollover anchors,
activations and recovery gaps in audit metadata.

D3/D4 identify a lookup by boot, generation, node/core, task, release
sequence, generated instance ID and within-release ordinal. Keep the
dataset hash and stable object UUID. Ordinals distinguish multiple calls
to one instance. Stream compact D3 (inputs/output/identity/status) or D4
(the CAL-A diagnostic record plus envelope) in independently admitted
channels or typed events. Timestamp at lookup or release boundary according
to the configured source contract. Observation selects the configured
instances and cannot change the math. Fast-path observations enqueue
bounded copies only. Record the release outcome with task-attributed diagnostics,
so a failed release cannot be mistaken for a committed signal measurement. Admission separates lookup diagnostics from both
ordinary measurements and mandatory traceability. Optional observation
queues can drop with explicit counters and a known gap. A stale periodic
sample carries age/quality rather than being represented as a fresh lookup.

Reserve mandatory event and checkpoint capacity separately from System
Core periodic channels, optional diagnostics, and the 32,768-channel /
2,048,000 user values/s budgets. Calculate worst bounded activation burst,
artifact size/rate, journal and event records, drain latency, rotation
anchors, retention, CPU and write bandwidth. When mandatory recording or
audit cannot be reserved, reject affected **new** local activations at
control admission; if loss occurs after a decision, retain transaction
journal evidence, mark explicit gap/incomplete and reconcile rather than
blocking a User Core or inventing history. Preserve active, rollback,
referenced and pre-trigger artifacts until no retention owner remains.
After crash verify manifest and dependencies, expose only integrity-checked
intervals, flag unresolved activations and recoverable gaps. Host interruption
tests and independent MDF readback do not qualify physical SSD power loss.

<a id="engineering-service-integration"></a>

## Engineering service integration

WP4.01 binds each authenticated session to its own working view, transaction
scope and admitted measurement session. WP4.02 exposes staged upload,
patch/preview, apply/abort/status, compare/merge/freeze, undo/redo/rollback,
history and offline replay over these services. WP4.04 and WP4.06 provide
the planned map editor, Active Cell visualization and layout-driven
measurement. WP4.10 consumes reconstructed history for offline playback.
WP3.11 admits subscriptions and optional D3/D4 observation independently
of recording or telemetry selectors. Clients render authoritative status
and conflicts and display whether Active Cell is runtime-reported or
app-reported. They never write active native memory. Parameter locking uses
existing optional leases and regular permission checks. Preserve A2L object
mapping, independent XCP DAQ measurement and CDF interoperability; surface
loss of native extensions in import/export. Read-only XCP does not perform
the engineering edits.

## Decisions and release gates

- **Approved:** Four separate paths, local resident immutable lookup,
  complete on-demand activation, authorized cell/region transactions,
  mandatory activation history and optional operating-point/Active Cell data.
- **Derived for specification:** Runtime-mediated lookup and bounded reads,
  atomic double-buffered images, content-addressed revision checkpoints,
  logical patch and observation data, isolation and explicit overload.
- **Proposed defaults:** ABI minor 2 signatures and local image layout,
  binary64 finite profile, clamp/default and explicit extrapolation,
  engineering recipes and host starting resource levels, and the provisional
  under-50-ms local performance objective. The user approved the exact ABI extension and Binary64 layout at reviewed HEAD `7372ac4`. Keep target resource levels provisional until qualified.
- **Separate existing review gates:** ARM hard-float ABI, noncoherent AMP
  placement/barriers/retirement and measured WCET before target admission;
  measured scheduled-apply lead and uncertainty bounds with actual
  participants before deployment. Any change to distributed semantics,
  coherence scope or baseline RT contracts needs separate approval.
  No new network wire format is defined here.

See the [implementation sequence](../text/VCLP_MIP_Rev1.1.md#structured-calibration-plan)
and [acceptance requirements](../text/VCLP_IRR_Rev1.1.md#structured-calibration-requirements).

The [machine-readable reference vectors](structured-calibration-vectors.json)
can be checked with `python ci/check_structured_calibration_spec.py`. The
check exercises this specification and candidate layouts. The work-package
acceptance tests require the eventual implementations.
