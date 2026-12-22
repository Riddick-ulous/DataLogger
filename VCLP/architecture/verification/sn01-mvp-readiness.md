# SN01 MVP readiness

Baseline `c1a4a3e3d3f7d37f23cbe0c5ad16aa3fcaa07425`. Start with a
standalone passive programmable CAN logger and the Engineering workflow
from discovery to independent offline reading. The acceptance criteria below
remain owned by their current work packages. Host evidence covers the
existing loopback/native SIL profile.

## Legacy implementation and reuse

| Source | Inspected revision and scope |
| --- | --- |
| DataLogger `main` (L) | `6c0b2e620fdeea8322f3bd671b1d2e86f39d662d`, `SoftwareV2` Engineering tools and device runtime, plus the older `Software/firmware` and `Software/raspi` stacks. |
| `MCU_Sim` (S) | `0d14dcfc6c853a9d39591bab8c0caa80c7177ff2`, `SoftwareV2` launchers, project composition, CAN integration and test fixtures. |
| Reachable history (H) | `2c23cc6` network-first runtime and boot orchestration, `d55b912` richer SysInspector picker, `53f07be` session/heartbeat and GUI startup, `4fe7712` pre-cleanup tree, `d6acd1d` removal from the VCLP branch. |
| VPE (V) | `8c12c8ec30da8b5f6a9a2e3338f6d770a73fc944`, `VCLP/architecture/vehicle_engineering`. Reviewed VE-ADR-008/009/010/014, owner-accepted VE-AR06 and the SysInspect integration proposal. Reuse the native WP5.03 lifecycle and existing display/data workspaces. Physical models and solver work stay on the VPE track. |

The remote advertised six branches and no tags at the audit. The frozen
Function Library and its integration branch contain the current VCLP stack.
The prior audit records the pinned ClusterManager workspace and analysis
sources and first-party reuse authorization. Legacy manuals describe the
network and CLI demonstrations. No screenshot or video artifacts were found
under the accessible legacy SoftwareV2 paths. Current linked screenshots are
from the VCLP connected Qt checks. The earlier audit executed 37 MCU_Sim tests
with its built-in DBC parser and 53 ClusterManager component tests. It also
observed an optional cantools 40.7.1 failure on the legacy FD test's
`VFrameFormat`. This sprint used those historical results and ran the current
VCLP workflow. Effort is an estimate in focused engineering days for usable
host migration and excludes physical qualification.
[Detailed Engineering reuse audit](engineering-reuse-assessment.md)

A = reuse directly, B = reuse with an adapter, C = port selected components,
D = refactor existing implementation, E = replace with justified implementation,
F = no previous implementation found in the accessible sources.

| Capability | Legacy source, behavior and historical evidence | Compatibility, limits and migration |
| --- | --- | --- |
| Discovery, connect and status | L/S `SoftwareV2/findsys/service.py`, `sysadmin/scripts/{findsys,findsys_helpers,discover_devices,device_control}.py`, `sysadmin/tests/test_session_state.py`. Multicast device/slot discovery, selection and session leases. Older `Software/raspi/src/datalogger/discovery.py` and `tests/test_discovery.py`. | **B** for selection, freshness and status presentation using VCLP incarnation-bound HELLO. Legacy TOML registry and custom slot/heartbeat protocol are incompatible with ICD-12. Host reuse exists. Estimate 1–2 days for target profile UX after transport is ready. |
| Create/open project and configure apps | S `SoftwareV2/sysadmin/scripts/{new_project,gen_config,gen_log_layout,build_artifacts,deploy_project,push_artifacts,run_example}.py` and `core/project_artifacts.py`. TOML project picker, component generation, staged grouping and simulated build/deploy/counter demonstration in `docs/IMPLEMENTATION_STATUS.md`. | **B/C** for picker, configure/build/review sequence and evidence. Legacy Python modules/STM artefacts, direct copies and simulation roots do not compile or admit VCLP applications. Use ICD-09 bundles, typed Catalog bindings and real native build/readback. Estimate 3–6 days for a narrow supported host project builder. |
| DBC import, configuration and raw CAN monitor | S `SoftwareV2/sysadmin/core/dbc_can_workspace.py`, `scripts/{import_dbc,can_monitor,channel_browser}.py`, `sysadmin/tests/{test_import_dbc,test_dbc_can_workspace}.py`, `projects/PICU_A100/firmware/runtime/tests/test_can_phase5_e2e.py`. Scoped names, role assignment, build artefacts and non-consuming bounded event tap. | **C** for editor/view behavior and non-consuming monitor. Optional cantools/fallback parser and STM SPI/TOML protocol differ from ICD-05. Current VCLP DBC preview is standard DLC8 RX. Distinguish preview, build, activation and TX admission. Estimate 2–4 days for an admitted RX editor/monitor once a device tap is exposed. |
| Live parameter measurement and tuning | L/S `SoftwareV2/sysadmin/live/live_gui.py` and device `projects/PICU_A100/firmware/runtime/live_stream.py`; S `spi_comm/telemetry_bridge.py`, `can_processing/parameter_store.py`, `tests/test_can_parameter_store.py`. Instrument display, freshness and capability-gated controls. | **B/C** for UI and stale/invalid behavior. Separate slot JSON, persisted CAN state file and Python polling cannot be the authoritative RT data path. Reuse VCLP acquisition, Catalog and authorization. Existing host workflow. |
| Scalar, curve/map editors and datasets | S `SoftwareV2/sysadmin/scripts/gen_config.py`, `params/{pi_params,stm_params}.toml` and Live GUI controls provide scalar/config templates. The audit found no equivalent connected curve/map transaction, Active Cell or dataset editor in the older source. | **C** for scalar affordances, **F** for the missing historical workbench capabilities. Reuse the VCLP Qt Calibration Workbench **A**, with revision, compare/restore and native bank. Target CAL01–27 evidence remains open. |
| Dashboards and telemetry | L/S `SoftwareV2/sysadmin/{layouts,live/layout_runtime.py,live/live_gui.py}`; S `core/live_layout.py`, tests `test_layout_loader.py`, `test_channel_catalog_live_layout.py`. JSON-lines socket, batching, numeric, status, gauge, graph and table. | **B/D** for view behavior and layouts. Current VCLP Qt imports selected layout bindings with explicit UUID mapping. The prototype's per-slot delivery, heartbeat and file polling are replaced by the one-profile Acquisition Manager and bounded relay. Host reuse exists. Estimate 1–3 days for broader SysInspect live selection/layout controls. |
| Recording configuration and startup | L/S `SoftwareV2/sysadmin/scripts/gen_log_layout.py`, `projects/PICU_A100/firmware/runtime/{power_on,runtime_manager,simulate_logging}.py`, `logger_core/{scheduler,writer}.py`. Manual log flag, independent ticking and lap index demonstrated by `run_example.py`. Older `Software/raspi/tests/test_integration_logging.py` and STM `Software/firmware/tests/test_app_loop.c`. | **C/E** for lifecycle/start-stop UI and configuration affordances, replace DLG2 writer and soft Python/STM transport or subprocess coupling with existing VCLP runtime, ICD-08 and the Python MDF default. No legacy recording format is admitted. Estimate 1–2 days for first connected controls, then target startup/recovery. |
| Session browse and download | L/S `SoftwareV2/sysinspect/tools/{sysinspect_menu,list_laps,laplist_utils,download_logs}.py`, H `d55b912`, and the walkthrough in `SoftwareV2/docs/MANUAL.md`. Choose and download a lap then browse/open local data. S `firmware/runtime/tests/test_network_receiver_paths.py` under `projects/PICU_A100` covers the old receiver. | **B/C** for explicit pick, destination and local open. Earlier download paused the recorder and trusted laplist/files. Keep verified and resumable manifest transfer on an authorized VCLP read session, independent of capture. Estimate 1 day for the GUI handoff. |
| Offline analysis | L/S `SoftwareV2/sysinspect/tools/{view_log,inspect_local,inspect_log}.py`. DLG2 inspection, filters and parameter lists demonstrated by the manual and sample run. No legacy compatible MDF engine found. | **C/E** for search and local chooser workflow, use existing VCLP verified MDF and display analysis. Existing host cursor, ranges and CSV export are directly reusable **A**. |
| GPS, IMU and synchronized camera | S and L implementations, historical paths and project docs checked. Accessible source shows CAN sensor ingestion and timer/SPI scaffolding. No synchronized GNSS fix/IMU/camera recorder or playback implementation found. | **F** for the media product increment. Reuse ICD-06 time mapping and ICD-08 session identity, frame time mapping and drops via ICD-10. Sensor drivers, PTP/PPS, MIPI admission and G7 evidence determine effort. |

