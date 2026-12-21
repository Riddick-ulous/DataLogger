# Experimental Virtual ECU network owner

Build the existing host targets first. The adapter listens on IPv4 loopback
only. A local supervisor supplies a private JSON file with distinct
`operator` and `reader` credentials of at least 24 characters. The same file
can be used by the local client. UDP discovery publishes identity only.
TCP HELLO validates identity, boot, firmware, Catalog generation and hash
before establishing an authorized session.

```sh
python -m engineering.network.host --root /path/to/sil-run --credentials /path/to/keys.json --port 7500
python -m engineering.network --port 7500 --discover
printf '%s\n' '{"command":"system-status"}' | python -m engineering.network --port 7500 --credentials /path/to/keys.json
```

The owner advances native acquisition with or without connected clients.
Measurement subscriptions and calibration transaction ownership belong
to each session. The Python recording remains owned by the ECU across
client reconnects. Operator recording names resolve under the configured
recording root. A HELLO session can `subscribe` and `measure` with an
`object_id` from the current Catalog. Each object has one delivery queue per
session, with its own admitted interval and depth. The current native fixture
exports `Signal.Value1`, the typed `Signal.Sequence` scalar outputs and
`Signal.SlowSequence` from the second task. The manager selects supplemental
Store observations for active subscriptions and retains their original commit
context. Unmeasurable objects are rejected. The original default subscription
still selects `Signal.Value1`. `diagnostics` reports the existing System Core schema using
native CAN counters and marks missing providers invalid.

The combined test uses `--deployment-profile` with the existing prelinked
host selector profile and `--peer-demo` to admit the explicit SIL fault
scenario. Deployment runs in its own local native failure domain. The
peer profile adds the `peer-group` source and authorized `peer-fault`
commands for link down/up. Operating and deployment-domain state are
reported separately from peer time, link and logging health. Fields
without an authoritative sample remain unavailable.

```sh
python -m unittest discover -s tests/engineering -p test_network.py
python -m unittest discover -s tests/app_state
```

The requests, UDP probe and host control pipes are experimental and
do not establish a production transport. The host owner serializes
management with SIL stepping and makes no real-time scheduling claim.
Production LAN discovery, identity provisioning and transport security
remain separate. Target state region capture and hardware storage
durability are outside the host checkpoint proof.

## Running a trusted local authored project

Build a passive Host project in SysAdmin. Use the resulting manifest and its
adjacent artifact files to start a separate owner. The payload below selects
the eight bytes injected on each scheduled release of the authored DBC route
in the demonstration. Choose the bytes for your project's selected signal.

```sh
python -m engineering.network.host --root /tmp/sn01-authored \
  --credentials /path/to/keys.json --port 7500 \
  --trusted-local-project /path/to/project/host-build-XXXXXX/manifest.json \
  --project-rx-payload 0204000000000000
python -m engineering.network --port 7500 --discover
```

Use the usual FindSys, SysAdmin and SysInspect clients on that endpoint.
Browse `CAN.Input`, `App.Output` and `App.Gain`. Observe the CAN input in the
raw monitor and subscribe to the authored output. Use the operator session for Gain changes and recording and a
reader for measurement and download. The bundle's Logging Table supplies
the default storage rate. Calibration and recording state is in this owner
incarnation. Use a fresh recording root or distinct recording names for a
new run.

The supervisor explicitly trusts the application bytes in the selected local
build. The adapter verifies its digest-bound files, declared resource
profile, ABI and initial readback. This is native code running with the
local owner's account privileges. Keep untrusted binaries outside this
profile. Network staging and activation of such authored programs remains
outside the current prelinked owner. This example starts one task with a
standard DLC8 receive route, one scalar gain and one output. CAN TX is
disabled and input is a Host stimulus.

### Variable CAN RX and decoded channels

Rebuild the local project with the current builder. Each `extra_rx` entry in
the project JSON supplies `dbc`, `bus`, `message` and `signal` just as the
primary route does. The builder admits standard and Extended IDs on logical
buses 0–3 and derives DLC from the DBC length. Set `fd: true` on a selection
for an FD frame with eight or fewer bytes. Longer valid FD lengths infer FD.
One frame can update multiple selected signals in the same DBC layout.
The application can use the generated
`PROJECT_INPUT`, `PROJECT_INPUT_2` and subsequent binding tokens. The Catalog
exposes these as `CAN.Input`, `CAN.Input2` and subsequent signal names.
`log_channels` can select generated token names without the `PROJECT_`
prefix. It defaults to `OUTPUT` and all generated inputs. For larger projects,
set `rx_profile.signal_limit` to an admitted budget of up to 32 decoded signals, plus
the native output. The default budget is four. The existing Logging Table
channel and rate admission also apply.

