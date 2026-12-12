# Local host deployment CLI

`python -m engineering.cli.deployment` composes the existing Engineering session,
content staging, prelinked admission and persistent deployment service. A local
supervisor supplies a trusted profile, a state root and two inherited descriptors
connected to a live native owner. The host test owner is
`build/host/vclp_native_deployment_owner`. The process can remain alive when the CLI
is restarted. Use one state root per owner. The profile admits exact manifest
SHA-256 hashes, artifact sizes, immutable fixed components and approved selector
mappings. The supervisor grants write privileges with `--editable`.

Commands are one JSON object per line. `manifest` is the exact serialized
manifest as a JSON string. `stage` returns the transfer plan and received offsets.
`upload` adds a chunk via `digest`, `offset` and `hex`. `validate` verifies completed
artifacts and compatibility. Use `status` to obtain the last verified
`active_generation`, or zero before the first activation. Include that value
as `expected_generation` in `activate`, `verify`, `rollback` and `recover`.
After interruption, `verify` reconciles an IN_DOUBT target using fresh native
readback. `readback` returns host fixture publications. `system-status` projects
native operating state and persistent deployment health. Unavailable
observations are null.

The connected workflow is reproducible with:

```sh
cmake --build build/host --target vclp_native_deployment_owner
ctest --test-dir build/host -R deployment_staging --output-on-failure
```

The test supervises the native owner, runs separate CLI processes with inherited
pipes and deliberately interrupts management after the native activation reply
becomes readable. On reconnect the nonce fence drains stale replies before
readback. The launcher and pipe are host-local. Production transport, credentials,
real executable artifacts and target loader admission are separate work.