VCLP remains Greenfield at the ABI, wire, deployment and storage boundaries.
Reuse of workflows, selected frontend logic and tests does not restore DLG2,
automatic legacy-project import, legacy device transports or a second RT path.
[Architekturbaseline](../text/VCLP_Architekturbaseline_Rev1.6.md) · [ICDs](../text/VCLP_ICD_Rev0.5.md)

## Readiness matrix

| Product slice | Actual VCLP backend | Usable UI and connected host evidence | Missing path or hardware dependency | Blocking status and existing criteria |
| --- | --- | --- | --- | --- |
| MVP-01 Device discovery, connect, status/config | `engineering/network/{host,discovery,client}.py`, shared FindSys registry and Boot/Catalog fenced sessions. Continuous Virtual ECU process steps native apps independently of clients. | FindSys discovery or manual endpoint, SysAdmin connect, capabilities and diagnostics. Actual TCP/UDP and native host in `test_desktop_qt.py` and `test_network.py`. | Physical provisioned identity, production WP3.01 transport, WP2.07 Ethernet and target status providers. | Host usable, physical blocker. WP4.01/4.03, AC-4.03-01, REG-18, WP5.03 SIL-001. |
| MVP-02 Project, DBC, build, deploy/activate | ICD-05 route preview, WP3.12 verified staging/activation/rollback, native prelinked apps, generated Catalog and bindings. | SysAdmin previews DBC RX and stages a complete prepared ICD-09 bundle, resumes admitted components, validates hashes and leaves activation as a separate confirmed action. The Qt test covers rejection for a missing component, one-byte resume, activated generation readback and rollback. Selective REG-14 verifies actual Reference Vehicle outputs. SysAdmin can also create, edit and compile a one-task passive Host project from source. | Newly built authored bundles can be staged and checked over Engineering in the opt-in loopback profile. Booting an authored application still requires explicit local trust. Remote activation and previous-good recovery for newly linked applications remain open, as do target ABI, admission and ELF loading under WP2.09/2.10. | Blocking for programmable product. WP1.03/1.11, WP3.12, WP4.07 AC-4.07-01 and REG-17, WP5.06 REG-14. |
| MVP-03 Measurement, parameters/datasets/live tuning | Catalog, native calibration bank, revision-bound stage/verify/activate, datasets and Acquisition Manager. | SysAdmin Catalog displays and Calibration Workbench scalar, curve, map, dataset comparison/restore and Native Active Cell. The reference test shows 5 → 7 and reader denial. The authored project test shows 7 → 11 with no rebuild. | Target timing, complete CAL01–27 and long-running concurrent engineers under real load. | Host usable, physical acceptance open. WP3.06/3.07/3.08, WP4.05/4.06 AC-4.06-01 and SC-D07. |
| MVP-04 Live telemetry, dashboard and CAN monitor | Admitted independent Engineering measurement and one vehicle stream/LAN relay, native counters and virtual CAN/CAN FD. | SysAdmin Catalog browsers, numerical/table/gauge/graphs and JSON layouts. SysInspect queries the live Catalog, admits selected UUIDs in one profile, and supports Local/Live controls. The Qt test observes two native origins and `test_session_network.py` exercises the bounded relay. The authored project serves live telemetry and a separate authorized raw CAN monitor. | SysInspect dashboard binding and persistence, physical CAN/transport and broader profiles. | Host monitor usable, full workflow partial. WP3.10/3.11, WP4.04/4.05/4.08, REG-08/21/22. |
| MVP-05 Recording config/control/download/analysis | Existing Logging Table, Capture, Python MDF writer, held sample/quality, manifest transfer and verification. | SysAdmin starts the default recording or a periodic Logging Table from Catalog selection and reads backend state and counters. SysInspect browses recordings, resumes and verifies a closed download, then opens and analyses the local MDF. The connected Qt test records two selected signals across disconnect/reconnect, downloads an earlier session as a reader while recording continues, and verifies both recordings through an independent MDF reader. | GUI scope is periodic selection and closed downloads. Active snapshot transfer remains available through the existing client. Physical storage throughput, trigger/power and sustained gates remain. | Narrow host workflow usable, physical blocker. WP3.02–3.05/3.09, WP4.08/4.09/4.10, REG-14/19/20, MDF-001–004. |
| MVP-06 Physical standalone SN01 | RT-A scoped Triple-RTOS boot, scheduler/AMP diagnostics and SPSC/SGI evidence. Host RT/native acquisition and Python MDF ownership provide executable reference. | No physical SN01 connected product workflow established here. | Physical CAN FD/passive transceiver and timestamp, combined Ethernet/IRQ/DMA, RT-B and failure isolation, target loader/ABI, persistent storage, safe shutdown and startup binding. | Physical blocker. WP2.01–2.12 and WP2.14 as applicable, HW-001–007, AMP-001–003, G3/G4 and relevant G8/G9. [Hardware blockers](../../hardware/p1/BLOCKERS.md) |
| MVP-07 GNSS, IMU and synchronized video | ICD-06 local counter and time mapping, ICD-08 session/media model, ICD-10 sensor/media contracts. | No connected synchronized capture/playback path verified. | Physical GNSS/PPS and IMU source/clock/calibration, CSI/encoder throughput, frame timestamp/PTS mapping, independently verified drops and sync. | Subsequent product increment. WP2.08/2.12/2.13, WP3.09, WP4.08/4.10, G7. |