Start the trusted owner with the primary `--project-rx-payload` and
`--project-variable-rx`. The startup payload is used once for startup
verification. An authenticated operator can inject an admitted RX frame
using the existing local Engineering CLI.

```sh
printf '%s\n' '{"command":"can-frame","bus":0,"id":801,"dlc":8,"flags":0,"payload":"0214000000000000"}' |
  python -m engineering.network --port 7500 --role operator --credentials /path/to/keys.json
```

Rebuilt projects accept one bounded frame per request on admitted logical
buses. The native decoder runs at ingress, and raw Capture keeps the
frame even when no DBC route matches. The owner stamps loopback ingress
against its Host monotonic clock within the current logical release
interval. `rx_ns` in the acknowledgement is that stamp. Native releases
keep their own logical schedule. Earlier bundles still use their original
per-release replay protocol.

Subscribe to the generated Catalog signals for decoded value, quality and
timestamps. A CAN input without a decoded frame is invalid. The
task-local snapshot uses the configured `rx_profile.max_age_ns` threshold,
defaulting to the primary task period. An expired value retains its source
timestamp and gains the stale bit. With `rx_profile.invalidate_stale`, its
valid bit also clears. Engineering Measurement and Capture receive the
same primary task input snapshot. Rebuild copied application templates to
consume `VCLP_STALE` with its quality and source time.

### Multiple native applications

The optional `applications` list adds up to three separately compiled
applications to the primary application. Each entry supplies a local
`source`, `core`, `period_ns`, `execution_budget_ns`, `inputs` and an
`output` Catalog name. Periods must be integer multiples of the primary
period. Each application has one cyclic task. The initial output type
defaults to `f64`; an auxiliary can set `output_type` to any of the twelve
ABI scalar types. The primary baseline output stays `f64`. Add up to
three more typed outputs to an application with `outputs` entries of the form
`{"token":"LIMITED", "name":"App.Limited", "kind":"bool"}`. One native
task can publish several outputs atomically. Use these tokens in
`log_channels` or the `inputs` of a later application. Inputs can also
select CAN `INPUT` tokens, the primary `OUTPUT` or an earlier `AUX_1`,
`AUX_2` and so on. The Host scheduler orders simultaneous releases by core
and task identity. Declare the producer on the same or earlier core so a
dependent release can consume its commit. Each application's generated
header exposes its admitted bindings.

### Authored calibration and Engineering configuration

Define a `parameters` array independently in the root project and in each
auxiliary application. For example:

```json
[
  { "token": "BIAS", "kind": "parameter", "initial": 1.0 },
  { "token": "CURVE", "kind": "curve", "initial": { "x": [0, 4], "values": [0, 8] } },
  { "token": "MAP", "kind": "map", "initial": { "x": [0, 4], "y": [0, 8], "values": [[1, 2], [3, 4]] } }
]
```

Use the generated `PROJECT_<token>` bindings with the existing SDK
`param_read`, `param_lookup` and `param_part` calls. Maps store one row per
X point and one column per Y point. The current Host profile admits up to
eight points per axis and fifteen declared parameters per application,
plus the primary application’s built-in Gain. A structured build declares ABI 1.2. The Catalog names are
scoped by application, such as `App.CURVE` and `App1.MAP`. Native tasks
read their task-local, immutable parameter images. In SysAdmin, connect as
an operator to edit a cell, freeze the Working Calibration under a name,
compare with another Dataset or restore a saved Dataset. Confirmation
requires native revision readback. The existing session artifacts preserve
initial and activated Datasets and the authored deployment identity.
Set `active_cell: true` in the project to admit up to four native lookup
observations per application release. Pass the generated
`PROJECT_LOOKUP_INSTANCE` to the ABI lookup call. SysAdmin reads the bounded
native evidence for published task releases. Enable the separate
`record_lookups` option in an admitted recording or the automatic recording
profile to store it alongside measurement and Calibration checkpoints.
Trace overflow during an admitted diagnostic recording makes the capture
incomplete.

Use **Save project workspace** and **Restore project workspace** on the
SysAdmin Project tab to persist display bindings and dock layout alongside
the project. Restore validates Catalog UUIDs against the connected device
before applying the layout. Version 2 saves Calibration search, selected
object, editor plane and Active Cell visibility against the connected
Catalog digest. Logging selections stay in `project.json`
and are independent of the display subscriptions. The optional
`streaming` object independently budgets `measurement_slots`,
`measurement_cells`, `telemetry_streams` and `telemetry_channels` inside
the shared central acquisition pool. These are bounded Host settings.
The connection session limit remains shared.

### Recovering Working Calibration

