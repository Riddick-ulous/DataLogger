# Engineering software reuse assessment · 2026-12-12

FindSys, SysAdmin and SysInspect use common VCLP libraries and remain separate
applications. The integrated workspace, live display and graph components
adapt the pinned first-party sources and use VCLP's existing Engineering
services and MDF reader.

## Owner decision · 2026-12-12

The owner confirmed ownership of DataLogger and ClusterManager and explicitly
authorized copying, modifying, extracting and integrating first-party source
and tests into VCLP. This supersedes the earlier checkout-only experiment.
Third-party licensing and redistribution obligations still apply. The migrated
modules and tests record upstream paths and revisions. The implementation and
build require only the VCLP repository and its defined dependencies.

## Source revisions and audit limits

| Repository / ref | Pinned revision | Coverage |
| --- | --- | --- |
| DataLogger `main` | `6c0b2e620fdeea8322f3bd671b1d2e86f39d662d` | SoftwareV2 FindSys, SysAdmin, Live Qt, layout definitions, SysInspect tools, tests and docs. Legacy `Software/` tree checked for separate Engineering frontends. |
| DataLogger `MCU_Sim` | `0d14dcfc6c853a9d39591bab8c0caa80c7177ff2` | Same components plus DBC/CAN, Catalog, project artefacts, SPI entry points and tests. Introduces substantial SysAdmin behavior beyond main. |
| DataLogger historical `vclp-development` | `4fe7712998462aca776105a5f9b9d17aea11db7f` (parent of `d6acd1d`) | Pre-cleanup tree and SysInspect path history. `d6acd1d` deliberately removes legacy content. Reviewed desktop baseline `7604c06e37eccc97f96371d8c27adc23371f4097`. |
| DataLogger `vlcp-functionlibrary-development` | `138e63e7e9666ca5fe4ac3faaf331c5d69e05919` | Complete tree listing, root VCLP with the current-style MDF reader. No additional SoftwareV2 tree. |
| ClusterManager `main` | `51012fd66c5c852c80c4554bdb8558277fc68875` | Tree plus GUI, visuals, axes, trends, credentials, tests and dependency baseline. |
| ClusterManager `phase2-modular-management` | `f3cbf1a75549f68ec392381976df2f613d8dfae4` | Component implementations and tests, Phase 2, Phase 3, WP01–07 evidence and WP06 F01–F60. |
| ClusterManager `fix/home-credential-dialog` | `f6c953589a1f843518366a2668eb5dcd91e4faf9` | Branch history context for the Phase 2 base. Credential-dialog and SNMP fixes, no separate Engineering tooling in the reviewed scope. |

The branch and historical tree search covered reachable ref history for
`SoftwareV2/sysinspect` and candidate Acquisition Manager, Data Browser,
telemetry client, remote file, log library and source-resolution paths.
The source for SoftwareV2 SysInspect tools was compared byte for byte
between main and MCU_Sim. Those Python files match. The recovered history
includes the richer lap/local picker at `d55b912`, the shared discovery and
heartbeat/session work, and later simulator commits. Separate GUI Acquisition
Manager, Data Browser and source resolver implementations were **not found
in the accessible refs**. The inspected architecture/next-step text describes
future GUI and telemetry work. Existing CLI behaviors below are implemented.
Unpushed work, deleted refs and separate repositories beyond the requested
sources remain unverified. A source location is needed to audit any newer
implementation kept there.

The earlier audit found no project license declaration in the inspected source
trees. The owner's explicit decision supplies the authorization for this
integration. The audit pins remain the provenance references.

## DataLogger legacy inventory and feature preservation

Paths in this table are under `SoftwareV2/` at the branch revisions above.
The action is a proposed migration disposition. Backend eligibility and
permission remain enforced by VCLP (AR31/33/42/43, ICD-12).

