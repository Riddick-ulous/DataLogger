# Experimental R05 native recording

Python is the production default. On Linux, build the host fixtures and
use the pinned MDF Python environment for verification. The mdflib checkout
must be clean at `2eabc2b3ac89b4bf41d65dc0416ae1d34f1c1f16` (v2.3.0).
Keep the recorder executables outside the host preset build directory,
which a clean host build may replace.

```sh
python ci/run_host.py
sh services/mdf/native/build_shadow.sh "$MDFLIB_SOURCE" "$MDFLIB_BUILD" /tmp/vclp-r05-live
sh services/mdf/native/build_shadow.sh "$MDFLIB_SOURCE" "$MDFLIB_BUILD" /tmp/vclp-r05-b profile_b
python ci/run_r05_live.py /tmp/vclp-r05-live /tmp/vclp-live-run --hz 200 --seconds 10
python ci/check_r05_live_stall.py /tmp/vclp-r05-live
python ci/check_r05_storage_fault.py /tmp/vclp-r05-live
python ci/check_r05_profile_b.py /tmp/vclp-r05-b
python research/recording/audit_mdf4.py --native /tmp/vclp-live-run
```

For the two-origin host run, use a destination with at least 0.8 GB available
for the 60-second MDF files. A tmpfs run measures the connected host path
and file-format costs, without establishing storage-device performance.

```sh
python ci/run_r05_multi.py /tmp/vclp-r05-live /tmp/vclp-live-two --seconds 10
python ci/run_r05_multi.py /tmp/vclp-r05-live /tmp/vclp-live-rotating --seconds 10 --segment-seconds 2
python ci/check_r05_multi_stall.py /tmp/vclp-r05-live
python ci/check_r05_live_profile_b.py /tmp/vclp-r05-b
```

Each admitted origin owns a preallocated Capture SPSC queue, worker,
pipe, writer process and MDF stream. One worker owns a borrowed slot
during native binary export, then releases it. The producer only submits
typed commits. Writers own separate 64 KiB assembly blocks. Pipe and
writer stalls can delay an origin's drain and exhaust its Capture queue.
The host orchestrator persists explicit INCOMPLETE status and origin
loss counts. Rotating writers finalize and sync each file, then signal
readiness with an atomic rename. The coordinator publishes verified
segments online as later files are written. The unrotated case commits
after drain. An immutable, manifest-bound plan maps segment numbers,
source identities and release spans before acquisition begins. Capture and writers are native
C++. Python starts processes, publishes manifests and verifies the results.

Profile A admits fixed coherent sources and contiguous commits with no
parameter revision. The offline two-task Python comparison remains
available through `ci/run_r05_shadow.py`. The Profile B compiler consumes
validated Catalog handles and emits the initial exact 50-byte provenance
suffix per scalar. The native periodic qualification follows two UInt32
Capture origins at different rates and retains the original publication
metadata on held values. The separate prepacked test covers all twelve
scalar types. Generalized live snapshot selection, dynamic source and
revision dictionaries, context transitions and Profile C remain open.

The adapter is the only dependency on private mdflib headers
`mdf4writer.h`, `cg4block.h`, `dg4block.h` and `dt4block.h`. It
uses `GetLastDg4`, `PrepareForWriting`, `SetDataPosition`, the DG
record-ID/group/data-block accessors, the CG width/sample-count accessors,
and the DT data position and block-size update. It uses the writer's
protected file name and MDF object for exclusive file creation and
metadata writes. The stock worker and sample queue are inactive. No
upstream patch is required.

The harness selects the recorder and starts and drains a finite recording.
The separate Engineering service backend is described below. Retention and
native Capture CAN remain open. Linux host observations cannot establish RT or physical storage
qualification.


The wide host path admits one fixed UInt32 Profile A origin with 32,768
channels at 1 Hz. The Capture pool has four typed batches and the MDF
writer uses a 256 KiB block. The test checks every channel and publication
field through an independent MDF reader:

```sh
python ci/run_r05_capacity.py /tmp/vclp-r05-live /tmp/vclp-wide --seconds 60
python ci/check_r05_online.py /tmp/vclp-r05-live
python ci/inspect_r05_recording.py /tmp/vclp-live-rotating --stopped
```

Use `--stopped` only after confirming the writer has exited. The inspector
leaves files intact, reports committed segments and lists unverified
release ranges. It does not promote interrupted or orphaned files.

## Engineering service backend

Build the Profile B writer and pass its executable path to the CLI using
`--native-writer`. Start an authorized `--editable` session, then send
the following JSON-lines requests. Use a fresh recording directory.

