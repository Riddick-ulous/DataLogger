# R05 development closure · 2026-12-12

R05 is complete as a research and experimental integration tranche. The verified implementation is frozen at baseline `9f9c6b98da9d400eb194838c27b58a784fdfefa9`. The native recorder is experimental and partially verified. MDF-001 through MDF-004 remain partial, production qualification is open, and Python remains the reference and default. Any default switch requires separate explicit approval.

## Approved scope and delivered evidence

The [approval](R05-approval.md) and [R01–R04 report](report.md) authorized evaluation of a C++ shadow recorder with MDF 4.20, bounded block ownership, A/B/C semantics and independently verifiable artifacts. R05 integrated that path into the host runtime with Catalog-driven selection, independent acquisition groups, release-driven and periodic capture, and opt-in Engineering CLI control. The separate load fixture and Engineering service share components but still have distinct transport pumps.

- **A, synchronous native records** share context only for admitted coherent commits. **B, periodic mixed signals** retain exact per-value source provenance, typed bits, quality and local state, including held values. The Engineering host independently reconstructed 256 B channels and 1,024 A or B channels in functional runs. Profile B at 1,024 channels used 55,311-byte rows versus 6,203-byte A rows. Coverage of fallback, stale and never-received inputs and context transitions is incomplete. [Transport evidence](R05-block-transport-linux.json)
- **C, raw frames and events** uses bounded MLSD for CAN/CAN-FD with Fixed-Length disabled. Four logical buses and DLC 0/8/64 were exercised in the native regression. Raw CAN segments were independently readable while acquisition continued. System Core periodic artifacts and the implemented logger lifecycle producer have host evidence. [CAN and recovery evidence](R05-continuous-can-linux.json) · [Provider coverage](R05-core-coverage.json)
- **Calibration and diagnostics** cover immutable dataset references, CAL-D event prefixes, edit and restoration to the original revision without a subsequent measurement, and independently rotated D3/D4 segments based on actual native lookups. Custom reports, failed releases, overlapping revisions and precise boundary anchors remain open. [Combined event evidence](R05-final-events-linux.json) · [Multi-group diagnostic evidence](R05-multi-group-linux.json)
- **Ownership and publication** use preallocated SPSC slots for wide rows, with complete row ownership retained until the FIFO drain finishes. Producers do not wait on storage. Full slots cause explicit losses. Separate mandatory paths preserve their reservations. Finished files and context plans are verified and published through the shared manifest protocol. Host writer termination and manifest failure preserved previously committed segments and excluded orphaned files. Event batches still publish on the Engineering control strand, and resource instrumentation remains partial. [Transport evidence](R05-block-transport-linux.json) · [Recovery evidence](R05-final-events-linux.json)
- **Dependency reproduction** uses stock mdflib v2.3.0 at `2eabc2b3ac89b4bf41d65dc0416ae1d34f1c1f16` via the bounded adapter, and XCPlite at `52c3d13f96a64a144e66cdb567e86cfa95dbfb32` with the repository read-only patch. The fresh multi-ODT build matched the verified artifact and passed all 31 MDF/XCP tests. The older one-ODT guard accounts for the discrepant results. [Recorder build](../../../services/mdf/native/README.md) · [XCP build, options and hashes](../../../third_party/xcplite/README.md)

| Host profile | Independently verified result | Limit of evidence |
| --- | --- | --- |
| 32,768 channels × 1 Hz, 60 scheduled releases | 1,966,080 user values, zero Capture drops, 31,986,800 B, queue peak one | Paced native fixture on tmpfs with fixed mapping and user channels only |
| 1,024 channels × 2 kHz, 60 s | 122,880,000 user values, zero Capture drops, 752,314,840 B. About 2.048M values/s published and 2,027,209/s through segment commitment | Paced Profile A fixture on tmpfs with user channels only |
| Catalog-driven Engineering | Up to 1,024 selected channels per group with independent A/B readback. Separate combined screening included CAN-FD, Core, CAL-D and D3/D4 | Functional host runs. Network DAQ verified separately |

See the retained [implementation history](../implementation-status.md) and [paced load evidence](R05-multi-linux.json) for provenance, measurements, commands and fixture distinctions.

## Transfer of outstanding criteria

The [MDF test specifications](../../test_specs/WP3.04.json), [MIP and gate definitions](../../text/VCLP_MIP_Rev1.1.md) and existing package manifests remain authoritative. The following assignments carry the remaining work into those packages.