| Feature | Actual implementation and test evidence | Current VCLP and migration |
| --- | --- | --- |
| FindSys and device context | `findsys/service.py`, `sysadmin/scripts/findsys*.py`, `discover_devices.py`, `device_control.py`. UDP multicast, alias/device ID, active/offline and slot summary; consumers share TOML snapshots. `test_session_state.py` covers leases and foreign slots. Both branches. | **Port behavior/tests** for stable list, freshness, selection and context. Use VCLP UDP probe and incarnation-bound HELLO in WP4.03. **Reject** legacy multicast/control protocol, cached keys, slot ownership and reliance on a global monitor. |
| Project, config and deployment | Both branches have `new_project.py`, project picker, `deploy_project.py`, build/merge/artefact push. MCU_Sim adds `core/project_artifacts.py`, grouped build/push and Textual menu routing. `test_dbc_can_workspace.py` exercises composition. | **Adapt through VCLP APIs** under WP4.02/4.07. Preserve project picker and staged progress. Reject direct-copy or old control transfers and legacy artefacts as authoritative deployment manifests. |
| DBC, CAN and Channel Browser | MCU_Sim `core/channel_catalog.py`, `core/dbc_can_workspace.py`, `scripts/{import_dbc,can_dbc_import,can_monitor,channel_browser,dbc_browser}.py`. Tests cover DBC import, transmitter/receiver role, scoped duplicate names, resource bounds, registry lifecycle and separation of DBC Manager from Channel Browser. `live/dbc_can_workspace.py` is an experimental Qt alternate; Textual is primary there. | **Port behavior/tests** to WP4.07 project tools, keeping VCLP Catalog, CAN compiler and permissions authoritative. VCLP currently has searchable Catalog/Properties. No legacy Catalog data store or CAN TX control path. |
| Live Measurement and visual types | Both branches `sysadmin/live/live_gui.py` have real legacy socket worker, heartbeat, bounded ingestion/GUI batching, numeric, status lamp, panel and table support. MCU_Sim adds Catalog-aware value widgets, gauge/first-pass graph/table and capability-gated controls. Status docs still mention earlier stubs. | **Extract generic renderers / adapt subscriptions** WP4.04/4.05. Current VCLP f64 trace and independent subscription prove connected behavior. Additional display types, update pacing and missing/zero semantics are transferable; legacy heartbeat and control write protocol are not. |
| Layout editor, Properties and templates | Both branches `layouts/layout_loader.py`, layout TOMLs, templates and `live/layout_runtime.py` support declarative pages and dynamic bindings. MCU_Sim `core/live_layout.py` and Qt editor persist a grid, editable properties and bindings. `test_layout_loader.py`, `test_channel_catalog_live_layout.py`. Drag/drop placement, context menus and multi-page editing are still declared open. | **Extract schema/view behavior** to WP4.04. Reuse typed binding, per-instance override and layout validation tests. Preserve VCLP's existing dock restoration. Map old IDs to Catalog UUIDs explicitly. Templates remain separate from persistent logging configuration. |
| SysInspect Local and Live source selection | `sysinspect/tools/{sysinspect_menu,device_context,inspect_local,view_log}.py`: project/device menu, session and registry lookup, local directory and recent-log picker, metadata and ad-hoc channel series. `require_live_session` is a connection/permission prerequisite; a separate SysInspect live telemetry client or Qt Data Browser was not found. | **Port behavior/tests** to WP4.08/4.09. VCLP currently opens one local MDF segment. Local resolves a verified MDF session or file. Live uses the approved telemetry/relay contract. Retain the pickers and source provenance, with explicit Local/Live selection. |
| Remote laps, session files and local library | `tools/{list_laps,laplist_utils,download_logs}.py`: latest/all/picked lap downloads, device-local file paths and local copy/picker. Download pauses/resumes the old recorder. This is a laplist workflow, not a separately indexed session library or resumable remote filesystem service. | **Port selection, naming and status behavior** under WP3.09/4.08/4.09. Adapt to verified MDF session manifests and stable session IDs. **Reject** pause-for-download and legacy file transport. Concurrent download must preserve current acquisition. |
| Graph and analysis | Legacy `view_log.py` offers textual filtering and values; SysAdmin has a first-pass live graph. No equivalent of ClusterManager's cursor/selection/raw statistics was identified in SoftwareV2 SysInspect. `inspect_log.py`/`dlg_to_json.py` read DLG2. | **Reuse ClusterManager analysis/interaction after review** under WP4.09/4.10. Keep the existing MDF reader, invalidation handling and full-resolution queries. **Reject** DLG2 as VCLP writer/reader or compatibility dependency. |

## ClusterManager implementation and reuse decisions

Source and associated tests were inspected at the Phase 2 pin unless stated
otherwise. Executed tests are listed below. `pyproject.toml` requires Python
3.11 or later. Its desktop extra declares PySide6 and pysnmp. The selected
two-module statistics slice uses only the standard library.
These are maturity assessments rather than a production adoption decision.
VCLP targets name responsibility areas and do not require new external packages.

