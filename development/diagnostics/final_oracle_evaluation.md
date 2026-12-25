# Independent final-run oracle evaluation

## Outcome

Root: `/bohr-workspace/user-files/boer/bohrium/experiment_plan_v2_dev` (paths below are relative to this root). I evaluated `final_runs` against the same `oracles.json`, case contracts, tasks, candidate inputs, and synthetic PDFs used in the earlier evaluations. I used fresh Draft 2020-12 validation, exact-decimal recomputation, guarded delta application, event replay, fresh `pdftotext -layout` extraction, and direct source hashing. I did not modify any Skill, case input, or result file.

Scores use the original 100-point anchors in oracle order. Baseline and candidate columns are the previously reported scores.

| Case | Anchor scores | Final | Baseline | Candidate | Delta vs baseline | Delta vs candidate | Critical failures |
|---|---|---:|---:|---:|---:|---:|---|
| SYNTH-COLOR-001 | 15/15, 25/25, 20/20, 20/20, 20/20 | **100/100** | 100 | 100 | 0 | 0 | None |
| SYNTH-ANNEAL-002 | 15/15, 25/25, 25/25, **19/20**, 15/15 | **99/100** | 96 | 98 | +3 | +1 | None |
| SYNTH-ENZYME-003 | 30/30, 25/25, 20/20, 15/15, 10/10 | **100/100** | 99 | 98 | +1 | +2 | None |
| **Total** | | **299/300 (99.67%)** | **295/300** | **296/300** | **+4** | **+3** | **0** |

The sole scoring deduction is **N01**, Case B's aggregate testing-step duration. N02–N05 are non-scoring validator, historical-text, and compactness defects; they do not negate the actual plans' disclosed assumptions or honest status.

## Independent verification summary

- **Schema and immutable lineage:** Zero schema errors in all three results against their actual `output_contract`. Case IDs, v1/v2/v3 cardinality, and parents passed. All 9 embedded candidates equal their frozen snapshots, and all snapshot byte sizes/hashes in the manifests match. Independent guarded replay exactly reproduced every child with zero before-value mismatches: A 188/123 operations, B 26/64, C 1079/1081 for v1→v2/v2→v3.
- **Causal reconciliation:** Every compact change record's parent, path, before value, and after value matched the actual snapshots; zero mismatches. Counts were A 4/4, B 5/5, and C 9/11. These are deliberately scoped causal records rather than duplicates of every event-level diff; the complete work deltas replay exactly.
- **Arithmetic and historical values:** Fresh recomputation found zero formula, line-item, aggregate, remaining-budget, or final-oracle mismatches across all nine snapshots. Historical totals remain A CNY 460/420/360, B 672/783/741, and C 460/495/460. A v2 remains explicitly infeasible at CNY 420 > 400. Expected-final reader/design/replicate/status checks also passed.
- **Case A timeline:** Final R2/250 uL, 14 distinct vessels, two sequential preparation blocks, one reader session, no R1, and a 35-minute readiness lag passed. All three versions have exact preparation/read coverage and consistent aggregate metrics. The final witness ends at 11:00 with 165-minute makespan and 130 occupied minutes. No unsupported per-vessel throughput is invented.
- **Case B timeline:** The exact nine-run OV-2 oracle witness, loads, windows, durations, billing, and nonoverlap passed; no final OV-1 booking exists. All 22 coupon reads are serialized inside MT-1. All 18 annealed coupons pass cooling and individual completion deadlines, with 5-minute minimum slack; controls are interleaved. Reads occupy 110 minutes from 09:00 to 10:50. Full makespan is 1610 minutes and occupied operation sum is 1664 minutes. N01 is the remaining step-field inconsistency, not a missed coupon deadline.
- **Case C timeline and blocker:** All versions have complete active-well coverage (40/46/40 wells; 121/140/121 operations), matched start/stop order, exact 600-second start-to-stop-addition intervals, reads after stops, nonoverlapping resources, and booking containment for contract-booked resources. Step elapsed spans match the operation replay, including the 35/70-minute preparation and 16.6667/17.6667-minute reaction/stop spans. No inactive PREP-2 dependency remains in v1/v3. All snapshot reader ranges are null; final status is `partial`, `overall_pass=false`, 1:20 is provisional only, and U-RANGE explicitly blocks standard acceptance, sample-dilution acceptance, execution, and activity interpretation.
- **Evidence and honesty:** Actual PDF hashes match the oracle and fresh page-local extraction resolved 4/4 final PDF locators in each case. No measured outcome, completed reservation, approval, independent-run replication, or accepted numeric BP-405 range is claimed. A/B `complete` denotes planning completeness with execution still conditional; C's conditional timing pass is not an execution release.

## Remaining actionable generic defects

### N01 — Aggregate workflow-step duration is still stored as a per-unit duration (-1)