## Reproduce the connected host workflow

Use the pinned desktop dependencies and existing host build. Start the
Virtual ECU as its own process from `VCLP/` with an operator and reader
credential file as described in the host documentation. The owner continues
acquisition and recording after Engineering clients disconnect.
[Host setup and credentials](../../engineering/network/README.md)

```sh
python ci/run_host.py
python -m engineering.network.host --root /tmp/vclp-sn01 --credentials /path/to/keys.json --port 7500
```

In separate terminals, start FindSys, SysAdmin and SysInspect with the same
endpoint. Use FindSys to inspect the device and open a connection. In SysAdmin,
select `Signal.Value1` and `Signal.SlowSequence`, set a storage interval such
as 50 ms, and start the selected signals. Disconnect and reconnect SysAdmin.
Check that recording is still open, then stop it. In SysInspect, connect with
the reader credential, refresh Device recordings, and download and open the
closed session. Choose live channels from the same device to review telemetry.
Use an explicitly admitted `--deployment-profile` and its prepared ICD-09
bundle to reproduce the staging and activation steps.
[Desktop commands and controls](../../engineering/ui/README.md)

```sh
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests/engineering -p test_desktop_qt.py -v
```

The connected regression uses the real persistent loopback service, native
applications, the admitted prelinked deployment owner, the Python MDF writer
and independent MDF verification. The pinned run passed 26 CTests with the
optional Function Library, 21 without it, 163 Python regressions and 53
frozen Function Library tests. The physical SN01 setup remains gated by its
target contracts. [Machine-readable Linux evidence](sn01-mvp-linux.json)

## Sprint 02 implementation and limits

| Area | Usable Host workflow | Remaining blocker |
| --- | --- | --- |
| MVP-02 | SysAdmin creates, opens, edits and saves a narrow passive project. The DBC RX compiler, typed Catalog bindings, scalar Dataset and Logging Table feed a fresh C/C++ compile and link. The local native process decodes a CAN stimulus, runs the authored task and verifies its committed output. The build emits a digest-verified ICD-09 bundle. | Arbitrary activation on the device is unavailable. The current deployment service only admits configured manifest digests and prelinked selectors. Structured parameter authoring, additional task/channel profiles and target build/admission remain open. |
| MVP-04 | SysAdmin observes authorized, bounded raw CAN copies on the passive native loopback profile. Classical and FD observations expose the original identifier, payload, DLC, direction, timestamp and supported flags. | Physical RX tap, admitted physical CAN configuration, authoritative bus load and broader dashboard persistence remain open. |
| MVP-05 | SysInspect uses a separate bounded worker for verified downloads, so live refresh can continue during file transfer. The host test also verifies that closing a CAN monitor session leaves recording open and independently reads the CAN FD payload from MDF. | Physical standalone recording, restart and storage qualification remain open. |

The device integration boundary stays with WP2.06, WP2.07, WP2.08, WP2.09
and WP2.10. Bring-up owns controller passive mode, timestamp and Ethernet
startup, and the admitted target loader. Use the existing deployment and
recovery contracts for immutable last-known-good state before connecting
the authoring workflow to the target. [Hardware blockers](../../hardware/p1/BLOCKERS.md)

See the [SysAdmin project and monitor instructions](../../engineering/ui/README.md).

## Sprint 03 connected authored project

