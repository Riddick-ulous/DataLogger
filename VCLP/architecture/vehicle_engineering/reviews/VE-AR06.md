# VE-AR06 — Native SIL, real-time and model deployment

Status: OWNER_ACCEPTED. D01–D13 accepted with owner clarification on HiL recommendation and optional ECU deployment. Review base fe90b9da327c14b7f577e6ad0ecb207abf81338e.

| Decision | Status | Principle |
|---|---|---|
| AR06-D01 | OWNER_ACCEPTED | Common model lifecycle, versioned reference models and independently qualified reduced RT variants with traceable relationship. |
| AR06-D02 | OWNER_ACCEPTED | Native SIL executes actual application source basis; synthetic algorithms are not substitutes. Encourage physical hardware deployment, PiL/HiL and real load tests before vehicle use, not a universally mandatory HiL release gate. |
| AR06-D03 | OWNER_ACCEPTED | Integration levels S0–S7 with reusable scenarios, parameter revisions and test vectors. |
| AR06-D04 | OWNER_ACCEPTED | Explicit plant boundary separating ground truth, virtual measurement chains, actual ECU inputs and actuator commands. |
| AR06-D05 | OWNER_ACCEPTED | Reusable ideal and realistic virtual sensors/actuators with physical, timing and metrology contracts. |
| AR06-D06 | OWNER_ACCEPTED | Deterministic virtual time, explicit causal sensor/task/publication/actuator coupling, existing scheduler. |
| AR06-D07 | OWNER_ACCEPTED | Declared partitionable computational units, build-time dependency/resource analysis and existing resource manager; no arbitrary code splitting or live migration. |
| AR06-D08 | OWNER_ACCEPTED | Mandatory qualification for claimed hard RT deployment; distinguish observed timing, justified min/max bounds, scheduler budgets and end-to-end latency; no RT approval for unqualified paths. |
| AR06-D09 | OWNER_ACCEPTED | Optional model-to-deployment branch with application, configuration and calibration packages through existing deployment manager; offline and live engineering models are independent first-class endpoints and need not be ECU deployable. |
| AR06-D10 | OWNER_ACCEPTED | Common external backend contract, FMI through WP5.05, justified tool-specific adapters, no paid prerequisite. |
| AR06-D11 | OWNER_ACCEPTED | Versioned reproducible physical/sensor/communication/operational scenarios and fault injection via existing Virtual ECU. |
| AR06-D12 | OWNER_ACCEPTED | Separate measurement replay, algorithm replay and closed-loop counterfactual simulation; common state/data/parameter/recording contracts. |
| AR06-D13 | OWNER_ACCEPTED | Profile-specific qualification and versioned evidence; build/target/resource/model-bound changes trigger requalification assessment. |

## D02/D08 — Hardware evidence and customer release policy

Owner encourages real hardware deployment, processor-load measurement and HiL testing before vehicle use but explicitly does not want universal mandatory HiL as a customer release policy. Recommend project-configurable evidence and release profiles, with explicit NOT_RUN/UNQUALIFIED status and limitations, no implied vehicle authorization. Platform hard-RT resource/timing admission remains mandatory per D08; no bypass of existing VCLP protections, or inference that SIL/HiL alone establishes timing or physical safety. Hardware timing evidence is necessary for the hard-RT claim, but full HiL is not the only evidence method. Applicable project/vehicle safety responsibilities remain with integrator.

## D09 — Engineering endpoints and optional deployment

Owner requires standalone model-level engineering as a first-class outcome: offline simulation, model identification, setup studies, uncertainty, downloaded-data analysis and live host computation do not need ECU generation, resource admission or HiL. Optional deployment paths only when operational usage requires them; a model can end as a report, derived channel, reference model, map or study result. On-target variants separately qualify. No automatic promotion or requirement to implement every model in a deployable language/profile beyond the accepted common architecture.

## Existing integration evidence

Prior read-only review at 65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d examined [Virtual ECU](https://github.com/Riddick-ulous/DataLogger/tree/65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d/VCLP/simulation/virtual_ecu), [plant boundary test](https://github.com/Riddick-ulous/DataLogger/blob/65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d/VCLP/tests/sil/test_plant_boundary.py), [four-app test](https://github.com/Riddick-ulous/DataLogger/blob/65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d/VCLP/tests/sil/test_four_app_reference.py) and [REG-14 evidence](https://github.com/Riddick-ulous/DataLogger/blob/65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d/VCLP/architecture/verification/WP5.06-reg14-connected-linux.json). Host fixture evidence is not target WCET or a physically qualified plant. Current integration head 3b1682524b9b5bf98fa1633cd62d4d843764ab4c observed, not merged or requalified here. Existing WP5.03/5.05/5.06, resource manager and runtime authorities retained.

Next AR07 verification, qualification and architecture release. No code change, build/test or target admission in this increment.