The local owner recovers the last durably verified Dataset for the exact
deployment and Catalog in its device root. It stores verified content-addressed
candidate artifacts before asking the native banks to activate. A current
bundle restores the selected revision across all participating native banks
before application init, start, first release and HELLO. Rebuilding or switching
deployment requires a separate device root or an approved migration. Sprint 08
binaries can still boot fresh with their bundled Dataset. Recovery to a
different revision requires a bundle with deferred native startup support.
A corrupt or missing audit or Dataset, a legacy audit without a deployment
anchor, and an unresolved activation all block startup. Do not remove the audit to force a
restart. A partial runtime bank swap stops dispatch and leaves the transaction
in doubt.

The Host recovery store admits up to 256 Dataset artifacts and 32 MiB
per deployment. It retains referenced history and rejects a new revision
before activation if it cannot persist the candidate.

Set `operation.initial_dataset` to `"bundle"` or a named Dataset in the
local device store to select the first boot revision for a fresh root.
Subsequent boots recover Working Calibration from the journal.
`--project-startup-dataset NAME|bundle` explicitly selects the initial revision
on a fresh root or requires an exact match on an established root. Use an
authorized Dataset activation to change established Working Calibration.

### Persisting automatic recording

Set `log_channel_limit` and `log_rate_limit` to independently admit up to 48
decoded/native channels and 1,024 values/s in this Host profile. Defaults
remain 16 channels and 256 values/s. These settings do not increase RX,
Measurement or Telemetry resources. For unattended, triggered recording across
restarts, include an optional `auto_record` block in `operation`:

```json
{
  "initial_dataset": "bundle",
  "auto_record": {
    "prefix": "vehicle",
    "retention": {"bytes": 50331648, "bytes_per_second": 262144, "event_slots": 2},
    "trigger_rules": [
      {"id": "event", "condition": "AUX_1", "mode": "rising", "debounce_ns": 0, "holdoff_ns": 1000000000}
    ]
  }
}
```

The example requires `AUX_1` to be a Boolean output. The builder binds its
token to a Catalog UUID and admits the trigger. Hardware and filesystem
capacity are still checked when the device starts recording. The owner
creates a fresh session per boot before serving clients. The pre-trigger and
post-trigger contracts remain fixed at 60 seconds each. Triggered recording
also requires enough elapsed history to fill the window.

To override the bundled unattended recording definition at launch, use
`--project-recording NAME` and choose an unused name in the recording root. The owner uses the project's Logging Table
before accepting connections. An optional `--project-recording-profile`
JSON file supplies `retention` and `trigger_rules` using the existing
retention schema. Select an admitted Boolean publication for an automatic
trigger. Normal SIGTERM shutdown finalizes the session. The standalone
qualification uses a logical-time 60-second pre-trigger and 60-second
post-trigger window.

With the pinned MDF and Qt environment, run the authored Host qualification
from `VCLP/`:

```sh
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests/engineering -p 'test_*project*.py' -v
```

This runs the four-bus CAN fixture, authored calibration restart and
failure cases, typed acquisition and independent MDF readback, and
two-boot automatic recording. The trigger windows use logical Host time.

## Staging an authored project on a running owner

Start the loopback owner with `--authored-project-staging`. This option
works with the reference owner or the trusted local authored owner described
above.

```sh
python -m engineering.network.host --root /tmp/sn01-staging \
  --credentials /path/to/keys.json --port 7500 --authored-project-staging
```

In SysAdmin, build a Host project, select its manifest and choose
**Stage and validate bundle**. Use an operator credential. SysAdmin declares
the component sizes, then resumes the digest-addressed transfers where they
left off. The receiving owner accepts up to four bundles of 8 MiB each,
with a 256 KiB limit on each metadata component. Staging files live under
`<root>/authored-staging` and remain available after an owner restart.

`HOST_METADATA_ONLY` means the file hashes and declared Host compatibility,
passive route, Catalog, typed bindings, Dataset, Logging Table and resource
budget passed validation. It carries `activation_available: false`.
The active runtime and its recording continue on the same Catalog. The
staging profile provides no executable admission or previous-good action.
The existing prelinked deployment profile has a separate allowlist and is
selected separately.

## Historical session download

An authorized Engineering client can list recordings with `session-list`,
then use `engineering.sysinspect.download.download` on a closed entry.
The downloader verifies SHA-256, resumes identical partial files by byte
offset and publishes the local manifest after the artifacts. The server
resolves paths from the verified session and serves file work outside the
native owner loop. The open recording continues during the transfer.

```python
import json
from pathlib import Path
from engineering.network.client import Client
from engineering.sysinspect.download import download

with Client(("127.0.0.1", 7500)) as client:
    device = client.call("identify")
    client.hello(device, json.loads(Path("/path/to/keys.json").read_text())["reader"])
    closed = next(row for row in client.call("session-list") if row["status"] == "COMPLETE")
    download(client, closed, Path("/path/to/local-session"))
```

This host slice serves manifest segments, referenced Catalog and dataset
artifacts, and committed per-segment plans. Native nested stream and media
bundles remain separate work.