| Area | Usable Host workflow | Remaining MVP gate |
| --- | --- | --- |
| MVP-01 / MVP-02 | The supervisor starts the existing loopback Virtual Device with a freshly built, trusted local ICD-09 Host bundle. The bundle binds the compiled application, Catalog, typed bindings, passive DBC route, Dataset, Logging Table and resource declaration by digest. FindSys and HELLO use the authored Catalog and a fresh boot identity. | Connected upload, activation, previous-good rollback and IN_DOUBT recovery for newly authored binaries remain open. The prelinked owner admits configured manifest digests and verifies prelinked selectors. No approved executable admission and isolation path for remotely supplied binaries is available on this Host. |
| MVP-03 / MVP-04 | A native C task runs at its declared period in the Host scheduler. Existing measurement and telemetry serve its committed output. An authorized scalar Gain transaction changes the actual output without compilation. The non-consuming raw monitor serves repeated passive CAN stimulus frames. | Multi-task projects, additional routes, structured parameters and typed delivery of the decoded CAN input through Measurement remain open in this profile. Raw monitor observations are available. |
| MVP-05 | The project's Logging Table defaults drive continuous Python MDF recording. Recording remains open through client disconnect. A reader downloads the verified session and can inspect the authored output and raw CAN in MDF. | The authored profile's trigger and retention admission, recording across a deployment change, and recovery after owner loss remain open. |
| MVP-06 | The native project uses the existing application ABI, DBC RX route, native Store and lifecycle entry points. | WP2.06–2.10 still own passive controller bring-up, hardware timestamps, communications, target loader/ABI and admission. The target needs a target-built artifact and provisioned standalone startup/previous-good policy. Linux Host process launch and loopback stimulus provide Host evidence. Physical CAN timing, storage and power-loss qualification stay open. |

[Trusted Host launch instructions](../../engineering/network/README.md) ·
[Sprint 03 evidence](sn01-mvp-sprint03-linux.json)

## Sprint 04 connected staging and execution gate

| Area | Usable Host workflow | Remaining MVP gate |
| --- | --- | --- |
| MVP-02 | SysAdmin can create and compile a new project while a Virtual Device is already running. On the opt-in authored staging profile, an operator uploads, resumes and verifies its ICD-09 components. Validation checks declared Host compatibility, passive DBC route and Catalog bindings, Dataset and logging compatibility, and resource limits. The active Catalog and the running project remain available through transfer and client reconnect. | Authored execution and active deployment readback remain blocked. `HOST_METADATA_ONLY` confirms data and manifest checks. It does not qualify the executable or allow activation, previous-good restoration or recovery after a failed candidate start. |
| MVP-05 | The active project's Gain transaction, telemetry, recording across reconnect, download and independent MDF readback remain usable while authored staging is enabled. | A real project change still needs to finalize the old recording and create a distinct boot/Catalog/session boundary. Cross-project recording continuity is outside this increment. |
| MVP-06 | The profile uses the existing Host bundle and WP3.12 staging path. | Physical SN01 continues to require the target toolchain, admitted target ELF path and the existing passive CAN, scheduler, provisioning and verified startup gates in WP2.06–2.10. The Linux Host executable is specific to the development owner. |

### Execution decision required

Approve an executable trust policy and an isolation profile for remotely
supplied Host programs before connecting staged bytes to `ProjectProcess`.
The profile needs an independently supervised execution identity with
explicit filesystem and network access, CPU and memory limits, process
tree cleanup and a bounded control pipe. The trust provider must bind the
allow decision to the exact verified executable and manifest. Owner
credentials, calibration journals, recordings and staging state need to
stay outside the candidate's write authority. A dedicated supervisor or a
qualified OS sandbox are candidates for review.

On the Cloud Host, `unshare` and `bwrap` failed at `uid_map`. There was no
systemd user bus and no systemd PID 1, the owner had no effective
capabilities, and the Landlock ABI probe returned `ENOSYS`. These results
provide no evidence for usable execution isolation on this Host. A resource
limit or `no_new_privs` alone would still leave the uploaded program with
the owner's existing filesystem access. The opt-in profile therefore
stages only. The existing prelinked digest and selector policy remains
separate.

[Authored staging instructions](../../engineering/network/README.md) ·
[Sprint 04 evidence](sn01-mvp-sprint04-linux.json)

## Sprint 05 authored CAN workflow and executable admission

The trusted local builder and owner admit up to four selected DBC signals
on standard DLC8 RX routes across the four logical buses. A bounded
authenticated loopback feed supplies variable payloads. The native
CAN acquisition and Signal Store provide decoded inputs to the application
and to Engineering. Input snapshots retain source time and indicate
never-received and stale states. The Logging Table artifact records selected
inputs and the actual native output alongside raw CAN. The connected Linux
test exercises two buses, Intel multiplexed and signed Motorola data, and
independently reads the decoded signals, output and raw payloads from MDF.

Host validation now persists a hash-bound metadata receipt for the exact
manifest, executable and verified component sizes. It carries no activation
authority. Previous-good retention for authored bundles, controlled
recording/session transition, candidate startup and restored-project
verification require an admitted execution profile. The existing prelinked
lifecycle has its own verified coverage.

The ADR proposes a provisioned build trust set and a dedicated systemd
execution identity. The observed GitHub Actions support job qualifies
support regressions. Execution isolation still needs qualification on an
eligible runner or a dedicated Linux development device. Multiple native
tasks/applications, curves and maps in authored bundles, persistent
measurement/dashboard profiles and physical SN01 qualification remain open.

[Execution ADR proposal](ADR-proposed-authored-host-execution.md) ·
[Loopback launch and project configuration](../../engineering/network/README.md) ·
[Sprint 05 evidence](sn01-mvp-sprint05-linux.json)

## Sprint 06 expanded Host RX and unattended capture

The authored Host profile accepts multiple DBC files and messages across
all four logical bus numbers. The builder admits up to 15 selected RX
signals under the existing 16-channel Host Logging Table envelope, reserving
one channel for the native application output. The default budget is four.
Standard and Extended IDs, Classic and FD framing, Intel and Motorola
fields, and single-level multiplexing use the existing DBC compiler and
native RX decoder. The owner checks bus, ID, IDE, FD and DLC before queuing.
Measurement and Capture snapshot freshness uses the project's age threshold
and optionally clears valid on stale data. Application ABI and the
application's input and output quality decisions remain independent of
that snapshot policy.

The connected native test uses six decoded signals on four buses, including
two signals from one 12-byte Extended FD frame and a signal at the end of a
64-byte Standard FD frame. Independent MDF readback confirms values, bus,
identifier, framing flags, DLC, length and payload. The same test records
without opening an Engineering session and verifies normal shutdown and
MDF output. Deliberate RX overflow is reported as terminal capture loss
through the existing recorder.

