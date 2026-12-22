# BUILD-011C-02 / 011C-03A — physical RAM coordinator and read-only Windows service

Status: targeted **Host PASS**, hardware and Windows NOT_RUN. No bootloader,
flash, firmware layout, production ICD, project generation or full Engineering
session changes. RT-B remains outside this increment. Central baseline
`cde2dfb5b568c6bbb6d44845130c3237884bbb57`.

## Implementation

* The original seed ZIP was checked against its five SHA-256 entries; all 18
  original tests were reproduced with the pinned local Tools files before
  importing the seed. `SEED-*` files preserve original provenance (manifest
  filenames refer to the original archive, not the renamed evidence files).
* `vclp_rk3506_transport.py`: existing R02B client, canonical FIT and TFTP
  operations unchanged at the wire boundary. Coordinator can now pin the
  entire previous boot tuple in addition to the FIT hash. Receipt schema and
  firmware-only scope are checked before reconciliation.
* `vclp_rk3506_link.py`: identity-bound description and read-only two-status
  liveness probe, based on actual management responses. Target CID is the
  enrolled CID hash validated by the R02B reply parser. Neither project
  generation nor logical ECU identity is reported as known.
* `services/deployment/physical_ram.py`: scoped LocalDeployment subclass and
  runtime adapter. Uses the existing `DeploymentManifest`, authorization,
  admission and verified `ComponentStaging` contracts. Exactly one RT_A
  firmware component, no apps or other processors. The owner generates the
  UUID and writes `IN_DOUBT` with manifest bytes hash, raw component and
  canonical FIT hashes, CID, baseline boot/FIT, owner incarnation and fixed
  receipt filename before transport activation. The transport writes its
  own `IN_DOUBT` receipt before the one reboot commit. Receipt fields must
  bind to the journal. `RAM_VERIFIED` is not ICD-09 `COMMITTED`; active,
  previous-good and project generation are not inferred. Full project
  methods explicitly fail. Restart reconciliation never sends a reboot,
  transfer, prepare or commit. Missing, mismatched and only PREPARED receipts
  fail closed; an operator must investigate them rather than retry.
* Linux uses unmodified LocalDeployment fsync/atomic replacement and
  directory sync. Windows-only subclass overrides directory persistence
  locally; Windows crash durability not qualified. The enclosing service
  must exclusively own its trusted journal directory, including across
  restart; multi-process fencing is not implemented. Existing staging still
  needs Windows-specific wiring for actual mutation. The Windows read-only
  service below does not instantiate a mutation-capable coordinator.
* `physical_bench.py`: minimal separate localhost process using the existing
  experimental newline JSON `identify` framing. Only that read-only command
  is allowed. No HELLO/Engineering session, FindSys discovery or deployment
  operations; not a new production Engineering stack and not a logical ECU.
  The actual RT-A Management UDP client is used; no synthetic measurements.
* `ibn_rt_a_readonly.ps1`: local helper pins, isolated NIC and no TFTP check,
  service startup, two independent liveness probes, known persistent FIT,
  boot/heartbeat continuity, evidence capture, shutdown. Does not send a
  reboot, transfer or storage command. Explicitly excludes `qualify` because
  the legacy qualifier also sends an unarmed reboot commit as a negative test.

## Host evidence

Run from `VCLP/` on Linux/WSL with Python 3.11+ (actual tests: Python 3.13.5):

```bash
export VCLP_RK3506_TOOLS=/mnt/d/VCLP/Tools
export PYTHONPATH="$PWD:$PWD/platform/rk3506/transport"
python -m unittest -v test_rk3506_transport test_physical_ram
# For the additional 011C-04 suite, set VCLP_011C_IMAGE to the reviewed AMP image.
python -m unittest -v test_ibn_011c04
```

The CTest deployment suite and FL08/Q3 run the in-tree owner-lock,
CAN-read and 05B observation tests. The commands above remain separate
bench tests with pinned external inputs. They require the original
Tools files and, for 011C-04, the reviewed image. Report their outcome
separately from CTest/Q3.

The four legacy files remain in the local Tools directory, unchanged; see
`SEED-README.md` for exact SHA pins. No operator registry is required by host
fixtures. In this execution environment the original `local.py`, `manifest.py`
and `staging.py` were reconstructed from Central and checked against their
Git blob IDs respectively `6f6d0802c32faa32e0a7396f7cfec517772f36c9`,
`a37e816e1238229ee2d324220f98e8a226068a88`,
`ffce9080340f56106872c0a11a04e0bf3a2b310e`. The tests use those actual classes,
real pinned FIT parsing, simulated target/TFTP activation, real local child
process lifecycle tests and real UDP/TCP loopback for read-only identity.
`HOST-TRANSPORT-TESTS.txt` and `HOST-COORDINATOR-TESTS.txt` contain executed
results: 18 + 20 tests. Existing complete repository regression, plan
validator, CI, SDK build, native Windows execution, target boot and hardware
CAN/timing qualification remain NOT_RUN. No WP closure is claimed.

## First physical integration (operator)

Only RT-A powered, ETH1 isolated, TFTP stopped. Do not connect any vehicle or
change RT-B. Run in PowerShell, from the repository root:

```powershell
& .\VCLP\platform\rk3506\transport\ibn_rt_a_readonly.ps1
```

If local execution policy blocks this particular script, start a separate
PowerShell process with `-NoProfile -ExecutionPolicy Bypass -File` for this
script only. Optional `-Tools`, `-Registry`, `-EvidenceRoot`, `-Port` override
local paths; the service is always loopback-only. Original registry stays local.
The script records two JSON statuses and service logs under the evidence root.
Expected: RT-A `10.77.1.11`, persistent source 0, zero transaction, FIT
`bc1b676091f1227c5eafc3f945230e85bd8e29d49f92fbd5a82938ecf2ec8af8`,
unchanged boot epoch across both observations, 3 progressing heartbeats,
platform/workers/ready=1, healthy=7, fatal/core errors=0. Any mismatch aborts,
ends the local process and preserves evidence. No automatic reboot, reset,
firmware transfer or physical recovery. Send only sanitized evidence.

Next: physical read-only IBN evidence, compose the authorized physical
coordinator with existing Engineering owner and local exclusive lock, then
explicit operator-gated RAM firmware activation. BUILD-011C-05 passive CAN and
BUILD-011D static ARM remain separate work. Full release and deployment trust
qualification, persistent activation/rollback, production RK3576 service,
RT-B enrollment, actual project generation and previous-good readback remain
open. No claim that FIT verification alone establishes project execution.
