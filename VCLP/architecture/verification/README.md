# Host implementation evidence

The initial documentation import is commit `1f6bc3c`. From VCLP,
`python validate_plan.py` validated the planning structure, dependency
DAG, 24 GA-002 references, 56 AR index entries and 14 initial-tranche
references. It does not execute product tests.

The [SN01 MVP readiness matrix](sn01-mvp-readiness.md) maps the connected
Engineering workflow and legacy reuse to the existing acceptance criteria.

Linux clean-checkout evidence is in [host-linux.json](host-linux.json)
and [host-linux.xml](host-linux.xml). The earlier, infrastructure-only run
is in [WP5.01-linux.json](WP5.01-linux.json) and
[WP5.01-linux.xml](WP5.01-linux.xml). Commands and build artifact digests
are recorded in the JSON reports. Both runs use `python ci/run_host.py`
from VCLP with pinned tools on PATH.

| Work package | Verified on Linux | Outstanding work |
| --- | --- | --- |
| WP5.01 | INF-001 Linux configure/build/CTest with commit, versions and SHA-256. INF-002 rejects a forbidden core include. INF-003 rejects a component with no version or license. | INF-001 Windows run and hosted CI registration. Root-level workflow changes are outside the assigned VCLP boundary. |
| WP1.01 | CAT-001–003 and REG-24 reference cases for identity, ownership, dimensions, bounded types, NaN and capabilities. | Review of logical descriptor shape, conversion rules, serialization and code-first extraction. |
| WP1.02 | CAT-004–006 and REG-03 fixture with 65,536 slots, capacity rejection, stable hash, generation turnover and qualified DBC source keys. | Integrate real imports and deployment catalog compiler. Review persisted primitive encoding and conflict provenance. |
| WP1.05 | ABI-001 host layout and exception/panic containment. ABI-003 static C reference lifecycle. ABI-002 major rejection and size/optional-prefix checks exercised in part. | ABI-002 invalid handle on real callbacks, REG-15 code-first instrumentation and catalog conflict integration. ARM evidence in WP2.09/11. |
| WP3.01 | WIRE-001–003 host cases for FAST32/EXT and malformed input. WIRE-004 exercises unknown timing semantics only. | TIMED32/GROUP wire review, remaining record types, HELLO/transport integration and target link measurements. |
| WP5.02 | RUN-001–003 exercise all four statuses, seed-based replay and no fixture. | Hook up a verified HiL adapter when available. The runner reports BLOCKED for that target today. |

The JSON manifests and test specs preserve the imported planning baseline.
The table reports actual evidence and does not close work packages or
freeze the host prototypes as product contracts. Signal Store (WP1.04)
still needs WP1.05 runtime contracts. Virtual ECU (WP5.03) also depends
on WP1.04 and scheduler integration. MDF4 and standards PoCs
(WP3.04/WP3.08) remain open. Track bench prerequisites separately in
[hardware/p1/BLOCKERS.md](../../hardware/p1/BLOCKERS.md).