The authored builder still generates one task and one application, with a
configurable period, core and declared budget. A multi-application increment
needs separate generated task bindings and publication identities, plus
per-app lifecycle, receivers and explicit dependency ordering. The current
runner's single StaticLoader and per-tick single-commit check are the code
boundaries to extend. Structured authored curves/maps and named Dataset
workflows, persistent measurement and layouts, and authored trigger and
retention qualification remain open. The proposed trust policy remains
under review. The added supervisor vectors are inert review fixtures.
Remote activation and physical qualification remain open.

[Loopback launch and project configuration](../../engineering/network/README.md) ·
[Supervisor review vectors](sn01-authored-supervision-vectors.json) ·
[Sprint 06 evidence](sn01-mvp-sprint06-linux.json)

## Sprint 07 central runtime reuse

| Area | Verified Host scope | Remaining boundary |
| --- | --- | --- |
| MVP-R09 / MVP-R12 | RX ingests and decodes each admitted frame on the existing owner strand. Raw Capture keeps frames without a DBC route. At 20 ms and 100 ms task periods, two groups of 24 frames were recorded with original logical ingress timestamps and only two additional task commits. | Physical CAN throughput, timing and transport remain unqualified. |
| MVP-R10 | The central task-local input snapshot applies CAN age and invalidity before the native ABI read. Engineering Measurement and Capture use the snapshot. Verified never-received, expired and recovered values retain their appropriate source times. | General physical clock mapping and cross-target qualification remain open. |
| Authored runtime | Three separately compiled applications exchanged actual native commits at 40, 80 and 120 ms on logical cores 0, 1 and 2. A scalar Gain edit propagated through the chain. Independent MDF reconstructed values and the primary parameter revision. | One task and one output per application. Only f64 and Boolean auxiliary outputs. Host scheduling uses integer period multiples and ordered dependencies. No physical concurrent scheduling qualification. |
| MVP-R11 | Distinct manifest budgets cover decoded signals, Store, task bindings and execution declarations, exportable Measurement and Telemetry signals, logging rates and writer buffers. Overbooked core time is rejected before compile. | The existing Host Measurement subscription and Telemetry session caps are shared. Configurable per-application streaming quotas and deployment-target resource qualification remain open. |
| Standalone capture | Existing authored startup and controlled finalization combine with the shared retention service. A compiled Boolean task triggered an exact logical 60-second pre-trigger and post-trigger window, verified independently. | Physical storage, trigger timing and power-off retention stay open. |

Sprint 08 supersedes the Sprint 07 authored calibration and delivery
limits described here. Remote executable activation stays fail-closed.
REG-14 remains partial.

[Authored Host instructions](../../engineering/network/README.md) ·
[Sprint 07 evidence](sn01-mvp-sprint07-linux.json)

## Sprint 08 authored Engineering and Calibration

| Area | Verified trusted local Host scope | Remaining boundary |
| --- | --- | --- |
| MVP-02 / MVP-03 authored native bindings | One freshly compiled bundle ran two applications at 40 and 80 ms. Each task atomically committed two f64 outputs. The dependent application read a native value from the first. The builder also supports Boolean outputs. | Up to four applications with one task each, up to four outputs per task, fixed-shape calibration and static Host admission. Full typed output coverage and multiple tasks within one application are open. Remote project activation remains fail-closed. |
| WP3.06 / WP3.07 / WP4.06 | Each application used its own scalar and structured parameter objects. Native C read axes and cells and ran curve/map lookups. Individual edits and restoration of a named Dataset changed the native values without recompilation. Conflicting stale and unauthorized requests were rejected. | Named Datasets use the existing disk-backed store. Sprint 09 adds recovery across owner restart. Active Cell subscriptions and target calibration remain open. |
| MVP-R11 / WP1.10 | Separate Host Measurement and Telemetry budgets operate inside the central bounded pool. Full Measurement admission left the first Telemetry stream available, a second stream was rejected at its own bound, and recording completed. | The connection session ceiling is shared. Full target admission and resource qualification stay open. |
| WP4.04 / WP4.05 | SysAdmin saves and restores a project's display bindings and dock layout using Catalog UUIDs. The persisted state is local to the project. Incompatible or unavailable bindings leave the current workspace intact. | Calibration editor state and trigger configuration retain their existing separate scopes. SysInspect dashboard persistence stays on the VPE track. |
| WP3.04 / WP3.05 / WP3.09 | A native Boolean condition triggered at logical 61 and 66 s, retaining observations from 1 through 126 s. Another event was rejected at the separate retention limit. An early trigger followed by shutdown was INCOMPLETE. Verified sessions preserve the authored deployment identity and Dataset history. | Target throughput, SSD and physical power-off qualification stay open. |

[Authored project instructions](../../engineering/network/README.md) ·
[Sprint 08 evidence](sn01-mvp-sprint08-linux.json)

## Sprint 09 operational robustness

| Finding or area | Trusted local Host verification | Remaining boundary |
| --- | --- | --- |
| MVP-R13 / WP3.07 | Both native banks verify the target while scheduler dispatch is quiescent. A truncated second-bank preparation left stock live and allowed a fresh prepare. A compiled fault injection after the primary swap produced `IN_DOUBT`, unavailable native readback and stopped dispatch. MDF preserved the initial checkpoint and reported the interrupted session incomplete. | A physically distributed target apply, reconciliation and timing remain open. |
| MVP-R14 / WP3.06 / WP3.07 | A real owner `SIGKILL` after a committed change and restart recovered named Datasets and the exact Working Calibration. Native tasks ran on the recovered revision before HELLO. Independent MDF verified the recovered output and checkpoint. A corrupt artifact, missing audit, different deployment, conflicting startup selection and unresolved apply fail closed. | Unbound legacy audits require an approved migration or requalification. Physical power-loss durability remains open. |
| MVP-R11 / WP1.10 / WP3.03 | Separate logging channel admission allows up to 31 within the existing authored profile. Four compiled applications verified 17 simultaneous captured channels and all 12 ABI scalar types in native outputs. The default 16-channel configuration rejected the same project before compile. | RX and transport remain bounded by existing limits. The central recording rate stays at 256 values/s for this path, and the connection ceiling remains shared. |
| WP3.03 / WP3.05 and project operations | Deployment-bound startup policy, automatic recording, trigger rules and retention survive project build and two real owner boots. Retained native trigger windows were verified in logical time. | Workspace preferences for the Calibration editor, multiple tasks per application, authored Active Cell, and a complete four-bus physical handoff project remain open. |

