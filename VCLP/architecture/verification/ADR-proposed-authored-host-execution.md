# ADR proposal — Authored Host executable admission and recovery

**Status** · Proposed. Remote upload continues to terminate at metadata
validation until the execution profile has been approved and qualified.
**Scope** · WP3.12 Host development device using ICD-09 and ICD-11.
Physical SN01 loader, provisioning and timing remain under WP2.06–2.10.

## Trust and capability decision

Provision a device-local set of trusted build public keys under the existing
supervisor's authority. Authorize uploading, approving build identities and
activating deployments separately. Use a detached Ed25519 attestation
covering a domain/version label, SHA-256 of exact ICD-09 manifest bytes,
SHA-256 of exact executable bytes, the build identity and the execution
profile ID. Key provisioning and revocation are local administrative actions.
Verification repeats at prepare, start and rollback. Preserve the existing
prelinked manifest allowlist and introduce no signature field into ICD-09.

The supervisor copies the fully verified closure into a content-addressed
directory it owns. The candidate receives a read-only view of that closure.
Resolve and verify the actual executable in the same protected directory
that the launcher uses. A metadata validation receipt alone conveys no
execution permission.

## Execution profile

Qualify a dedicated unprivileged user on a Linux development device using a
systemd-managed service. Give the candidate a private mount namespace, a
minimal read-only executable/library/bundle view and bounded private scratch.
Keep owner credentials, recording roots, calibration journals, staging and
sockets out of the candidate view. Give the candidate only bounded framed
stdin and stdout for its existing ProjectProcess control interface. Deny
network, ambient capabilities, privilege escalation and access to other
processes. Limit CPU time and rate, memory, process count, output and startup
time. Stop the entire process group or cgroup on failure or replacement.

Qualification must cover signer substitution, revoked keys, changed bytes
after validation, denied filesystem/network operations, process or memory
limit exhaustion, descendant cleanup, timeout and malformed control replies.
Run candidates under test credentials and isolated file roots. Require an
observed native publication in addition to the ready reply and Dataset
readback. This is a Host execution gate. Host isolation evidence provides
no physical timing or target ELF evidence.

## Activation and recovery sequence

Reuse LocalDeployment and the current ProjectProcess adapter. Persist the
verified candidate closure and previous-good closure before entering
prepare. Fence the request to the active manifest, generation and owner
incarnation. Record the pending transition before controlled effects.
Finalize active recording and persist its result under its old Catalog and
boot identity. Start the candidate in the admitted service and verify boot,
Dataset and an actual native publication. Publish the new Catalog, boot and
generation as one owner transition only after those checks pass. Existing
sessions must reconnect for new subscriptions.

On a confirmed failed start, stop and reap the candidate and re-admit the
exact retained previous-good closure. Require the same startup and publication
checks before advertising restored state. On interruption with uncertain
native state, persist IN_DOUBT and resolve only with fresh authoritative
generation and incarnation evidence. A restored project starts a separate
recording session. Never carry the old recording lease across project
replacement.

## Qualification environments

PR #2's existing VCLP support regression ran successfully on GitHub Actions
in run 49650663590. The support workflow specifies `ubuntu-24.04` and Python
3.12.14. Its job covers support checks, plan and policy validation
and evidence publication. It contains no executable isolation qualification
step. Reuse that environment for build attestation vectors and negative tests
with reviewed binaries and no production keys. Add Linux execution tests
only after a candidate runner proves the required isolation facilities.
GitHub workflow identity and workflow success confer no device trust on their
own. [Support regression run](https://github.com/Riddick-ulous/DataLogger/actions/runs/49650663590)

A separately provisioned Linux development device is the reference candidate
for first activation qualification. It needs a named administrator, a
dedicated execution user, systemd and cgroup v2, the reviewed service profile,
local test build keys and an isolated device network. No such device was
provided for this sprint. The published Sprint 04 Cloud assessment still
applies. No additional Cloud isolation probes were run.

## Preparation interface for review

The staging boundary supplies the exact verified manifest and executable
digests and an immutable component map. A separate trust provider would
evaluate these identities, the proposed profile identifier and build
evidence. The provider result would be scoped to that candidate and the
requested action. Keep this boundary separate from the metadata receipt.

The execution supervisor boundary would accept an admitted candidate and
return process state and an owner incarnation. Independent startup
verification needs the observed boot, Dataset revision and publication
identity in addition to the supervisor state. Reap an entire execution
unit before confirming it stopped. Record unknown state as IN_DOUBT when
the current incarnation cannot be independently established.

The inert fixture covers exact byte identities, changed inputs, a
ready-only reply, stale incarnation and interrupted recovery. Its expected
outcomes describe later qualification checks. [Supervisor review vectors](sn01-authored-supervision-vectors.json)
