# Experimental Engineering desktop

AR31, AR33, AR42, AR43 and ICD-12 specify separate FindSys, SysAdmin and
SysInspect applications, shared Engineering services, and independently
admitted displays. They do not select a toolkit. The current implementation
uses **Python and Qt Widgets through PySide6** as an experimental WP4.04
candidate. Production framework selection and packaging remain open.

| Candidate | Desktop fit | Integration and distribution |
| --- | --- | --- |
| Python / PySide6 Qt Widgets | Windows/Linux, native docking and floating panels, model/view tables with filtering, QtTest and offscreen checks. Bounded Qt painter traces suffice for this slice. Larger traces need a measured plotting backend. | Reuses the Python Engineering client and MDF reader. Qt LGPL/GPL or commercial terms vary by component and distribution. Verify licenses, bundled notices and library replacement requirements before shipping. |
| C++ / Qt Widgets | Same cross-platform desktop pieces and strong native rendering options. QtTest is available. | Native build integration is straightforward. Calling the current Python services or introducing equivalent bindings adds implementation and maintenance work. Qt redistribution review still applies. |
| .NET / Avalonia | Windows/Linux, virtualized Catalog views, headless testing and third-party docking/plotting options. Requires cross-platform validation of docking and monitor behavior. | Managed host client or native interop would be needed. Audit redistribution separately for Avalonia, docking and plotting components. |

Recommend PySide6 for the next desktop iteration. Qualification before
adoption should cover 32k Catalog entries, long-session plotting,
multi-monitor workspace recovery, Windows packaging and dependency licenses.
This slice pins the experimental Qt packages and adds no plotting dependency.

## Reproduce the connected desktop

Build the Virtual ECU host with the existing VCLP tooling. From `VCLP/`,
with the host Python dependencies installed, install the optional Qt packages:

```sh
python -m pip install -r ci/requirements.txt -r ci/mdf-poc-requirements.txt
python -m pip install -r engineering/ui/requirements.txt
python ci/run_host.py
```

Start the existing loopback Virtual ECU. Supply a private JSON file with
distinct `operator` and `reader` credentials of at least 24 characters.
See the [host setup](../network/README.md) for admission and prerequisites.

```sh
python -m engineering.network.host --root /tmp/vclp-desktop --credentials /path/to/keys.json --port 7500
python -m engineering.ui findsys --endpoint 127.0.0.1:7500
python -m engineering.ui sysadmin --endpoint 127.0.0.1:7500
python -m engineering.ui sysinspect --mdf /path/to/recording/segment_000001.mf4
```

FindSys refreshes loopback endpoints and launches a separate SysAdmin with
the selected device incarnation. Connect with a reader or operator credential.
Expand the Catalog tree or search by name, owner, source or UUID. Select a
signal, choose a display kind, then select **Add display from selection**. For
example, graph `Signal.Value1` from Task 9 and add a numeric display for
`Signal.SlowSequence` from Task 10. A Table can bind up to eight signals.
Drag compatible Catalog rows into a display to rebind it. Live display
properties set the title, delivery interval and gauge bounds. Hiding or
stopping a display closes that display's session. Recording is a separate
backend operation and uses the existing Python recorder.

In the **Recording** dock, use **Start default recording** for the demo
profile. To create a periodic Logging Table, select recordable signals in
the Catalog, set their storage interval and use **Start recording selected
signals**. The device admits the table and keeps it across client reconnects.
Later display selections leave the active table intact. **Read recording
status** shows available device counters, including missed intervals per
configured source. **Stop recording** shows the final writer loss counters.

Use the **Workspace** menu to save and load named JSON profiles or launch
with `--profile FILE`. Docking, floating, tabbing and splitting use Qt dock
controls. Restored displays start inactive. **Import legacy dock layout**
reads the previous VCLP Qt layout format. An existing `--workspace FILE`
argument still selects the Qt settings file. **Import MCU_Sim Live layout**
reads a schema-1 `live_layout.toml` from an existing project. It needs a
separate JSON object mapping every imported legacy channel ID to the intended
ECU's Catalog UUID. For example, a mapping for the admitted Task 9 signal in
the Virtual ECU would be:

```json
{"legacy.project.channel": "00000000-0000-0000-0000-000000000002"}
```

Connect to the intended Catalog first and confirm the migration. Supported
layouts load as inactive docks ordered by the source pages and grid. The
import rejects unmatched IDs, conflicting units and unsupported control
widgets. Credentials, ECU configuration and samples are outside the profile.

The calibration dock reads values through the Catalog-backed service. Scalar,
curve-cell, map-cell and previous-revision restore use authorized
transactions. The deployment dock stages, uploads, validates, activates and
restores previous-good when the host was started with an admitted
`--deployment-profile`. For a prepared ICD-09 bundle, choose its manifest and
put components beside it using their SHA-256 digests as filenames. **Stage and
validate bundle** resumes the device's stored offsets, verifies the component
hashes against the admitted manifest and displays the validation result.
**Activate** remains a separate confirmed action. The component layout also
matches **Pull active bundle…**. Building a new application bundle from project
source is a separate step. The **DBC Manager** accepts a local DBC,
bus, direction, message and signal for draft validation. It uses the current
standard CAN DLC8 RX compiler. A validated draft includes its source digest,
scoped identity and route digest. Deploying a route still requires the
approved manifest and target admission. TX compilation is unavailable here.