[Sprint 09 evidence](sn01-mvp-sprint09-linux.json) ·
[Startup and recording profile](../../engineering/network/README.md)

## Sprint 10 reference project and static ARM handoff

| Finding or area | Trusted local Host verification | Remaining boundary |
| --- | --- | --- |
| MVP-R15 / WP4.06 | Authored native curve and map lookups report operating points, cells, weights, task commit and active revision. SysAdmin renders native evidence for the selected parameter. Optional CAL-D lookup recording uses the existing MDF record and independent readers recovered both stock and edited results. | Host diagnostics are bounded at four observations per application release. Physical target admission, timing and long-run loss qualification are open. |
| MVP-R16 / WP1.07 and WP2.09 | The reference runs two independently admitted native applications at 40 and 80 ms. Existing publication, ownership and Dataset fencing remain active. | Sprint 10 had one task per application and exported at primary sampling boundaries. The hardware-independent tranche below records the additional Host profile. |
| MVP-R11 / WP1.10 and WP3.03 | The wider fixture independently admits 32 decoded inputs, a 33-channel table and 660 values/s of declared logging demand. It rejects the same workload with default channel or rate budgets. Live Measurement and independent MDF verified the FD values when a second Measurement subscription exceeded its budget. | Authored Host bounds are 32 decodes, 48 channel slots and 1,024 logging values/s. These are configuration caps. The test did not establish sustained or physical throughput. |
| WP4.04 / WP4.06 | An offscreen SysAdmin process persisted the selected parameter, search, editor plane, display layout and Active Cell visibility. Another SysAdmin process restored them against the restarted owner. Preferences validate the Catalog digest. | SysInspect/VPE dashboard and multimedia policy remain outside this increment. |
| WP5.06 / Target boundary | The checked-in passive fixture qualifies the linked Host workflow. The compiler-independent export contains stable source and token headers and byte-equivalent Catalog, Dataset, Logging Table, bindings, decoded CAN routes and resource data. | The fixture currently uses one task per application. WP2.09 must produce and verify real static ARM/FIT artifacts on the admitted endpoint. Production project activation, physical CAN and timestamp paths, dual-node recovery and storage are open. |

Retain the qualified Sprint 10 Host fixture for hardware integration. The
product feature-freeze remains open pending the static ARM passive-CAN
vertical slice. REG-14 remains PARTIAL.
Remote authored executable activation stays fail-closed.

[SN01 fixture and Hardware handoff](../../examples/sn01_reference/README.md) ·
[Sprint 10 evidence](sn01-mvp-sprint10-linux.json)

## Hardware-independent tranche

The Sprint 10 reference remains the fixed regression baseline. Central
development continues with additional multi-task and distributed profiles.

| Requirement | Executed Host evidence | Open scope |
|---|---|---|
| MVP-R16 / WP1.07 and WP2.09 | **CONNECTED HOST PASS.** Two actual authored tasks share one application lifecycle and state. Task-specific bindings, release and commit identities, atomic two-output publication, coherent calibration, Active Cell and independent MDF readback passed. The portable export includes task metadata and budgets. Duplicate writers and excess CPU budget reject during admission. | Eight additional task descriptors within the current Host profile, serialized on their owning application core with a minimum 1 ms owner cadence. Actual ARM scheduling, admitted physical placement and resource qualification are open. |
| WP1.04 / WP3.13 / WP5.03 | **CONNECTED HOST PASS** for the three boot identities, native execution on four logical cores, packet-loss/duplicate/reorder handling, and peer clock-epoch reconnect. The native peer bridge and independent MDF verified original source time, epoch, local dispatch time and recovered quality. | Independent System and RT owner-process lifecycles, remaining connected fault combinations, cross-node authored-project deployment and timestamp synchronization on the target. |
| REG-14 / WP5.06 — build and deploy | **CONNECTED HOST PASS** for the actual four prelinked native applications, Engineering transfer, admitted activation, selective restore and authoritative readback. The authored fixture independently builds, stages and validates, then runs in its trusted local owner. | Remotely controlled activation of the same freshly built authored artifact remains fail-closed pending executable trust/isolation qualification. Actual authored prepare, startup rollback and reconciliation through a distributed endpoint remain open. |
| REG-14 — record, download and verify | **CONNECTED HOST PASS** for the selective prelinked scenario. Two Engineering roles, calibration, deployment and Dataset metadata, actual commit progression, complete 60/60-second logical capture, active download, independent MDF read and historical replay were exercised. An independent seed-42 fault scenario read back all 121 Energy quality observations with invalidity and final recovery. A connected ENOSPC injection preserved prior readable MDF, excluded the orphan and left native publications running. | Broader combined fault/regression matrix and Engineering workflow against independently restartable distributed owners. AC-5.06-01 and REG-14 remain **PARTIAL**. |
| Sustained and physical requirements | Logical-time, sparse functional evidence only for this tranche. | Pinned paced and logical workload campaigns for four saturated buses, concurrent Measurement/Telemetry/Recording and calibration, 32,768 channels at 1 Hz and 1,024 at 2 kHz. Physical CAN timing, WCET, ARM/AMP, target storage and power-loss remain open. |

Use the same reference scenario with its bounded peer fault profile:

```sh
python -m simulation.virtual_ecu.reference_sil --build build/host --root /tmp/vclp-peer-faults --full-window --network --network-faults --seed 42
```

