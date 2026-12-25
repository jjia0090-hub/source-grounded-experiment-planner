# Scientific and delivery quality gates

These are 16 internal release gates derived from the public task statement. They are not a reproduction of unpublished evaluator rubrics. Record `pass`, `fail`, or `not_applicable` with a reason and evidence/check ID for every candidate. `not_applicable` requires a case-specific justification, not a skipped heading.

Keep four outcomes distinct: **artifact validation** (serialized bytes and executed relations), **plan feasibility** (each candidate's witness/conflict/unknown), **inference readiness** (EU/N, controls, estimand and scope), and **release readiness** (all required scientific, risk, human and packaging gates). `ready` requires the applicable artifact, selected-plan and release gates; an infeasible historical snapshot can remain a valid artifact. Store this model in `/app/work/three_gate_report.json` when strict output fields do not declare it.

| ID | Gate | Evidence required for a pass |
|---|---|---|
| Q01 | Contract identity | Original `case_id` value/type and every required `output_contract` path survive a final-disk reload; no prohibited extras or non-finite numbers. |
| Q02 | Falsifiable objective | Each hypothesis identifies a comparison, primary endpoint, experimental unit, expected interpretation, and a result that would fail to support it. |
| Q03 | Operational variables | Independent/dependent/confounding/blocking variables have measurement operations, units/scales, time points, and applicable ranges; independent and technical repeats are distinguished. |
| Q04 | Causal controls | Every control is linked to a specific threat, and the comparator can answer the primary question; randomization, allocation, blinding, batch/order effects and exclusions are addressed where applicable. |
| Q05 | Sample and analysis rationale | Sample count and replication level follow supplied power/precision inputs or an explicitly resource-constrained rationale; effect/variance assumptions are sourced or marked unknown; analysis and decision rules are pre-specified. |
| Q06 | Finite parameters | Every selected parameter is an explicit domain member or allowed tuple with unit and source; conditional constraints and out-of-domain handling are stated. |
| Q07 | Executable steps | Each step has input, operation, resource, parameter/unit, duration, dependency, output, QC and acceptance criterion; missing equipment/reagent facts remain confirmation items. |
| Q08 | Source support | Material claims resolve to actual source files and page/section/table locators; context and transfer limits are recorded; abstracts/extraction uncertainty are labeled. |
| Q09 | Quantities and budget | Sample/reagent/pack quantities, fixed/variable costs, subtotal/total, currency and budget comparison are recomputed from final operands with explicit bases and rounding. |
| Q10 | Schedule feasibility | Dependencies, elapsed/hands-on time, waits, parallelism, capacity, exclusive resources and windows have a feasible witness or a concrete conflict; every required unit meets duration and **completion** deadlines, last stop/read and full makespan are checked, and no reservation is claimed. |
| Q11 | Three real versions | Required candidate count, unique acyclic IDs/parents and exact-byte as-of snapshots exist; serialized diffs/object-valued change records match, later annotations do not rewrite history, and each version is independently checked. |
| Q12 | Revision propagation | Every parameter/resource/revision change updates dependent quantities, costs, schedule, controls, risks, interpretation and validation; no stale totals or limits remain. |
| Q13 | Risk and anomaly closure | Material failure modes have observable triggers, containment, stop/continue rules, allowed fallbacks, inference consequences and responsible expert/confirmation items. |
| Q14 | Honest uncertainty | Missing material, inability to judge, infeasibility and execution failure are distinct; every uncertainty identifies its effect, attempted resolution and needed decision; planning completeness is distinguished from conditional execution/release, and no approval or measured outcome is invented. |
| Q15 | Validation integrity | Structural, domain, arithmetic, schedule, lineage, evidence and status checks actually execute; failed required checks block complete status; manual source/causal/safety review is not mislabeled as mechanical proof. |
| Q16 | Artifact consistency | Final JSON and companion artifacts agree on IDs, versions, parameters, totals, schedule, feasibility, status, sources and uncertainty; required editable files and real previews exist; no cache, credential or benchmark-score claim is included. |

## Review order

1. Run Q01 first; an invalid interface prevents reliable scientific review.
2. Review Q02–Q08 against the actual sources before optimizing cost or schedule.
3. Run Q09–Q12 independently on all versions, not only the final one.
4. Complete Q13–Q16 after the last revision. Any failed required gate produces an honest partial/infeasible/failure status under the current contract.

## Common rejection patterns

- A plan repeats “prepare, control, measure, analyze” but lacks experimental unit, operational endpoint, quantities, resource bindings or acceptance criteria.
- A long control list has no mapping from each control to a confounder or failure mode.
- A number lies inside a continuous interval but is absent from the finite allowed set.
- Three candidate labels share the same underlying plan, or v3 changes prose while v2 totals and bookings remain cached.
- A source is real but its locator or context does not support the attached claim.
- Scenario prices become “vendor quotes,” a witness schedule becomes “booked,” or a proposed criterion becomes a “measured response.”
- The validator reports success despite missing evidence, an infeasible candidate, or an unresolved required check.