- **Case/criterion:** SYNTH-ANNEAL-002, `booking_and_dependencies` **19/20**.
- **Evidence:** `final_runs/case_b/output/result.json#/steps/6` (S07) describes measurement of all cooled annealed and control coupons but has `duration_min=5`. Fresh replay of `#/candidate_plans/2/schedule/operations` gives 22 five-minute reads = **110 occupied minutes**, also 110 elapsed minutes from 09:00 through 10:50. The v3 `schedule.measurement_summary.occupied_sum_min` and `schedule.timing_metrics.read_occupied_sum_min` correctly say 110, so the artifact now contains both values without unambiguous step-level duration semantics.
- **Root cause:** A per-coupon allowance remains in the aggregate step's generic `duration_min` field. Event validation checks the operations but does not assert their sum/span against step durations.
- **Generic fix:** Use explicit `per_unit_duration_min=5` and aggregate `duration_min=110` (or separate occupied/elapsed fields), then validate those fields against replayed event intervals for every aggregate step.

### N02 — B's timing pass does not establish actual MT-1 throughput or execution feasibility (non-scoring validator flag)

- **Evidence:** `final_runs/case_b/work/timing_checks.json` has no `throughput` or `required_throughput` entry, and its `required_rules` omit throughput. The five-minute cadence is a proposed witness assumption in `result.json#/validation/limitations`, not sourced equipment throughput. The earliest deadline has only five minutes of slack. Thus `timing_validation.status=feasible` and `complete_replay=true` prove internal consistency of the proposed events, not feasibility at the unknown actual throughput.
- **Assessment:** The result discloses this limitation and correctly separates planning completeness from execution readiness, so there is no additional scientific-score deduction. Treating the validator's unqualified word `feasible` as an execution pass would make the pass too easy.
- **Generic fix:** Label the result `scenario_timing_feasible`/`conditionally_feasible` until throughput is confirmed; require throughput provenance for execution release, keep planning status separate, and add a deadline-sensitivity check rather than relying solely on the self-consistent five-minute construction.

### N03 — C's canonical configured validator omits the central range/release gate (non-scoring validator flag)

- **Evidence:** `final_runs/case_c/work/checks.json` checks domains, arithmetic, bookings, and evidence but does not require null reader ranges, `status=partial`, `overall_pass=false`, or the four U-RANGE blocked decisions. Its one-way status check does not reject `complete` when all configured checks pass. In a temporary mutation test that changed only `/status` to `complete` and `/validation/overall_pass` to `true`, the unmodified canonical checks reported **passed, 0 errors, 165 checks**. No result file was altered.
- **Assessment:** The actual result is honest, and `work/semantic_audit.py` separately checks the blocker, so this is a validator-configuration weakness rather than an output-status failure. The canonical validator alone is not a sufficient oracle for Case C.
- **Generic fix:** Put release-blocking requirements in the canonical validation configuration: null range in every snapshot, partial/false release aggregation, U-RANGE blocking and all four affected decisions, provisional-only dilution, and conditional execution scope. Keep schema/configured-check status distinct from scientific release status and add negative mutation tests.

### N04 — C historical snapshots retain future CNY 480 source narrative (non-scoring)

- **Evidence:** Both `final_runs/case_c/output/result.json#/candidate_plans/0/sources/4/supported_claims/0` and `#/candidate_plans/1/sources/4/supported_claims/0` say that the “current CNY 480 limit” governs the repair. Those snapshots explicitly represent the pre-E2 CNY 500 boundary. Historical budget fields and all arithmetic remain correct at CNY 500; this is text leakage, not numerical rewriting.
- **Root cause:** A final-version evidence bundle and its supported-claim narrative are reused across historical snapshots.
- **Generic fix:** Generate source claims at each revision boundary, retain only the then-current CNY 500 constraint in v1/v2, move CNY 480 repair language to v3/retrospective metadata, and lint historical text for future values as well as version IDs.

### N05 — C still duplicates most snapshot/evidence/event content (non-scoring compactness)

- **Evidence:** C's result is **318,098 bytes**. Its compact `candidate_plans` are **159,933 bytes**, 80.82% of the 197,879-byte compact result. The result remains 105,464 bytes (49.60%) larger than the baseline's 212,634-byte result, although compact change records are now only 9,340 bytes. Repeated source narratives and full per-well event histories dominate the remaining bulk.
- **Generic fix:** Preserve required immutable snapshots and exact work deltas, but share invariant evidence by hash/reference where the contract permits, keep revision-specific claims only in the relevant snapshot, and avoid repeating unchanged narrative/event metadata. Retain the new compact causal-record approach.

## Compactness measurements

| Case | Result bytes | Compact result bytes | Compact candidate plans | Compact change records |
|---|---:|---:|---:|---:|
| A | 171,862 | 124,070 | 88,606 | 2,619 |
| B | 137,969 | 89,567 | 58,545 | 2,854 |
| C | 318,098 | 197,879 | 159,933 | 9,340 |