[Machine-readable tranche evidence](sn01-mvp-sprint11-linux.json)

## Sprint 12 REG-14 acceptance matrix

| Criterion | Executed evidence | Remaining gap |
|---|---|---|
| WP5.03 / SIL-001 and SIL-003, independent startup and recovery | **CONNECTED HOST PASS.** Two native RT processes partition their cores. An actual System/Engineering process restarts without restarting the RT processes. Separate peer fault execution kills RT-A, rejects the retired boot, resnapshots and independently verifies native invalidity and recovery in MDF. | The System and RT restart tests use separate scenarios on the prelinked reference. Authored per-node admission, packet and clock fault combinations, cross-peer recovery during an RT-B restart and physical validation remain open. |
| WP3.12 / REG-14, build, stage, validate, prepare and activate | **CONNECTED HOST PASS** for the prelinked split reference and actual Engineering transfer, resource validation and cold activation. **HOST PASS** for portable authored placement and native local execution. | Generated cross-RT edges are placement evidence. Per-node authored executables, admitted receiver bindings and controlled activation of the same freshly built authored artifact remain open. |
| WP3.12 / REG-14, fault, previous-good and reconcile | **CONNECTED HOST PASS** for true System termination at three boundaries, aggregate RT incarnation fencing, fresh readback reconciliation and no duplicate activation. Pre-start/partial activation and changed RT incarnation remain IN_DOUBT. | Split previous-good rollback, activation of a successor generation and fully scheduled distributed calibration remain open. |
| WP5.06 / REG-14, measure, capture, download and replay | The prior selective prelinked reference remains the connected evidence for calibration, active download, the full logical trigger window and independent MDF. The new restart test separately verifies native quality and boot recovery in MDF. The authored fixture verifies native single-process outputs and active Dataset revisions before and after a scalar edit in MDF. | Combined independently owned authored build/deploy/calibrate/download/replay remains open. REG-14 stays **PARTIAL**. |
| Timing and target gates | **HOST PASS** for 500 µs logical authored releases, coincident releases and cadence rejection. | Physical ARM/AMP, CAN-FD 1/4 Mbit/s, source-to-User-Store 500 µs, clock synchronization, WCET, storage, power loss and combined sustained load remain open. |

[Sprint 12 evidence](sn01-mvp-sprint12-linux.json)

## Sprint 13 REG-14 increment

| Criterion | Executed evidence | Remaining gap |
|---|---|---|
| MVP-R17 / WP5.03 / SIL-001, SIL-003 | **CONNECTED HOST PASS** for the trusted cold-start authored placement. Four compiled applications and five tasks ran across four logical User Cores, with two Catalog-derived peer inputs. Both RT process restarts, HELLO, resnapshot and stale sender boot rejection were exercised. Measurement, Telemetry and independent MDF agreed on dependent quality, source time and identities. | One co-released peer group and logical time. No target execution, synchronization or throughput claims. |
| MVP-R18 / Engineering offscreen integration | The worker teardown test, the unchanged connected Qt workflow and all 52 Engineering tests passed with pinned dependencies. Window callbacks run on the GUI thread and the worker lanes are drained on close. | The original crash was intermittent, and its root cause was not confirmed. The baseline and corrected run are tracked in the Sprint 13 report. |
| WP3.12 / REG-14 authored project activation | The built split bundle was uploaded, verified and metadata-admitted over Engineering. The existing coordinator executed trusted A → B → previous-good A with generations 1–3, reconciled a lost acknowledgement at generation 4 and preserved IN_DOUBT after a partial activation. | A combined authored System process restart or participant loss during a pending transaction with ongoing recording remains open. Network uploads cannot activate executables. |
| WP5.06 / REG-14 combined workload | Authored native CAN RX, independent Measurement and Telemetry, and controlled split MDF capture/replay were exercised. The prior selective Reference Vehicle covers calibration, prelinked deployment, 60/60-second logical trigger and active download. | One combined authored deployment/calibration/CAN TX/recording scenario, paced sustained load and physical verification. REG-14 stays **PARTIAL**. |

[Sprint 13 evidence](sn01-mvp-sprint13-linux.json)

## Sprint 14 REG-14 increment

| Criterion | Executed evidence | Remaining gap |
|---|---|---|
| WP1.11 / WP5.04 authored CAN TX | **HOST PASS.** Native C cyclic and event requests on four independent virtual buses. Independent Raw CAN MDF confirms Classical CAN and CAN FD payloads, standard and extended IDs, EDL/BRS/IDE, DLC, TX direction and exact logical timestamps. Ownership conflict, full queue, expired request, arbitration, bus-off and generation retirement were exercised. | Project Workspace exposes TX draft and build preview. Full connected GUI TX authoring and multiplexed TX qualification remain open. Physical CAN is a separate gate. |
| WP3.07 / CAL-C and CAL-D scheduled Dataset activation | **HOST PASS.** Actual bank prepare, common logical boundary, mixed clock quality rejection, native release fence, lost acknowledgement reconciliation, previous Dataset restore and independent MDF/lookup readback. A partition and partial activation with RT-B restart exercised conservative outcomes. | Distributed Engineering/XCP control, coordinator restart, admitted target clock quality and combined stressed operation remain open. |
| MVP-R19 / WP3.12 persistent recovery | **PARTIAL.** Existing prelinked System process SIGKILL regression and authored A → B → A plus in-process reconnect remain separate. The journal preserves immutable candidate and previous-good identities. | Authored RT ownership and fresh startup/release readback must survive System failure independently of the System process's pipes and cached observations. Actual SIGKILL with active recording, restart reconciliation and recovery remain open. |
| MVP-R20 / WP1.04 and WP3.13 typed peer groups | **HOST PASS.** Builds admit Catalog-derived streams by direction and source cadence. Actual native 20/40 ms forwards and a 40 ms reverse dependency, UInt32 and Float64 data, a group-local sequence gap and resnapshot passed. | Full combined boot/generation, staleness and clock-quality fault campaign and physical timings remain open. |
| WP5.06 / REG-14 combined operation | Functional authored CAN TX, calibration and peer group tests establish the individual paths. Selective prelinked REG-14 remains the reference for active download and 60/60-second logical triggering. | Single connected authored scenario with deployment restart, native RX/TX, calibration, simultaneous Measurement/Telemetry and active recording. Q4 sustained load, ARM/AMP, WCET, physical CAN and storage remain open. REG-14 remains **PARTIAL**. |