| Component and source files (`cluster_manager/`) | Implementation, dependencies and tests | Disposition and VCLP target |
| --- | --- | --- |
| `workspace_model.py`, `workspace_qt.py` | Versioned validated layout/book DTOs, stable tile/group IDs, template import/export, move/snap, resize/coupling, docking, tab/split/float, monitor clamp and undo. Stdlib + `TimeWindow`; Qt view also uses config, GPU charts and leases/reparents existing panels. `test_workspace_model.py`, `test_workspace_qt.py`. | **Extract** generic layout geometry, versioning, migration and tests for WP4.04 from the pinned source. **Port** Qt behavior over VCLP dock/view ownership. Phase 3 WP10 native factories, removing Lease and safe migration are planned; no direct port of the whole page. |
| `widget_runtime.py`, `visuals.py`, `phase2_qt.py` | Registry subscriptions, instance settings/lifecycle and placeholders on existing Qt status/metric/trend widgets; mixin and interaction integration. Main has basic chart/tile widgets before that framework. `test_wp01_runtime.py`, `test_wp01_qt.py`, `test_main_window_startup.py`. | **Extract** lifecycle and renderers into common WP4.04/4.05. Factories receive immutable VCLP snapshots, never open device sockets. Separate chart/data lifetime from visible widgets. |
| `graph_model.py`, `time_window.py`, `trends.py` | Stdlib point/window model, gap insertion, bounded extrema reduction, viewport and GPU-specific counter/reset and rate series. Main carries domain trends and older chart behavior. `test_wp01_runtime.py`, `test_core.py`. | **Extract** model/viewport after elapsed-time/quality adaptation. **Port tests** for reset/rate behavior. Reject GPU source/data mappings. Keep MDF time-domain/epoch and discontinuities explicit. |
| `chart_analysis.py`, `chart_interaction.py`, `chart_format.py` | Stdlib exact observed cursor and full-resolution range stats; Qt gesture handling, UTC formatting, Live/Pause/Replay groups, axis formatting/reference lines. Interaction depends on monitoring `Timeline`. Formatting present on main. `test_chart_analysis.py`, `test_chart_interaction_qt.py`, `test_core.py`. | **Adapted** analysis, `Point`, time window and per-display axis settings in common VCLP UI. SysInspect connects cursor, range, pan, zoom and linked windows to full-resolution MDF queries. |
| `central_history.py`, `central_history_qt.py` | Batch requests/slices, scope binding and shared historical chart delivery; stdlib + monitoring Store and graph reduction. Qt adapter weak references, invalidation and throttling; still binds legacy device/port context. `test_central_history.py`, `test_central_history_qt.py`. | **Adapt provider interface/tests** to WP4.09 and WP3.11. MDF and Acquisition Manager own queries. No second SQLite telemetry history or global selected-port state. |
| `device_interaction.py`, `device_actions.py`, `management_core.py` | Search/command palette, context/shortcuts, capability-gated registry, basic origin and action validation, generic widget/settings contracts and generation gate. Qt + iLO/SSH/home adapters in interaction. Phase 3 WP08 Action Service cutover remains planned. `test_device_interaction_qt.py`, `test_device_actions.py`, `test_management_core.py`. | **Extract generic registry and generation fencing / port UI behavior** to WP4.04. Resolve every action through VCLP session+incarnation and authorization. **Reject** SSH/iLO/autofill, arbitrary host adapters or any cluster action dispatcher. |
| `settings_model.py`, `settings_hub.py`, `credentials.py` | Settings schema and Qt search/draft dialog alongside legacy owner paths; credentials wraps Windows vault APIs via ctypes. Phase 3 WP11 one settings writer is proposed. `test_management_core.py`, `test_wp01_qt.py`, `test_home_credentials.py`. | **Extract** draft/validate/apply/cancel UI patterns for WP4.04. Use local settings only for workspaces. **Reference** platform vault abstraction; **reject** store addresses, backend secrets and Windows-only defaults. |
| `domain_model.py`, `domain_store.py`, `domain_migration.py`, `domain_qt.py` | WP07 adds immutable registry/revision/observation DTOs, validation/CAS and a Qt migration preview with identity and history-binding checks. Stdlib and SQLite + Qt adapter. Shadow-only write path, old configuration remains authoritative. `test_domain_registry.py`, `test_domain_registry_qt.py`. | **Architectural reference** for stable IDs, expected revision, stale worker results and review. VCLP Catalog, device admission and deployment state already own these concerns. No migration of ClusterManager DB or DTO registry into ECU authority. |
| `infrastructure_model.py`, `infrastructure_qt.py` | WP05 topology/evidence with separate wiring vs FDB/LLDP, deterministic IDs, diagnostics and Qt graph plus worker/actions. The hierarchy, persistent pins and full registry cutover in WP09 are proposed, and Qt still reads legacy views. `test_infrastructure_model.py`, `test_infrastructure_qt.py`. | **Extract** generic view techniques when VCLP has approved topology evidence; **reference** inference/conflict semantics. Reject cluster network discovery, PoE and host management actions. |
| `monitoring_model.py`, `monitoring_qt.py`, `monitoring_worker.py`, `monitoring_ingest.py` | SQLite events, observations, rules, alarms, bounded history/import, Qt tabs, serialized worker and batched charts. Broader single monitoring authority and migration are planned WP12. `test_monitoring_model.py`, `test_monitoring_qt.py`, `test_monitoring_worker.py`. | **Extract** event/quality presentation and alarm interaction from the pinned source, adapt to VCLP Diagnostics. **Reject** second monitoring authority/storage, legacy ingestion and domain-specific rules. |
| `acquisition.py`, `phase2_qt.py`, worker call sites in `gui.py`, `home_live_panel.py`, `monitoring_qt.py` | Immutable snapshots, coalescing, owner affinity and tickets; Qt workers have stale-generation disqualification and serialized queries. Both branches have QThreadPool pollers; Phase 2 still has timer/worker ownership split across views. `test_wp01_runtime.py`, `test_wp01_qt.py`, worker/provider tests above. | **Port tests and extract request fencing** into WP4.01/4.04. VCLP Acquisition Manager remains the sole subscription authority. No second acquisition service and no PC daemon. |