SysInspect opens an MDF segment and displays up to 16 selected scalar channels
as separate Y tracks. Use the wheel to zoom, right-drag to pan, click to inspect
an observed sample and left-drag to analyse a range. Link time windows when
comparing traces. Set an automatic or fixed Y scale and optional reference for
individual tracks. Range statistics and cursor observations use the raw MDF
records, including distinct samples with the same timestamp. Exact integer
masters and the VCLP committed `.DispatchNs` fields retain their resolution.
The worker reads in bounded chunks and computes range statistics without a
sample-count cut-off. Rendering has its own point budget. Session stitching,
Multi-Y overlays and export UI remain open.

## Automated desktop scenario and evidence

```sh
QT_QPA_PLATFORM=offscreen VCLP_DESKTOP_SCREENSHOTS=architecture/verification/desktop \
  python -m unittest discover -s tests/engineering
```

The connected test runs discovery, starts live displays, edits calibration,
checks reader denial, records and opens the generated MDF. It checks that
hiding a display and restoring or migrating a workspace preserve recording,
and compares full-resolution analysis against an independent MDF query.

- [FindSys](../../architecture/verification/desktop/findsys.png)
- [SysAdmin with independent native displays](../../architecture/verification/desktop/sysadmin.png)
- [SysAdmin DBC Manager](../../architecture/verification/desktop/sysadmin-dbc.png)
- [SysInspect with multiple MDF traces](../../architecture/verification/desktop/sysinspect.png)

## Verified sessions and Local/Live

Open a recording directory with **Browse sessions** or pass it to SysInspect.

```sh
python -m engineering.ui sysinspect --mdf /path/to/recordings/session-name
```

The browser shows capture status and verification errors. Open **Session
events and revisions** for the session identity, gaps, Core events and
checksum-verified historical dataset references. The reader groups committed
tracks by recorded provenance, and keeps unknown or incompatible clocks
separate. A single MDF file can still be opened directly.

For live viewing, use **Choose live channels…** under **Device recordings**.
Enter the endpoint and credential, then filter and select channels from the
live Catalog. SysInspect connects using that device incarnation and attempts
one admitted telemetry profile. To replace a running stream, switch to
**Local** and release any pinned Live displays first.

The host GUI uses loopback multicast group `239.42.10.13` and port `7501`
by default. Use a local JSON file when another relay configuration is needed.
The credentials file has the same format as the host's credential file.

```json
{
  "credentials": "/path/to/keys.json",
  "objects": ["00000000-0000-0000-0000-000000000002"],
  "interval_ns": 0,
  "group": "239.42.10.13",
  "interface": "127.0.0.1",
  "port": 7501
}
```

```sh
python -m engineering.ui sysinspect --endpoint 127.0.0.1:7500 \
  --mdf /path/to/recordings/session-name --live-profile /path/to/live.json
```

Use **T** or the source selector to switch the global view. Select one channel
and **Pin selected display** to keep an independent Local or Live view when
the global source changes. **Release display** closes the pin and releases
the live profile if it was the last live binding. Additional listeners on
the isolated LAN can use the JSON from **Live stream descriptor** with
`engineering.sysinspect.relay.Receiver(descriptor, group=..., port=...,
interface=...)`. Its counters distinguish missing multicast datagrams from
source delivery drops. An ECU profile admits one active host telemetry
stream. A restarted relay publishes a new descriptor.

- [Verified session and range analysis](../../architecture/verification/desktop/sysinspect-session.png)
- [Live SysInspect trace](../../architecture/verification/desktop/sysinspect-live.png)

## Calibration Workbench

Launch the loopback Virtual ECU and select **Calibration Workbench** in
SysAdmin after operator HELLO. Search for `map`, select it from the
parameter browser and load the confirmed view. Edit table cells or paste a
rectangular TSV block at the current cell. Use a signed increment for selected
curve/map cells. Select X or Y in the editor to edit an axis. **Commit patch**
submits up to 128 edits at the displayed revision. The host checks the active
base, validates and applies through the native bank, then returns the verified
revision. Editing preserves a distinction between drafts and confirmed values.

Under **Datasets**, freeze the confirmed working revision using a new name.
Enter a name or revision to compare or restore. For a three-way merge choose an
explicit ancestor and target. Preview shows object differences or conflict
IDs. Commit uses the same native activation path. Undo and redo submit
revision-checked restore transactions. The host rejects a stale base, including
disjoint drafts prepared against an older revision.

**Active Cell** shows observed native lookup inputs, cells, weights, revision,
binding/instance, release status and source provenance. The editor highlights
cells only for observations at the displayed revision. SysInspect shows
historical lookup groups when present in the verified recording. It also
exports selected recorded scalar channels as full-resolution CSV with rational
timestamps, original values, quality and gap fields.