```json
{"command":"record-start","backend":"native","path":"/tmp/vclp-engineering-recording","objects":["00000000-0000-0000-0000-000000000002"],"interval_ns":0}
{"command":"frame"}
{"command":"measure"}
{"command":"record-status"}
{"command":"record-stop"}
```

The current Catalog admission accepts an ordered unique selection of up
to twelve committed Virtual ECU outputs. Use `"profile":"A"` for a
coherent single-owner group or `"profile":"B"` for a group that may
contain independently paced origins. The FIFO is configurable with
`fifo_bytes`, subject to OS admission.
The interval gates actual publications. It does not generate periodic held
samples. Optional `lease_ns` and `record-renew` use the Virtual ECU's
logical engineering clock. Acquisition Manager owns the admission. The
recorder route exclusively consumes native committed values through a 4 KiB
nonblocking FIFO, while Engineering retains its independent display queue.
Status reports accepted FIFO records, losses and pending bytes. A record
counts as durable only after successful drain and manifest commitment.

The MDF carries compact calibration revision references. Its manifest binds
a sidecar with the Catalog hash, source context, immutable artifact references
and typed calibration checkpoints/events. The verification helper in
`services/mdf/native_calibration.py` rejects corrupted or missing artifacts.
Profile C, System Core and full CAL-D including D3/D4 remain open in this backend.

```sh
python ci/check_r05_engineering_native.py /tmp/vclp-r05-b
```

Set `"segment_rows": 2` on an experimental native `record-start` to
exercise online rotation. The native writer releases finalized files at
the configured row boundary. Engineering frame/status requests and drain
publish available files through the same coordinator as the load harness.
Each rotating segment has an immutable manifest-bound plan. A separate
`calibration-events.mf4` is published at stop, using the typed Core V1
record layout for calibration events. Its finalized checksum is in the
session plan. Optional `event_capacity` admits 1–256 calibration records.
Exhaustion blocks admission of the next recording-dependent activation
and marks the native session incomplete.

```sh
python ci/check_r05_engineering_rotation.py /tmp/vclp-r05-b
```

For bounded MLSD raw capture, build the additional writer:

```sh
sh services/mdf/native/build_shadow.sh "$MDFLIB_SOURCE" "$MDFLIB_BUILD" /tmp/vclp-r05-can raw_can
python ci/check_r05_native_can.py /tmp/vclp-r05-b /tmp/vclp-r05-can
```

Pass `--native-can-writer /tmp/vclp-r05-can` to the Linux Engineering CLI
and request `"raw_can":true` at native recording start. Raw CAN and System
Core files are finalized at stop. The Core artifact includes all approved
periodic channels, with unavailable providers explicitly invalid.

For independent Profile B capture, set `"periodic":true`, configure
`interval_ns` (at least 1 ms in the current host profile) and optionally
`phase_ns` within the first interval. `--realtime` drives native
acquisition and Core sampling from the host monotonic clock even when
standard input is idle. For deterministic SIL use `advance-clock` with
`delta_ns`. A zero advance samples after any preceding same-time
publication. The backend reports missed intervals and does not backfill.

Use `record-add-group` with `group` 1–3, a Catalog `objects` selection
and the same profile/interval/phase/FIFO/rotation parameters as recording
start. It writes within the primary session as `group-N/`. Use
`record-stop-group` to drain just that group. The primary session owns
the mandatory streams and final stop drains the remaining groups.
Use `"diagnostics":[3,4]` on primary recording start to opt into either
native lookup stream. Each has a separate bounded FIFO and MDF artifact.

Use `block_count` (0–64 in this Linux host profile) to admit preallocated
measurement transport slots. Groups wider than 64 selections default to
32 slots. The current Engineering Catalog profile admits up to 1,024
selected channels per group. `diagnostic_segment_rows` enables independent
D3/D4 rotation and manifest-bound per-segment plans. The default 0 keeps
the stop-finalized diagnostic files. Smoke tests:

```sh
python ci/check_r05_block_transport.py /tmp/vclp-r05-b
python ci/check_r05_multi_group.py /tmp/vclp-r05-b --can-writer /tmp/vclp-r05-can
```

Enable online raw CAN segments with `"raw_can":true,"can_segment_rows":N`
on primary recording start. The session publishes verified segments under
`raw-can/` while recording continues. A row limit of zero retains the legacy
stop-finalized file. Replay the combined probe with `--kill-can` or
`--interrupt-manifest` to exercise interruption and recovery scanning.

Set `"online_events":true` at native recording start to verify CAL-D and the
logger lifecycle through separate online manifests. The event mode writes
one bounded control-plane batch at a time, and measurement plans bind the
event prefix used for reconstruction. The combined probe supports
`--interrupt-events` and `--kill-events` for CAL-D failure checks.
