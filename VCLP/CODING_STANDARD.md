# Clean & Predictable Code — Coding Standard v1.0

Applies to new and modified first-party code. Correctness, approved contracts, safety, clarity, testability and maintainability take precedence over speculative optimization. Required latency, throughput, memory and real-time budgets remain mandatory. Follow existing language conventions; do not reformat unrelated legacy code. This is a project standard inspired by Gerard J. Holzmann, *The Power of 10: Rules for Developing Safety-Critical Code* (IEEE Computer, 2006), not a claim of NASA/JPL compliance.

## Mandatory rules

- CS01 — Simple control flow: no direct or indirect recursion, `goto`, `setjmp`/`longjmp`, unbounded callback cycles or hidden control-flow macros in new application code. Prefer early returns, explicit states and straightforward iteration.
- CS02 — Bounds: loops over finite input need explicit limits where resource exhaustion is possible; retries, queues, waits and IPC require bounds/timeouts, error paths and cancellation. Persistent services/schedulers require a defined shutdown path. RT loops require demonstrable bounds.
- CS03 — Complexity: aim for functions <=60 lines, cyclomatic complexity <=10, nesting <=3, files <=500 lines and <=5 parameters. Review and explain functions >100 lines, complexity >15, nesting >4, files >1000 lines or >7 parameters. Avoid artificial fragmentation to satisfy metrics.
- CS04 — Ownership: define ownership/lifetime of memory, buffers, sockets, files, threads, locks and handles. Use RAII/context managers or explicit C cleanup. Bound caches and queues; avoid hidden shared mutable state.
- CS05 — Validation: check external inputs, indices, lengths, ranges, versions and meaningful return values. Use assertions for internal invariants, not for input validation or required release-build checks. No silently swallowed errors.
- CS06 — Explicit data: meaningful names, types, units, scale, timebase, validity and overflow behavior. Avoid magic values and surprising conversions. Document non-obvious invariants and interfaces.
- CS07 — Simplicity: no speculative framework, dependency, generic plugin system, deep inheritance, reflection or metaprogramming without demonstrated need. Prefer existing components and conventional idioms.
- CS08 — Concurrency: explicit ownership, synchronization, lock order, cancellation and shutdown. Avoid cyclic waits and callbacks; lock-free code requires a demonstrated requirement and qualification.
- CS09 — Errors: propagate meaningful failure status and diagnostics; recovery must be explicit and bounded. No empty catch/except handlers, hidden failure or false success.
- CS10 — Optimization: first establish a requirement or measured bottleneck, baseline, improved measurement and functional regression. Do not trade clarity for theoretical performance.

## Real-time profile (in addition to the general rules)

No dynamic allocation or blocking I/O in the real-time execution path; preallocate resources at initialization. Statically defensible bounds for loops, stack and queues; explicitly budget scheduling, IPC and worst-case latency where required. No unapproved changes to ABI, timing, safety boundaries or public contracts. Existing approved callback/dispatch tables and function pointers are allowed with documented signatures and bounded behavior. Do not infer target timing from host tests.

## Agent rules

Read approved architecture, relevant requirements and existing/legacy code before implementation. Legacy is read-only unless explicitly authorized; reuse concepts within the approved architecture. Keep changes scoped; no duplicate implementation, broad refactoring, new dependencies or incompatible interface changes without authorization. Never weaken or remove acceptance tests, hide failures with mocks, alter quality gates or invent evidence. Do not mark placeholders complete or claim hardware qualification from SIL/host tests. Stop the affected path and record a decision request if a new architectural decision is needed. A local review is provisional. No agent may change its own policies or credentials.

## Verification

Use existing repository validators, tests, compilers and linters first. New/changed code must not introduce new warnings or static-analysis violations. Use strict compiler diagnostics, clang-tidy/cppcheck, sanitizers, Ruff/type checking and complexity analysis where compatible with the target and installed toolchain. Record actual commands, exit codes, test counts, toolchain, commit and unexecuted checks. Preserve existing tests and evidence. Review exceptions explicitly; no autonomous waiver of a hard rule. Separate host/unit/SIL, target and HIL evidence. A successful build alone is not release approval.

## VCLP application of the coding standard

Existing approved architecture, ICDs and WP contracts remain authoritative. Do not interpret this guide as a new system-architecture decision.

- For CAN/CAN-FD, validate DLC, frame length, identifiers, timestamps, signal range and validity. For MDF/A2L/DBC/CDF, validate sizes, indices and versions. Explicit units and timebases in public interfaces.
- For RT nodes and native apps, observe the approved 500-us scheduling contract, memory/stack budgets and isolation of recording; no heap allocation or blocking I/O on the RT path. Keep existing qualified dispatch/ABI mechanisms; do not invent alternatives.
- Check the legacy implementation before implementing missing workflows, but keep legacy read-only and preserve the approved Greenfield boundaries in AGENTS.md.
- Run the plan validator and applicable WP tests; preserve requirement-to-evidence traceability and separate host, SIL and actual hardware evidence.
- For AutoWorker only: its controller branch, scope, architecture and test policies supersede any generic agent instruction to commit or push to vclp-development. The controller alone publishes to dedicated worker branches; manual IBN and cloud development are unchanged.
