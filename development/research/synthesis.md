# Second-generation targeted research synthesis

## Scope and evidence accounting

Four workstreams yielded **50 deduplicated targeted sources**: P01 scheduling/timing (12), P02 schema/delta/provenance (14), P03 experimental design/revision (14), and P04 Bohr/runtime/open-source workflows (10). Records, exact retrieved excerpts, access scopes, limitations, queries and failures are preserved in `P01`–`P04` JSON/Markdown and their `run_record.jsonl` files.

The evidence is heterogeneous. P03 contains eight full papers, four abstract-only papers, one full official guideline and one official-snippets-only guideline. P04 contains nine locally inspected full-text documents/implementations and one official-spec search excerpt. P01/P02 are primarily structured abstracts or official indexed excerpts. No abstract-only source is treated as full-text support.

## Implemented conclusions

1. **Timing is a per-unit witness, not a booking label.** For each declared experimental unit, replay start/stop/read operations, duration bounds, dependencies, completion deadline and slack. Include last stop/read in full makespan. Check resource demand by an event sweep and keep feasible/conditional/infeasible/unknown distinct. P01-S01–S12; implemented in `timing_workbench.py` and `references/timing.md`.

2. **A feasible schedule is not an optimum or an execution reservation.** Earliest-deadline ordering is only a deterministic candidate seed. Proposed throughput/read allowances require conditional or unknown status. Occupied-duration sum, per-unit duration and elapsed makespan are separate metrics. P01-S02–S06 and final behavior findings N01/N02.

3. **Lineage must preserve object values and historical information boundaries.** Change entries are indexed by JSON Pointer, deep-copied and guarded by before/after values. Sequential deltas replay to exact after values; as-of snapshots and retrospective annotations are separate objects. P02-S01/S02/S08/S09/S13/S14; implemented in `plan_workbench.py`.

4. **Compactness is measured, not assumed.** Full generated deltas stay in work; result change records retain causal decisions and inference impact. Shared evidence is referenced when the contract permits. Deltas can exceed snapshots, and complete per-version timing witnesses can increase result size. P02-S01/S02/S14 and D06/D07.

5. **Schema support must be explicit and fail closed.** The runtime selects an installed Draft 2020-12 `jsonschema` backend or the declared stdlib subset. Unsupported features and unresolved references are errors; format state and backend version are reported. Declarative `name` keeps `/` literal, while explicit `path` retains JSON Pointer semantics. P02-S03–S07 and P04-S09/S10.

6. **Inference structure precedes resource optimization.** Hypotheses link construct, measurand, comparison, direction, falsifier and decision rule. EU/allocation/treatment/observation levels and parent IDs determine N. Controls map to threats and enabled conclusions. Power, precision, resource constraint and absent justification are not interchangeable. P03-S01–S06; implemented in `references/design.md` and quality review.

7. **Revision requires an inference-impact review.** Finite domains and mandatory cells/controls remain hard constraints. Compare aliases, estimands, independent N, precision/power status and conclusion scope alongside cost/time. Resource-only, prospective outcome-adaptive, unplanned outcome-deviation and exploratory revisions are distinct. P03-S07–S14.

8. **Artifact validity, plan feasibility and release readiness are separate gates.** Planning completeness is also distinct from execution readiness. Known blockers belong in canonical checks, not only prose; an infeasible historical plan can remain a valid immutable artifact. P03-C11 and P04-S01–S10.

9. **Runtime adaptability uses checkpoints and real lineage.** Resolve actual Skill/input paths, write an early honest recovery scaffold and populate it into a contract-valid partial, deduplicate source extraction, append actual tool records, reserve final reload time, and never invent native calls or install dependencies implicitly. P04-S01–S08.

## Evidence-to-experiment closure

- D01 object-valued changes: E31–E33 and randomized delta tests.
- D02 completion deadlines: E42–E50 and Case B per-coupon behavior runs.
- D03 staggered timing: E44–E47, E51–E60 and Case C per-well behavior runs.
- D04 historical leakage: E33/E41 plus scoped textual review; final review still found future numeric text, leading to stronger documentation rather than a claim of complete automation.
- D05 gate conflation: three-gate behavior artifacts and E55/E56 planning/execution status tests.
- D06/D07 size: exact delta replay and measured final result sizes; C remains relatively large.
- D08 schema silent pass: E34–E38 and stdlib-only validation of all three final behavior cases.
- D09 recursive scaffold: core tests plus E39 literal slash regression.
- N01/N02 aggregate duration and throughput assumptions: E51/E52/E57–E60 and explicit required-throughput guidance.

## Bounded conclusion

The targeted literature and open-source review supports the implemented validation and review mechanisms. It does not establish scientific validity for an unseen assay, actual equipment capability, regulatory compliance, schedule optimality, official rubric coverage or official score improvement. The observed 299/300 result is limited to three author-designed synthetic behavior cases and their independent fixed oracles.
