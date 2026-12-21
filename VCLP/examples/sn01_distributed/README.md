# Authored SN01 placement fixture

Four native applications and five cyclic tasks exercise the four User Cores.
The generated graph places the first two cores on RT-A and the others on
RT-B, with two F64 edges from RT-A to task 11. The trusted local Host runner
executes all five tasks in one process. Split RT fixtures currently use the
prelinked Reference Vehicle. The placement export carries no activation
authority and defines no deployed wire encoding.

Generate the compiler-independent placement plan from a disposable fixture
copy while running in the VCLP directory.

```sh
python -c 'from engineering.sysadmin.project import build; import sys; print(build(sys.argv[1], plan_only=True, distributed_plan=True)["plan"])' /path/to/fixture/project.json
```

The generated `project-plan.json` includes the digest of `placement.json`.
Peer edges identify Catalog objects and their producer and consumer tasks.
Target/SIL deployment still has to admit transport resources, coherence
groups, boot and epoch handling, and receiver bindings before constructing
the corresponding streams.

### Run the split Host SIL qualification

The connected test exports that plan, checks its source and placement
digests, builds the trusted Host artifact, and runs an RT owner for each
side using the same linked runtime. Generation 1 and one cross-RT
co-released publication group are admitted for this profile.

```sh
python -m unittest discover -s tests/sil -p test_authored_nodes.py -v
```

Set `VCLP_AUTHORED_NODE_EVIDENCE` to a writable file to retain the observed
process IDs, boot IDs, Dataset and deployment identities, consumer
observations and committed window sizes. The test uses loopback Engineering
for metadata staging, Measurement and Telemetry. The two owners run an
explicitly verified local bundle. The staging endpoint cannot start it.

Run the trusted Previous-Good scenario with:

```sh
python -m unittest discover -s tests/sil -p test_authored_deployment.py -v
```

The existing ICD-09 coordinator stages two known builds. Their local
runtime adapter starts two RT processes per activation. The scenario
commits A, commits B, restores A, reconciles a lost acknowledgement
after starting B, then exercises incomplete activation. Set
`VCLP_AUTHORED_DEPLOY_EVIDENCE` to capture transition and readback details.
