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
Acquisition Manager admission, Engineering CLI controls, retention,
native Capture CAN and calibration history remain open. Linux host observations cannot establish RT or physical storage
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