To open a device recording in SysInspect, use **Device recordings**. Enter the
same loopback endpoint and a reader or operator credential, then select
**Refresh sessions**. Choose a completed or recoverable closed session and
**Download and open…**. Select an empty destination directory or the existing
directory for the same snapshot to resume. The transfer uses the existing
manifest and checksum checks before opening the local session. An open session
appears in the list and is unavailable for download from this panel. The device
can continue recording another session during the transfer. The transfer uses a dedicated bounded background worker, so the live view can
continue to refresh during a download.

In the Deployment dock, select the JSON manifest for a project and variant.
**Compare with device** reports declared components, the active manifest
digest and generation, available native readback, staging progress and the
admission result. Activation and rollback still use the existing confirmed
actions.

- [Workbench map editor](../../architecture/verification/desktop/calibration-workbench.png)
- [Native Active Cell evidence](../../architecture/verification/desktop/calibration-active-cell.png)

### Windows developer review

Windows execution status is **NOT_RUN**. Use Windows Python 3.12 for the
desktop and a Linux checkout and supported host build inside WSL2 for the
Virtual ECU. Run from the Windows `VCLP` directory in PowerShell.

```powershell
py -3.12 -m venv .venv-engineering
.\.venv-engineering\Scripts\python.exe -m pip install -r engineering/ui/requirements.txt -r ci/mdf-poc-requirements.txt
```

Build the WSL2 checkout using the Linux setup in [Host CI](../../ci/README.md).
Create the private credentials file described in the host instructions. Run
the Virtual ECU in a dedicated PowerShell window using WSL paths and the
Python interpreter with the Linux host dependencies installed.

```powershell
.\engineering\ui\Launch-Engineering.ps1 -App virtual-ecu `
  -WslProject /home/dev/DataLogger/VCLP -WslPython /home/dev/DataLogger/VCLP/.venv/bin/python `
  -RunDirectory /tmp/vclp-review -Credentials /home/dev/vclp-keys.json
.\engineering\ui\Launch-Engineering.ps1 -App findsys
.\engineering\ui\Launch-Engineering.ps1 -App sysadmin -Profile engineering/ui/demo/calibration-workbench.json
.\engineering\ui\Launch-Engineering.ps1 -App sysinspect -Mdf C:\vclp-review\recording
```

The review profile binds the actual Virtual ECU calibration response signal.
Connect SysAdmin and explicitly start that display. For the calibration review,
record, edit a map cell, confirm the revision, compare with the frozen
baseline, restore it, then end recording. Copy the full session directory with
its manifest and verified artifacts to the Windows host for SysInspect.
WSL localhost forwarding, UDP discovery and multicast depend on the Windows
network configuration. SysAdmin also accepts a manual loopback endpoint.

Refresh the review screenshots with the native host build and Qt dependencies
available.

```sh
QT_QPA_PLATFORM=offscreen VCLP_DESKTOP_SCREENSHOTS=architecture/verification/desktop \
  python -m unittest discover -s tests/engineering
```

## SN01 project authoring and passive CAN host review

Open **Project** from the SysAdmin Displays menu. Create a project in an
empty directory. This writes `project.json` and a native SDK C source
template. Choose a DBC, edit the message and signal names in the project
editor, and set the bus, User Core, period, declared execution budget,
scalar gain and periodic logging interval. A trusted project can use a
C or C++ source in its directory. Save the project, then build the Host
bundle. The existing Catalog, binding, Dataset and Logging Table compilers
validate their respective inputs. Compile and link errors appear in the
project report.

**Run local Host smoke…** executes that project's compiled application with
eight hexadecimal CAN payload bytes. The local process uses the selected
native DBC RX route, native Store, static application lifecycle and native
commit receiver. The example DBC `tests/runtime/dbc/bus0.dbc`, message
`Intel`, signal `Value`, payload `0204000000000000` and gain 2 produce
output 4. Only run local project code you trust.

A Host build produces a digest-verified ICD-09 manifest, content-addressed
components and a project configuration sidecar. The existing connected
Deployment pane accepts separately admitted prepared bundles. Its prelinked
owner only accepts configured manifest hashes and selector identities.
Deploying a newly authored arbitrary project therefore remains open. The
Host project build has one task, one RX signal, one output, one scalar gain
and one periodic logging selection. Target compilation and structured
calibration authoring remain open.

Start the experimental loopback host with `--passive-can-demo` to admit
the **Raw CAN monitor**. Connect in SysAdmin, open the dock and start
observation. Bus and identifier filters apply on retrieval. The dock
displays RX/TX direction, identifier flags, full payload, exact nanosecond
timestamps, counters and frequency observed between samples. A 256-frame
tap retains independent cursors and reports overwrites before filtering.
The monitor requests at most 64 frames per update. Bus load remains
unavailable in this fixture. The demo supplies Classical and CAN FD RX
frames to the existing native acquisition path and offers no transmission
control. It does not configure a physical CAN controller.