### WP06 F01–F60 preservation triage

The feature matrix describes preservation gates, not proof that Phase 3
targets have shipped. The Phase 3 plan is the target architecture. The later
WP07 report and actual source supersede its initial implementation-status
paragraph for the shadow registry only.

| WP06 feature group | VCLP preservation decision |
| --- | --- |
| F01–F03 navigation/actions, F04–F11 workspaces | Preserve independent app entry points, command/context affordances, stable IDs, local and reusable templates, geometry and explicit migration. Lease/reparent is a migration bridge. |
| F12–F22 device/metrics/power, F23–F25 actions | Preserve visible state/quality, capability gating, known vs uncertain outcomes and audit intent via native VCLP service. Cluster metric inventory, remote host control and iLO/SSH/agent tokens are out of scope. |
| F26–F39 live/home/inventory/observation, F40–F45 topology/diagnostic tooling | Preserve evidenced topology, filtering and editable local view semantics where relevant. Cluster network-specific sources, Port/PoE/VLAN, shell actions and configuration/data migration are out of scope. |
| F46–F49 history and charts | Preserve bounded queries, generation-safe delivery, shared/independent windows, genuine gaps, cursor/selection and evaluation on full-resolution samples. F49 range calculation is connected in this slice. |
| F50–F56 monitoring/settings/format | Preserve filterable events, stale/unavailable display, editable preferences, valid draft/commit/cancel and per-instance axes. Rules, alarms, notifications and notes remain separate follow-up decisions against VCLP core requirements. |
| F57–F60 deployment/lifecycle/privacy | Preserve target-confirmed write semantics, offline/safe startup and termination, protected local credentials, and source/artifact privacy. Replace cluster agent deployment with ICD-09 and existing VCLP service. |

AR31 and ICD-12 still require the multi-channel and Multi-Y analysis model,
lap/sector/distance, scatter, histogram, math, video, comparison, calibration
and algorithm replay, reports and export. The present slice addresses observed samples, range statistics, and independent Y tracks. AR42 still requires separate SysAdmin client sessions
and a SysInspect LAN relay fed by one vehicle stream. AR43 still requires
linked displays, per-display source override, the T shortcut, drag and drop,
condition indicators and multi-monitor workspaces. The migration keeps these
requirements and their current test specifications intact.

## Common UI architecture and migration order

