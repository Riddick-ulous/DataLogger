# Publication evidence report

Verified remote architecture snapshot: `e0d187c3cc3f8b133dcc5f51b698d73ac48d7365`.
Branch: `vclp-vehicle-engineering-development`.
Base: `a935ab566868a7fe9615934ddfe4594614b2d09e`.
Phase 1 initial publication: `d8ce3008705a1ab564b1c45b74e4315389ac48b4`.
Phase 1 consolidation: `9fb7a07b3fecf9fb3bf992629ab5315fab3eadf8`.
Architecture baseline: `312d7e99a53013630668dbc5b946745ce07a248c`.
Architecture refinement: `e0d187c3cc3f8b133dcc5f51b698d73ac48d7365`.

## Remote checks actually performed
| Check | Result | Evidence |
|---|---|---|
| Remote ref at inspected snapshot | PASS | Git ref object equals inspected commit |
| Comparison against verified base | PASS | 12 commits ahead, 0 behind, 31 added files, all inside VCLP/architecture/vehicle_engineering/ |
| Recursive tree | PASS | Not truncated; 31 expected files present |
| Structured artifact parse | PASS | 14/14 published JSON files parsed directly from pinned remote commit |
| Model IDs | PASS | 44 unique, all 84 lexical edge endpoints resolve |
| Data IDs | PASS | 70 unique |
| Feature IDs / dependency rows | PASS | 86 unique features, 86 unique rows; coverage and all referenced feature IDs resolve |
| Finding IDs | PASS | 40 unique: 36 historical + 4 new |
| ADR IDs and status | PASS | 16 unique; all PROPOSED |
| WP IDs / dependencies | PASS | 14 unique; all internal edges resolve; graph acyclic; all proposed/not started |
| Relative Markdown links | PASS (scope limited) | 59 links in 16 current Markdown documents; no missing paths. Historical archive excluded; link anchors and external URLs not validated |
| Guardrails | PASS for compared change set | Documentation and JSON additions only; no product code, binary data, frozen FL changes, ABI, Calibration authority or recorder changes |
| Product tests / validate_plan.py | NOT RUN | No provisioned checkout/test environment for execution in this increment |
| Physical and native qualification | NOT RUN | Static audit only; historical reports are not fresh runs |
| Phase 1 closure | OPEN | Detailed contracts, semantic GUI review, data decoding/provenance/rights and independent reference coverage unresolved |

Source audit: 44 model/helper files, 1350 candidate assignment/equation statements, 24 verified selected container extractions, 395 app method declarations and 287 binding candidate lines. This is a static census; no exhaustive executed call graph, callback semantics or qualified numerical behavior established. Data inventory is metadata-first, not a fully decoded data migration.

All findings are in [findings](technical-findings.json), limitations in [closure](phase1-closure.md), and existing-owner integration constraints in [dependencies](integration-dependencies.md). All architecture decisions remain proposed. Publication evidence is based on the parent snapshot because a report cannot include its own commit hash; final publication ref is checked after committing this report.
