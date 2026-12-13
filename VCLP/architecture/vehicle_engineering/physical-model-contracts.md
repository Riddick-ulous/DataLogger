# Shared physical model contracts — proposal

A component exposes supported fidelity, typed parameters and state layout, initialization, input-domain validation, algebraic evaluation, derivative/residual when applicable, event/transition proposal and diagnostics. Mathematical evaluation is pure for identical inputs; state is caller-owned, with a separate accepted-step commit. Trial steps cannot mutate committed state. No hidden persistent/global MATLAB-style state, I/O or solver-specific iteration inside an algebraic evaluation. Iterative inverse models explicitly expose tolerance, convergence and maximum iteration count; bounded deterministic variants need separate qualification.

## Conventions and validity
Proposed SI: m, s, kg, N, Nm, Pa, K, rad, rad/s, A, V, W, J, dimensionless fractions. Native signals with other units convert at adapter boundaries, preserve original provenance. Vehicle frame x forward, y left, z up; positive rotation right-hand, yaw positive left; wheels FL/FR/RL/RR with explicit order. Normal contact load is nonnegative magnitude; wheel force frame and force-on-body versus force-on-road defined by each contract. Road frame tangent/left/up, track s increases in direction of travel. Define slip denominator, slip signs, reverse, low-speed limit, wheel speed sign, camber orientation and left/right transform against historical equations before approval. Not all legacy source signs are resolved. No unqualified clamping/extrapolation or conversion of invalid values to zero. Status classes proposed: OK, OUT_OF_DOMAIN, NO_CONTACT, NON_CONVERGENCE, MISSING_DATA, INVALID_CONFIGURATION, NUMERIC_FAILURE; flags distinguish degraded approximation and explicit clipping.

## Fidelity matrix
| Family | QSS/spatial | Time-domain | RT qualification target |
|---|---|---|---|
| Body/load transfer | point mass; quasi-static axle/wheel loads, aero balance | planar 3DOF, wheel speeds; optional roll/pitch/heave | bounded fixed-state subset, measurable WCET |
| Tire | pure/combined slip, friction envelope, MF5.2 candidate | same steady-state tire law + relaxation states if supported | domain-bounded law, no unbounded inversions |
| Suspension/steering | kinematic maps and quasi-static loads | kinematics, compliance and optional dynamic states | simplified validated maps |
| Aero | force/moment from speed, balance and maps | same law with ride-height/yaw inputs if qualified | bounded interpolation |
| Powertrain | torque-speed, gear/efficiency limits | motor/shaft/inverter states and discrete shifts as needed | deterministic torque response |
| Brake | available torque and distribution | actuator dynamics, lock and blending | bounded actuator state |
| Battery/energy | energy and charge integration, power limits | equivalent circuit and thermal coupling when qualified | selected reduced-order states |
| Thermal | steady losses/limits | lumped temperatures and heat paths | bounded reduced-order model |
| Driver/environment | speed targets, constraints, grip/grade/wind | controller requests and disturbances | scheduled deterministic inputs |
| Sensors/actuators | not necessary for basic lap prediction | actual plant observation and actuator response, noise/latency | explicit sample/hold and seeded noise |

Wheel-contact load must be computed consistently with tire demand, aero and suspension; no force at unloaded contact in a qualified variant. Quasi-static balance is algebraic; dynamic states are owned by the plant. Do not equate historical approximation to a validated physical law. Coupled iteration requires residuals and convergence status.

## Migration priorities
Historical sources in [inventory](model-inventory.json) and [findings](technical-findings.json) remain the reference for legacy behavioral reproduction. First qualify aero/load/track helpers and spatial behavior; preserve historical time integration in legacy comparison, introduce corrected integration only as a distinct variant. For MF5.2 preserve pure/combined-slip variants until equivalence and coefficients rights established; independently verify signs, units, zero load, combined-slip limits, inverse search and continuity. For brakes resolve incomplete calculateBrakeTorque helper and actual solver path before porting. Battery inline solver behavior is not equivalent to the uncalled helper by assumption; distinguish OCV, terminal V, signed current/power, loss, SOC and temperature, enforce energy/charge balance. Map units and axis monotonicity must be explicit, including interpolation, bounds/extrapolation, missing values, dimensions and memory budget. Large legacy motor maps cannot be assumed to fit FL07 64x64 capacity. No changes to frozen library to accommodate this.

## Interface sketch (not code or ABI)
ModelDescriptor -> capabilities, revision, input/output/state schema, validity domain.
resolve(parameters, environment) -> immutable parameter snapshot / diagnostics.
initialize(snapshot, conditions) -> state + consistency report.
evaluate(snapshot, state, inputs, context) -> outputs + diagnostics.
derivative_or_residual(snapshot, state, inputs, context) -> derivatives/residual.
event_indicators(...) -> crossing values; transition(...) -> proposed next state.
Accepted step owns state commit; rejected trial has no side effects.

Each model contract must name source path/blob, equations and algorithm, dimensions/signs, state and initialization, dependencies, limits, numerical accuracy, test vectors, and applicable fidelity. Per-model contracts not fully closed. Use [V&V](verification-validation.md) and [solver architecture](solver-architecture.md).

## AR02 owner constraints

[Accepted principles](reviews/VE-AR02.md): typed physical and signal ports; hierarchy and independent boundary-conditioned simulation; balances and ownership explicit; model registry and compatible substitution. Native directed evaluation remains efficient; external acausal backends are optional candidates, no universal compiler. No purchased software; license and rights gate before external dependency admission.

## AR03 owner clarification

Owner explicitly accepts compact integral and binary types for discrete data. Physical floating-point precision is separate from semantic data type. Use bool/logical flags for binary quantities, bitsets or packed bit fields for suitable storage/wire layouts, fixed-width integers for counters, indices, enumerations and integer time, and qualified fixed point where useful. A logical one-bit value does not imply a native independently addressable one-bit C++ object; define representation at the storage/IPC boundary. Avoid compiler-dependent bitfield layout as a public ABI. Packing must account for read-modify-write, atomicity, ownership, alignment, endianness and timing cost. No unnecessary floating-point encoding of events or enums. FP64 reference applies to physical numeric computations, not all signal types. Existing signal catalog and ABI representations remain authoritative; any extensions need owner review.

See [accepted AR03](reviews/VE-AR03.md) for capability interfaces, explicit instance state, accepted commit, initial-state provenance, checkpoint/replay, and diagnostics.
