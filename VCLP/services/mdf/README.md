# WP3.04 — host library interoperability probe

This is a bounded MDF 4.2 candidate evaluation, **not** the VCLP writer.
`poc.py` writes two rate groups, explicit quality channels, integer source
nanoseconds, three raw CAN payload sizes (0/8/64 bytes) and two dataset events
using asammdf 8.8.35 (LGPL-3.0-or-later). The test opens the result with the
independent mdfreader 4.8.1 (GPL-3.0-or-later) and checks values, quality,
timestamps, payloads and event IDs. The raw CAN group is a **custom probe**;
`standard_can_probe.py` separately writes an MDF4 CAN Bus Event channel group
with the standard `CAN_DataFrame.*` fields, CAN source metadata and 0/8/64-byte
payload cases. The regression checks bus-event flags and the writer's CAN map,
then uses independent mdfreader to check IDs, DLC, length, bus, source time,
payload and timestamps. This establishes host library interoperability for
the tested frames, not a production Raw CAN capture path. mdfreader is
test-only and no library code is
vendored. Transitive versions are pinned in `ci/mdf-poc-requirements.txt`.

From VCLP, after installing that requirements file into an isolated venv:

```sh
python -m unittest discover -s tests/mdf -p 'test_*.py'
```

Open: sustained capture-adapter input with the approved mandatory system profile,
concurrent Raw CAN/events, calibration checkpoint history, concurrent read,
bounded capture queue, power-cut recovery and production writer selection. No MDF-001–004
acceptance claim follows from this small probe.

`session_probe.py` adds a Linux host-only commit/recovery probe. It finalizes
the MDF file, fsyncs it, atomically renames it, then fsyncs an atomic manifest
with the segment checksum. A scan reports complete, missing, mismatched,
orphan and still-open segments separately. Tests inject an interruption after
the segment rename and verify the completed file with the independent reader.
The probe does not repair open files or establish a power-cut loss bound.
`commit_segment` now accepts any finalized MDF segment writer. A host
integration test passes the bounded queued stream writer through that path:
one committed stream is reopened by mdfreader; a second stream interrupted
after the segment rename is classified as an orphan, never silently counted
as committed. A Linux subprocess test also sends SIGKILL to the queued stream
writer at that barrier and verifies the orphan's full contents independently.
The other three process-kill barriers remain tested with the small writer
probe. This does not yet make either path a production session manager.
The host regression also kills a separate writer process with `SIGKILL` after
open-file sync, segment rename, temporary-manifest sync and manifest replace.
On restart it checks prior committed segments and classifies the new segment
as open, orphan or complete as appropriate. Independent mdfreader reopens
committed segments. This exercises process interruption; SSD power loss and
the production writer remain unverified.

`tests/mdf/load_profile.py` is an explicit, bounded host load experiment. It
generates the MDF-001 and MDF-002 user-channel shapes with 60 seconds of
synthetic source timestamps, one quality channel per user channel, then uses
mdfreader to check channel counts and every value/quality sample when
`--verify-all` is set. It records file hash, file size, process CPU/wall time
and peak process RSS in a JSON report beside the generated MDF. Run from VCLP:

```sh
python tests/mdf/load_profile.py --channels 32768 --rate-hz 1 --duration-s 60 --verify-all --output out/mdf-benchmark/slow-32768.mf4
python tests/mdf/load_profile.py --channels 1024 --rate-hz 2000 --duration-s 60 --verify-all --output out/mdf-benchmark/fast-1024.mf4
```

These are offline synthetic files, not a 60-second sustained capture or an
end-to-end logger. The mandatory system-channel profile, Raw CAN/event load,
concurrent download, SSD durability and target performance are not included.

`tests/mdf/stream_profile.py` separately paces bounded one-second batches and
extends a single MDF4 group instead of assembling the full sample matrix
before writing. Its regression checks multiple batches through mdfreader.
For a 60-second host experiment run:

```sh
python tests/mdf/stream_profile.py --channels 1024 --rate-hz 2000 --duration-s 60 --output out/mdf-stream/fast-1024.mf4
```

The paced probe now uses a two-block bounded host Capture-to-Writer queue.
`capture_queue.py` provides that reusable host handoff with FIFO order, peak
occupancy and an explicit rejected-block count. The producer's blocks remain
immutable once submitted. This is not the target capture IPC or RT queue.
`--can-frames-per-bus-s N` adds a deterministic four-logical-bus DLC8 profile
to the standard CAN Bus Event group. `N` is an explicit host input rate; it
does not model 1/4-Mbit/s electrical timing or establish G2 bus-load acceptance.
The independent `verify_stream.py` accepts the same option and checks every
generated CAN ID, bus, source timestamp and payload, alongside every user
value and quality sample. The 60 s × 5,000 frames/s/bus host result is in
`architecture/verification/WP3.04-four-bus-20k-60s-linux.json` with its
matching independent reader report. The host bus-event schema does not yet
carry the ICD-05 FDF/BRS flags from an actual CAN_RAW acquisition record.
The synthetic producer never waits for space: a full queue is an explicit
failure, and the CLI writes a nonzero JSON result. A test-only writer-delay
option injects stalls to exercise this path. Successful runs record peak queue
depth and zero rejected blocks. This Python queue does not prove target RT
allocation, blocking or admission behavior.

The paced probe adds one standard CAN Bus Event group (DLC 0/8/64), a
dataset event per second and ten **provisional** one-Hz system channels. All
are generated during the same paced write loop. This is synthetic host-side
generation/writing with no target input. The exact mandatory
system-channel list and rates remain open in GA-001; this representative set
cannot establish its acceptance.
`verify_stream.py` performs a separate full-channel, full-sample read plus
Raw CAN/event/system-channel checks with mdfreader and records a SHA-256-matched
JSON report for the one-second batch profile. Example:

```sh
python tests/mdf/verify_stream.py out/mdf-stream/fast-1024.mf4 --channels 1024 --rate-hz 2000 --duration-s 60
```