| Open requirement | Existing owner and acceptance |
| --- | --- |
| 32,768 simultaneously selected Engineering user channels with the mandatory set | WP1.03 bindings, WP1.10 resource admission, WP3.02 Capture and WP3.11 subscriptions. WP3.04 **MDF-001** owns independent 60-release value, time, quality, count and no-drop evidence. |
| Common Engineering/load backend and combined 2.048 MSa/s | WP3.02 and WP3.04 consolidate acquisition and writer paths. WP3.04 **MDF-002** retains 122,880,000 user samples in 60 s with raw CAN and mandatory events. WP5.08 / SC-E03 owns target mixed-load evidence. |
| Trigger, retention, downloads, verified artifacts and crash recovery | WP3.03 trigger rules, WP3.05 hybrid storage and SC-D03, WP3.06 dataset artifacts, WP3.09 sessions and REG-20. WP3.04 **MDF-004** and SC-D02 retain interruption, restart, scan and explicit gap criteria. Preserve the 60 s pre-trigger, post-trigger and power-off windows. |
| Concurrent network XCP and Profile B validity | WP3.08 / STD-001–004 and SC-D05, with WP3.11 / SC-D06 for sessions. WP3.02 owns Capture validity and discontinuities. WP3.04 **MDF-003** retains mixed-rate, event/change, calibration, DLC 0/8/64 and parallel-read criteria. |
| Remaining System Core providers and events | WP1.13 / SC-D04 owns all 76 channels and 19 event types. WP3.02 and WP3.04 own recording and readback. Unavailable inputs must remain explicitly invalid. Preserve independent mandatory capacity. |
| Remaining CAL-D and D3/D4 semantics | WP3.07 transaction phases, WP3.06 immutable revisions, WP1.05 runtime diagnostic ABI, WP3.11 diagnostic delivery / SC-D06, WP3.02 / SC-D08 and WP3.04 / SC-D01/D02 for artifact, anchor and gap reconstruction. Cover custom/failed/overlapping releases, exact boundaries and diagnostic reservation isolation. |
| Complete resource profiling | WP1.10 admission, WP3.02/3.04 queue, copy, throughput and durability measurements, WP5.08 / SC-E03 system profile. Capture allocations, per-component CPU/RSS, producer execution, acquisition lateness, drain and publication latency under observed stalls. |
| ARM/AMP and physical timing | WP2.03/2.05/2.09 and WP2.11 own AMP, shared memory and target ABI evidence. WP2.06/2.07/2.08 and WP5.07/5.10 own physical acquisition, integration and G2 500 µs evidence. Keep four exclusive User Cores and three independent RT-Thread A7 instances per RK3506B. |
| SSD and power loss | WP3.05, WP2.12 and WP2.14 own storage, power and recovery. WP5.08/5.09 execute physical sustained-load and cut/restart evidence. Host interruption evidence remains separate from physical durability and backup-energy evidence. |

## Next platform tranche in priority order

These are dependency-ready **host or offline slices**. Package acceptance still follows the complete graph. Priority is based on current host foundations and the [RK3506 commissioning evidence and blockers](../../../hardware/p1/BLOCKERS.md).

| Priority | Package and exact direct dependencies | Expected next deliverable and gate |
| --- | --- | --- |
| 1 | WP3.12 Deployment Service ← WP1.06, WP1.03 | Connect verified ICD-09 manifests and generated bindings to the admitted native replacement path. Persist and verify previous-good restoration and generation retirement. Extend REG-09/10 with native readback before widening to target deployment. |
| 2 | WP1.06 Lifecycle ← WP1.05, WP1.07. WP1.14 System State Machine ← WP1.06, WP1.13 | Establish a tested host quiesce/activate/fail/restart sequence using the existing scheduler and lifecycle APIs. Demonstrate safe callback retirement and owner-visible fault state under AC-1.06-01 and AC-1.14-01. |
| 3 | WP1.04 Signal Store ← WP1.01, WP1.02, WP1.05. WP5.03 Virtual ECU ← WP1.04, WP1.05, WP1.07, WP3.01, WP5.02 | Exercise multi-signal peer resnapshot, session generation changes and invalidation at task and Engineering consumers with host fixtures under SIG-001–005 and SIL criteria. Carry production transport integration into WP2.05 and WP3.13 after their AMP and deployed time prerequisites. |
| 4 | WP2.10 Dynamic ELF Loader ← WP2.09, WP1.06. WP2.09 ← WP2.03, WP2.05, WP1.05, WP1.07 | Prepare an offline corpus and host validation harness for the approved ELF/PIC, ABI, relocation, import and lifecycle contract. Specify AC-2.10-01 negative and recovery fixtures. Target execution and qualification follow static runtime and AMP bring-up. |
| 5 | WP4.01 Engineering Library ← WP3.01, WP1.02. WP4.02 CLI/Python API ← WP4.01 | Extract reusable session and Catalog plumbing and expose native deployment status and previous-good outcomes when priority 1 supplies them. Demonstrate authorization and generation-safe reconnect in the Virtual ECU. Carry SysAdmin deployment UI into WP4.07 after WP4.04 and WP3.12. |

Use the factory commissioning lane for WP2.01/2.02 in parallel with these host slices. Continue WP2.03 only with board access and the target boot contract. Vendor Buildroot commissioning is evidence for the bench procedure and does not qualify the RT-Thread runtime.
