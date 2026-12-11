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

The opt-in live fixture records the committed outputs of task 9 while two
separately compiled native task instances execute. Its Capture SPSC queue
preallocates a configurable number of batches of up to 512 outputs. The
producer only submits typed commits. The asynchronous consumer owns the
borrowed slot during native binary export, then releases it. The writer
owns a separate 64 KiB assembly block. Backpressure from the pipe or the
writer can delay drain and exhaust the Capture queue. Such exhaustion is
counted at the producer and terminal loss is persisted in
`shadow.json`. A successful writer exit alone cannot commit the segment.
After drain, the existing segment helper syncs, checksums and commits the
file. The runner exhaustively checks the fixture's committed result.

Profile A admits a fixed source context, contiguous commits and no
parameter revision. The offline two-task Python comparison remains
available through `ci/run_r05_shadow.py`. Profile B qualification takes
validated Catalog handles and compiles a periodic mixed-width plan with
the initial exact 50-byte provenance suffix per scalar. The native sink
takes prepacked rows for this qualification. Live periodic snapshot
assembly, source and revision dictionaries, semantic transitions and
Profile C still require integration.

The adapter is the only dependency on private mdflib headers
`mdf4writer.h`, `cg4block.h`, `dg4block.h` and `dt4block.h`. It
uses `GetLastDg4`, `PrepareForWriting`, `SetDataPosition`, the DG
record-ID/group/data-block accessors, the CG width/sample-count accessors,
and the DT data position and block-size update. It uses the writer's
protected file name and MDF object for exclusive file creation and
metadata writes. The stock worker and sample queue are inactive. No
upstream patch is required.

The harness selects the recorder and starts and drains a finite recording.
Acquisition Manager admission, Engineering CLI controls, automatic
rotation, native CAN and calibration history are open. Linux host
observations cannot establish RT or physical storage qualification.
