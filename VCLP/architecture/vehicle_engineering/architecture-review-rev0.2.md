# VE-WP01 — Architecture Rev. 1.0 decision review packet (pre-read, Rev. 0.2)

**Not an approval.** This packet prepares a joint review while VE-WP00 remains open. All 16 ADRs remain PROPOSED. Recommendations are engineering judgments, not decisions already authorized. The current review has refined technical evidence and architectural boundary proposals; no interface or implementation has been released.

## VE-ADR-001 — Shared model core

Recommend accept design principle. Common model core; distinguish physics, equilibrium/envelope and control allocation.

Approval: PENDING.

## VE-ADR-002 — Language and host boundary

Owner decision required. Recommend C++20 private native core with stable versioned C host facade (no C++ objects across boundary); C11 alternative especially deterministic core. Select only after prototype/toolchain comparison; no ECU ABI change.

Approval: PENDING.

## VE-ADR-003 — Units and frames

Recommend accept with adapter gates. Use FL06 SI/right-handed conventions, positive normal magnitude, explicit port orientation. Legacy track/camber/slip conversion separately qualified; no global sign flip.

Approval: PENDING.

## VE-ADR-004 — State ownership

Recommend accept. Caller-owned instance state, accepted-step commit and explicit event lifecycle; no prior-pass scratch contamination.

Approval: PENDING.

## VE-ADR-005 — Track and domain mapping

Recommend accept. Versioned directed track, signed curvature, explicit s/time mapping, closed seam and topology; no implicit source sign.

Approval: PENDING.

## VE-ADR-006 — Data/parameter and map contracts

Owner decision required. Typed canonical parameter schema, strict version migration, explicit unknown fields and blocked rights, separate large map service; defer physical serialization/opaque decoder.

Approval: PENDING.

## VE-ADR-007 — Solver separation

Recommend accept. Spatial QSS, dynamic ODE/DAE and fixed-step orchestration distinct, common physics. Joint force envelope for corrected QSS.

Approval: PENDING.

## VE-ADR-008 — Native SIL integration

Recommend accept boundary only. Actual native applications via WP5.03; no competing scheduler; cadence/hold contract requires owner acceptance and native evidence.

Approval: PENDING.

## VE-ADR-009 — Result storage and series

Owner decision required. Keep measurement MDF authority. Recommend immutable result manifest and MDF-compatible time-series where suitable; spatial axis and array artifact option evaluated with WP4.09, not final format choice.

Approval: PENDING.

## VE-ADR-010 — SysInspect UI ownership

Recommend accept. Extend existing Qt workspaces/display/analysis; no duplicate acquisition, capture or signal authority.

Approval: PENDING.

## VE-ADR-011 — Verification and validation

Recommend accept. V1 analytical, V2 numerical regression, V3 historical physical, V4 new physical; system/RT separate. Thresholds not approved.

Approval: PENDING.

## VE-ADR-012 — Execution fidelity and optimization

Recommend accept. Composable capability/fidelity variants, immutable study runs; no premature RT qualification.

Approval: PENDING.

## VE-ADR-013 — Model interface and capability negotiation

Recommend accept with API review. Typed capabilities and pure constitutive evaluation, separate inverse/capacity and accepted state transition. Actual signatures and resource sizing not approved.

Approval: PENDING.

## VE-ADR-014 — Function Library integration

Recommend accept boundary only. Reuse frozen FL via qualified integration, no changes or merge; FL06 slip domain and FL07 map bounds respected.

Approval: PENDING.

## VE-ADR-015 — Model migration and qualification

Recommend accept. Legacy parity first, corrected models separately versioned; explicit known defects and independent reference.

Approval: PENDING.

## VE-ADR-016 — Deterministic execution

Owner decision required. Existing virtual time with causal sample/hold and integer ns schedule, target admission measured; exact simultaneous ordering and multi-rate contract defer to runtime owners.

Approval: PENDING.

## Decisions requiring explicit discussion

1. **Native model language and ABI boundary:** prefer C++20 private composition with a narrow C-compatible host facade, versus C11 throughout. Compare allocation discipline, native state layout, deterministic subset, compiler/toolchain availability, Python FFI and representative benchmark before freeze. No decision to extend Application ABI.
2. **Scope of canonical data/parameter schema:** strict typed revision and separate raw legacy adapter; approve explicit migration policy for old single-track/unknown units and unsupported objects, and postpone file encoding until prototype.
3. **Result storage:** keep MDF4 for existing measured and native capture; simulation result manifest/typed adapter; select spatial/multidimensional array persistence only with WP4.09 owner. Do not fake real measurement sessions.
4. **RT/SIL sequencing:** adopt existing virtual clock/scheduler as authority; approve sample/hold semantics, input and output visibility at ticks, tie breaks and latency before native implementation.

## Proposed acceptance conditions

Resolve or explicitly disposition all architecture-affecting open issues (see [semantic review](semantic/semantic-review.md)); rights/opaque/unit uncertainties remain blocked at adapter admission, not silently accepted as model evidence. Approve core domain boundaries and the 16 ADRs individually; confirm open implementation questions and test plan, with native and data-engine owners. Only then publish **Vehicle Engineering Architecture Rev. 1.0** as approved, distinguishing approved design from unqualified implementation. VE-WP00 remains IN_PROGRESS and VE-WP01 review-preparation only. No merge or product implementation.

## VE-WP00 boundary disposition

See [seven proposed closure dispositions](semantic/closure-dispositions.json). The owner can approve safe deferral of implementation/qualification evidence without approving the unresolved legacy adapter, coefficient rights, native integration or physical model. Until that disposition and the ADR review are explicitly accepted, VE-G1 remains open and Rev 1.0 is not released.

## Subsequent owner review

[VE-AR01](reviews/VE-AR01.md) records all eight owner-accepted design subdecisions. Its C++20 choice, execution domain separation and reuse-first principle supersede corresponding earlier recommendations. Parent ADRs remain proposed until full joint review and closure gate.

[VE-AR02](reviews/VE-AR02.md) records nine owner-accepted design subdecisions including no purchased software, mandatory external license review and practically excluding cyclic RT solving/iteration. Parent ADRs remain proposed.

[VE-AR03](reviews/VE-AR03.md) records twelve owner-accepted design subdecisions, including build-time RT timing/placement analysis and semantic compact data types. Parent ADRs remain proposed.

[VE-AR04](reviews/VE-AR04.md) records 11 owner-accepted subdecisions and D11 pending, including measurement quality, alternative estimates, error propagation and sensitivity-derived precision requirements. Parent ADRs remain proposed.

AR04-D11 owner requires multiple calibration datasets per ECU project and sparse subset import. See [refinement](reviews/VE-AR04.md); contract remains proposed, no new authority or implementation.

AR04 D11 accepted; [AR05](reviews/VE-AR05.md) all twelve accepted including naming, scripting/live applicability and MDF4-first. Parent ADRs remain proposed.

[VE-AR06](reviews/VE-AR06.md) all thirteen accepted, and AR05 naming vocabulary confirmed. HiL recommended, no universal mandatory customer gate; mandatory hard-RT admission retained; standalone engineering endpoints. Parent ADRs remain proposed.
