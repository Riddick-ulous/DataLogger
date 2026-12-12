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
python -m pip install -r engineering/ui/requirements.txt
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

FindSys refreshes supplied loopback endpoints and launches a separate
SysAdmin process with the selected identity and incarnation. Enter a role's
credential in SysAdmin. Use a reader credential to inspect without write
access. Select `Signal.Value1` for the only live scalar source admitted by
this adapter. Status and diagnostics use backend requests. Closing Live
Measurement closes its dedicated acquisition session. The separate recording
controls use the existing Python recorder. Floating docks and workspace
geometry are local Qt settings. Use `--workspace FILE` for an explicit layout
file. Credentials and ECU state are excluded from workspace persistence.

The calibration dock reads values from the Catalog-backed service. Scalar
edit, curve index, map row/column and previous-revision restore each use
an authorized transaction, with prepare and activation. Deployment
status and operations require a host started with an admitted
`--deployment-profile`. The workspace accepts an exact manifest file
and separate component file, shows staged progress and validation results,
and confirms activation and previous-good rollback.

SysInspect accepts one MDF segment at a time. It enumerates named channels
and queries a selected scalar channel by time range, reading bounded sample
chunks and retaining ordered bucket extrema. Invalid samples interrupt the
trace. Source files remain available at full resolution through the existing
reader. Session-bundle stitching, export UI and multi-channel plots are
still open.

## ClusterManager range statistics preview

With access to ClusterManager, check out revision
`f3cbf1a75549f68ec392381976df2f613d8dfae4` in a separate directory. Then run
from `VCLP/`:

```sh
python -m engineering.ui sysinspect --mdf /path/to/segment.mf4 \
  --cluster-chart-source /path/to/ClusterManager
```

Select a channel and a time range, then use **Analyse full resolution** in
the **Range statistics** dock. The preview loads two pinned original source
modules from the checkout. It processes up to 65,536 samples per range. If
the selected channel has duplicate timestamps in the range, SysInspect
reports the ambiguity. The checkout requires no ClusterManager configuration
or credentials. Source provenance and distribution options are recorded in
the [Engineering reuse assessment](../../architecture/verification/engineering-reuse-assessment.md).

## Automated desktop scenario and evidence

```sh
QT_QPA_PLATFORM=offscreen VCLP_DESKTOP_SCREENSHOTS=architecture/verification/desktop \
  python -m unittest discover -s tests/engineering -p test_desktop_qt.py
```

The test launches the real Virtual ECU, runs UDP discovery, performs an
incarnation-bound HELLO, plots native values, edits calibration, tests
reader denial, records and opens the generated MDF. It verifies workspace
restoration and that hiding the live dock leaves recording running.
Set `VCLP_CLUSTER_CHART_SOURCE=/path/to/ClusterManager` before running the
test to include the full-resolution comparison on the recorded MDF.
