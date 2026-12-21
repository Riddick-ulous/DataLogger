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
