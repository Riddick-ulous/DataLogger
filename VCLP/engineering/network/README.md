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
