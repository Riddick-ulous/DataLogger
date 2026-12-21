# SN01 passive CAN reference project

This fixture uses the existing Project Builder, native lifecycle, scheduler,
Signal Store, calibration and Python MDF services. Buses 0, 1 and 3 use
Classical CAN. Bus 2 uses an extended CAN FD frame. The control application
applies a curve and scalar Gain at 40 ms. The monitor consumes its published
value at 80 ms, looks up a map and emits a Boolean trigger. The fixture
currently uses one task per application.

`expected.json` contains the exact passive RX vectors and expected decoded
and native values for the stock and tuned Datasets. The connected task saves
`stock` and `tuned` through the Dataset service. Dedicated credentials and
local device state are generated in a temporary directory. The checked-in
SysAdmin workspace uses the stable Catalog UUIDs. Live diagnostics require
the declared Active Cell admission and the generated
`PROJECT_LOOKUP_INSTANCE` argument.

Run from `VCLP/` in the pinned MDF environment.

```sh
python -m unittest discover -s tests/engineering -p test_sn01_reference_project.py -v
```

The connected test runs deterministic plan compilation, the Host build,
discovery and authenticated metadata staging, trusted local owner startup,
four-bus receive, Measurement, Working Calibration, Live Telemetry, automatic
recording, a native trigger, session download, independent MDF inspection,
and owner restart. It intentionally closes the recording during the
post-trigger window and checks the resulting INCOMPLETE session. The
60-second pre/post period is exercised separately by the logical-time
retention regression.

## Static ARM compiler handoff

The hardware worker can generate a plan without invoking a Host compiler.
Run from `VCLP/` in a disposable copy since the builder writes alongside the
project file.

```sh
python -c 'from engineering.sysadmin.project import build; import sys; print(build(sys.argv[1], plan_only=True)["plan"])' /path/to/project.json
```

`project-plan.json` identifies the project, ABI, per-application source,
token header and link symbol, and SHA-256 for each file. The plan includes
canonical Catalog, initial Dataset, Logging Table, decoded CAN route and
binding metadata, and the task resource declarations. The reference
sources have no project-local includes other than the generated tokens.
The ARM build supplies the released `contracts/abi/vclp_abi.h`, compiles each
source with its listed entry symbol, links it with the admitted RT endpoint
and static lifecycle, and produces its own ICD-09 Target artifacts. The
connected test verifies that the Catalog, Dataset, Logging Table and resource
bytes match the Host deployment. The plan contains no Host executable and
does not authorize target deployment.

For a project with additional native tasks, the same export adds the
task declarations and binding tables under `tasks` in `bindings.json`.
Each entry identifies its owning application, descriptor task ID, User
Core, period, input and output tokens, and execution budget. Import the
task budgets from `resources.json` alongside the application's primary
task. The plan's `owner_tick_ns` describes the Host dispatch cadence.
The ARM runner must schedule the declared per-task periods through the
admitted target scheduler. The checked-in Sprint 10 fixture keeps its
original one-task-per-application configuration.

The reviewed worker uses the Luckfox SDK's Arm GNU 10.2.1 toolchain
(`gcc-arm-none-eabi-10-2020-q4-major`) for Cortex-A7 ARM state and hard-float
(`-mcpu=cortex-a7 -marm -mfpu=neon-vfpv4 -mfloat-abi=hard`). The compiler and
SDK image composition artifacts were unavailable in this Host environment.
The worker owns the GCC 10-compatible scalar helper and the target link
audit. Preserve its Core1 hard-float and private load-segment checks and the
R04 reference payload checks when composing the first reference image.

Hardware review used `vclp-hardware-development` revision
`b1bfc51f19d43fba2130c25b946326feaa8d2370`. The branch's 011D03A report
provides build-only evidence for a Core1 static task probe. It still needs
the pinned ARMv7-A hard-float compiler and admitted SDK/FIT composition,
actual target execution, and integration with passive CAN HAL, per-core
memory and IPC, scheduling, timestamps and calibration bank identity.
WP2.09 owns the static runtime. WP2.10 owns subsequent independently
loadable ELF support. The ECU Linux coordinator owns production
deployment and recovery. Windows is the approved isolated development
surrogate. The diagnostic RAM firmware path alone cannot report a
committed project. RT-A and RT-B recovery, physical timing, target
storage, and power-loss qualification remain separate gates.