[Sprint 14 evidence](sn01-mvp-sprint14-linux.json)

## Sprint 15 REG-14 increment

| Criterion | Executed evidence | Remaining gap |
|---|---|---|
| MVP-R19 / WP3.12 persistent recovery | **CONNECTED HOST PASS.** Actual authored System Owner SIGKILL with an open recording. Persistent transaction and participant receipt, surviving RT processes, fresh native verification, previous-good rollback, and IN_DOUBT after a changed RT boot. Independent MDF verified the preserved segment. | Supervisor-process loss and physical power loss remain separate failure scopes. |
| WP1.08 / WP5.04 distributed simulation | **CONNECTED HOST PASS.** Typed overrides across both authored RT owners, original/effective input and override IDs in MDF, native CAN TX, and same-owner CAN arbitration with external Restbus sources. Four-bus Classic/FD, interruption, replay, jitter, bus-off and loss were exercised across the dedicated scenarios. | Physical CAN and wider timing/load envelopes. |
| WP3.08 / authored XCP and Dataset activity | **CONNECTED HOST PASS** for scoped XCP/A2L reads and DAQ on both RT owners, independent MDF parity across the authorized scheduled Dataset change, retirement and write rejection. Named CDF import/export verified both permissions and reference persistence. | XCP-native writes require a separately approved transaction and security profile. |
| WP4.01 / authored Engineering | **HOST PASS** on CAN Workspace edit, save, reopen, build and actual native sending. Bound diagnostics and the desktop stimulation session use the existing loopback Engineering owner. | The authored supervisor remains a trusted Host SIL profile. Physical Engineering acceptance is open. |
| WP5.06 / REG-14 combined operation | The dedicated Q4 workload combines four cores, four buses, bidirectional peers, scheduled calibration, stimulation, Measurement, Telemetry and triggered MDF capture. Independent readback verified retained native and CAN fields. | REG-14 remains **PARTIAL**. The moderate workload has insufficient prehistory for a full authored trigger window, and physical and full sustained acceptance remain open. |

[Sprint 15 evidence](sn01-mvp-sprint15-linux.json)

## Sprint 16 REG-14 increment

| Criterion | Executed evidence | Remaining gap |
|---|---|---|
| WP1.07 / WP1.10 / WP5.04 integrated acquisition | **CONNECTED HOST PASS.** Native DBC RX on each logical CAN-FD bus, mixed-rate authored output and 500 µs logical release/peer cadence. Measurement, Telemetry and MDF remained independently observable. | Physical CAN and scheduling qualification. End-to-end product capacity at 32,768 × 1 Hz and 1,024 × 2 kHz. |
| WP3.04 / WP5.06 combined recording | **CONNECTED HOST PASS** for the measured 121-second logical workload, exact 60/60-second authored trigger, immutable segment verification, both Dataset revisions and independent MDF field reconstruction. | Physical storage, power loss and combined sustained product requirements. |
| MVP-R19 / WP3.12 supervisor recovery | **CONNECTED HOST PASS.** Lost acknowledgement under real supervisor SIGKILL, explicit IN_DOUBT, rejection with incomplete process evidence and controlled cold recovery with new RT boots and generation. | Target supervisor, persistent storage and physical failure scope. |
| WP3.08 / XCP calibration | **HOST PASS** for authorized local typed drafts and scheduled native Dataset activation. External scoped XCP DAQ parity remains verified. | External write protocol, authorization and positive response semantics require approval. |
| WP5.06 / REG-14 fault containment | Verified peer partition and rejoin, Measurement reconnect with continued Telemetry, and injected ENOSPC with native progress and explicit recording loss. Native supervisor failure was exercised separately. | One workload combining all supervisor, calibration and storage fault combinations at sustained product load. REG-14 remains **PARTIAL**. |

[Sprint 16 evidence](sn01-mvp-sprint16-linux.json)

## Physical handoff and next vertical work

The service boundary is the admitted Catalog, authenticated Engineering
session, status, deployment, calibration, acquisition, logging and verified
session download. The loopback adapter supports local workflow tests. The
SN01 runtime must supply the same semantics via its admitted transport and
target capability profile while retaining device-owned capture. Keep target
configuration and the platform build under the existing WP2 and deployment
contracts. The first bench smoke sequence is to verify the pinned hardware
image and identity, boot with TX disabled, confirm scheduler ticks and
timestamp provenance, observe known RX frames, record with no connected
client, reconnect and download a closed session, then independently compare
MDF values, gaps and manifest hashes. Add storage interruption and recovery
tests before field claims. Existing hardware instructions retain authority
over flash and startup operations. The target gate retains four native CAN FD
ports, the specified load at 1/4 Mbit/s, zero dropped DLC8 frames and the
500 µs path to local or remote User Store. Target evidence must correlate CAN
timestamps with scheduler time through restart and wraparound. Storage
qualification retains the 60-second pre-trigger, post-trigger and power-off
requirements. [Hardware blockers](../../hardware/p1/BLOCKERS.md)

For the Host handoff, the pinned Engineering suite runs the current Project
Builder on the four-bus Classic/FD DBC scenario, the independently admitted
17-channel typed scenario, the structured calibration restart scenario and
the automatic trigger project. All use the same local owner and MDF session
reader. These profiles establish the individual paths needed for the
integrated four-bus reference project.

The next implementation steps are authorized activation and verified recovery
for newly linked projects, connection of the target's passive CAN tap, physical
session discovery/startup admission and target standalone storage evidence. Later
multimedia must keep common session identity, source clocks and timestamp
validity. VPE model and SysInspect analysis work continue through their
existing interfaces.
