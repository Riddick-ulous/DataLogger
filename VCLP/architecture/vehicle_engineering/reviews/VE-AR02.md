# VE-AR02 — Physical Model Core and Vehicle Assembly

Status: OWNER_ACCEPTED. D01–D09 accepted with explicit owner constraints on real-time solving and licenses. Review base 01e1b5623589a6ecd3fa7fcd177ecf497e3928e8.

| Decision | Status | Principle |
|---|---|---|
| AR02-D01 | OWNER_ACCEPTED | Hybrid directed computation and physical system connections; no in-house universal acausal compiler. |
| AR02-D02 | OWNER_ACCEPTED | Typed physical ports and separate directed signal ports; explicit verifiable energy, force and flow balances appropriate to fidelity. |
| AR02-D03 | OWNER_ACCEPTED | Hierarchical interchangeable components, subsystems and systems, independently simulatable and validatable when supplied suitable boundary conditions. |
| AR02-D04 | OWNER_ACCEPTED | Configurable hierarchical Vehicle Assembly with reusable topology templates and later custom assemblies. |
| AR02-D05 | OWNER_ACCEPTED | Explicit physical couplings; numerical strategy owned by solver. For real-time models, practically exclude solving and iteration in cyclic execution to obtain efficient solutions. |
| AR02-D06 | OWNER_ACCEPTED | Separate physics, capabilities/constraints and control/allocation; no hidden driving strategies or control decisions inside physics. |
| AR02-D07 | OWNER_ACCEPTED | External models and complete simulation backends are equally eligible for make-or-reuse evaluation; owner permits reuse of BR LTS and VCLP owned implementations; mandatory licensing review of other projects; no purchased software. |
| AR02-D08 | OWNER_ACCEPTED | Central versioned engineering model catalog with backend/capability metadata and explicit experiment-resolution compatibility checks; distinct from existing signal catalog. |
| AR02-D09 | OWNER_ACCEPTED | Model substitution as an engineering function with versioned compatible model variants and comparable experiments. |

## D05 — Real-time execution

Owner clarification: practically exclude numerical equation solving, convergence iterations and online optimization from the cyclic real-time model path. Prefer direct algebraic evaluation, bounded lookup/interpolation, pre-resolved coupling and explicit fixed-cost state updates. Ordinary fixed-count arithmetic, traversal, and explicit time integration are not iterative convergence solves. Initialization, precomputation and offline optimization may use appropriate solvers outside cyclic RT. No exception to cyclic solving is implicitly approved; any proposed exception requires separate owner review and target qualification. This does not relax existing task budgets, safety/actuator authority, logging or scheduling. Detailed implementation interpretation and budgets to be reviewed in AR03/06.

## D07 — Reuse and licensing

Owner clarification: no purchased software. Required development, build, execution and deployment must have a no-paid-license path; third-party code/models/backends require explicit license, rights and dependency review before admission. Reuse-first for owned BR LTS and VCLP code is authorized by owner; this does not establish rights for embedded third-party code, coefficients, maps, datasets or measurement records, nor override existing VCLP frozen interfaces and qualification gates. Optional historical MATLAB/Simulink reference evidence is not a required paid dependency. Proposed admission procedure: pin versions, identify source and SPDX/license terms (including transitive dependencies), check intended commercial use/modification/distribution and obligations, record notices/SBOM, reject incompatible or unresolved items. No framework approved solely because source is public or free of charge.

## Boundaries

Physical port semantics do not automatically enforce conservation: assembly/solver must check the corresponding equations; directed signal connections do not imply power flow. Hierarchical components require appropriate boundary conditions, capabilities, and explicit state ownership. External backends can own a complete system and its integration, but only through an admitted adapter and declared causal/ownership contracts. Candidate technologies from the review (e.g. Chrono, Modelica, OpenModelica and FMI) are not selected or license-cleared. Catalog is a distinct model registry, not a second signal or calibration authority. Substitution occurs between resolved experiments, not by unapproved hot swapping during execution.

AR03 addresses interfaces, state ownership and solver execution. No new code, paid software, dependency, timing budget or target qualification admitted by this decision. Parent ADRs and VE-WP00 remain open.