Use the current application shell and shared Engineering request worker as the
integration point. Put widget/instance IDs, geometry, display settings,
timeline state and pure graph models in common UI. Each application owns
its views, workspace and presentation state. Views receive immutable,
generation-fenced snapshots, with selection and lease cancellation local to
the view. The single VCLP service owns Catalog identities, measurement
leases, calibration, deployment, recording and runtime state. An offline
query routes to verified MDF through SysInspect services. Local/Live
resolution preserves source, time domain, quality and provenance and
requires explicit source selection. A dropped or invalidated result cannot
be filled from another source. Workspace restoration does not change logging.

| Work package | Migrated behavior and source | Verified in VCLP | Remaining |
| --- | --- | --- | --- |
| WP4.04 | ClusterManager `workspace_model.py` and `widget_runtime.py` informed validated named profiles, stable display instances, Qt dock layout and admission lifetimes. MCU_Sim `sysadmin/core/live_layout.py` supplied the schema-1 import and validation rules. | Save/load and inactive import with explicit UUID mapping while recording. Profile parser rejects duplicate display IDs, unsupported revisions and legacy controls. | Broader template import, editable page geometry and physical multi-monitor/Windows validation. The importer carries page/grid order into docks and keeps Catalog units authoritative. |
| WP4.05 / WP3.11 | MCU_Sim `channel_catalog.py` and Channel Browser binding behavior. Live Numeric, Graph, Gauge, Table and Status share VCLP's Engineering client and per-display acquisition sessions. | 32,768 synthetic Catalog items for hierarchy, filtering and multi-selection MIME. The loopback workflow admits independent displays from two actual task origins and observes all twelve existing scalar types across the network. | Target connection and the complete 16-client profile. The experimental host connection cap remains eight sockets. The connected signal selection is the typed Virtual ECU profile, not 32,768 live producers. |
| WP4.09 / WP4.10 | ClusterManager `chart_analysis.py`, `time_window.py`, `chart_format.py` and interaction concepts adapted to the MDF worker. Separate exact observation and decimation paths. | Connected multi-trace MDF with an observed cursor, range statistics, linked and independent time windows and per-trace Y/reference settings. Unit tests cover duplicate records, exact UInt64 masters and VCLP nanosecond provenance, invalid and dropped data, and a 100,000-sample streaming calculation. | Multi-Y overlay, multi-segment/lap sessions, long-session indexing, replay, reports and export. Times stored only as floating MDF masters can be read at the file's stored precision. Exact raw and affine integer-channel conversions are admitted. |
| WP4.07 | MCU_Sim DBC Manager separation, role and repeatable artifact review concepts adapted through the VCLP RX compiler and Catalog source-key rules. | Real DBC validation in SysAdmin, original selector/scale/offset, a source and draft digest, bus-scoped identity and explicit TX rejection. Existing stage/validate/activate/rollback remains the connected deployment workflow. | Reviewed project component plans, broader DBC/FD features, existing target compare/pull/merge and authorized TX configuration. A draft is local and has no deployment authority. |
| WP4.08 / WP3.09 / WP3.10 | Session selection and downloads remain next after reusable display foundations. | Open one actual MDF file in SysInspect. | Implement verified session/lap access and resumable download, then the approved one-vehicle-stream LAN relay and Local/Live binding resolution. |

## Verification

The [desktop README](../../engineering/ui/README.md) contains build, launch,
workspace migration and screenshot instructions. Original ClusterManager
chart analysis, workspace and widget runtime suites were executed at
`f3cbf1a75549f68ec392381976df2f613d8dfae4` with 53 tests passed. Adapted VCLP
chart, workspace and Catalog tests remain executable through the Engineering
suite. The desktop regression starts a separate native Virtual ECU process
and consumes its actual Engineering and MDF interfaces.

At the pinned MCU_Sim revision, 37 original tests passed using the built-in
DBC parser and Textual 1.0.0. With the optional cantools 40.7.1 parser enabled,
the legacy FD test failed to parse `VFrameFormat` in `simple_fd.dbc`. The
failure is limited to the upstream parser check. VCLP executes its existing
classic RX compiler for the connected draft validation.

```sh
python -m unittest sysadmin.tests.test_channel_catalog_live_layout \
  sysadmin.tests.test_dbc_can_workspace sysadmin.tests.test_import_dbc \
  sysadmin.tests.test_layout_loader sysadmin.tests.test_session_state
```
