# Engineering

## Local host client

Build the existing host runtime with `python ci/run_host.py`, using the
toolchain described in [CI](../ci/README.md). Run the client from `VCLP/`
using the environment with the host MDF dependencies installed.

```sh
python -m engineering.cli --build build/host --journal /tmp/vclp-engineering-audit.jsonl
```

The client reads one JSON command per input line and returns one JSON result.
Start with `{"command":"status"}`, `{"command":"catalog","parameters_only":true}`,
`{"command":"frame"}`, `{"command":"measure"}` and
`{"command":"active-cell"}`. The Virtual ECU runs in a child process.
`frame` supplies the fixture's deterministic CAN input and advances one
release. Use `parameter` with an `object` UUID to inspect the active value.
The client starts with read access; pass `--editable` explicitly to allow
the local user to request calibration operations on this host instance.

For a cell change, send `cell` with a fresh `tx` UUID, the `base` hash
from status, the Catalog `object` UUID, `coordinates` and `value`.
Use `operation:"add"` with a positive or negative increment when needed.
Then send `compare`, `validate`, `prepare`, and `activate` with the same
transaction UUID. `outcome` reports its status and `history` lists active
revisions seen in this process.

The journal is durable audit and restart protection. The demonstration
starts a fresh Virtual ECU on launch. Historical active state is not
automatically reapplied to it.

```sh
python -m unittest discover -s tests/engineering -v
```

For local recording, start the editable client and send
`{"command":"record-start","path":"/tmp/vclp-local-recording"}` with a
fresh directory. Follow with frame and calibration commands as above.
`record-status` reports the active writer, and `record-stop` finalizes the
session and reports losses. The writer reserves its own acquisition queue.
Closing the client finalizes an open recording.
