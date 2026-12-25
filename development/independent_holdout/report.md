# Independent black-box holdout v2.1 — experiment planner

**Date:** 2026-12-24 UTC  
**Skill/workbenches observed:** `2.1.0`  
**Result:** **10/10 cases passed; 19/19 CLI invocations matched their exit-code and report-semantic expectations.**  
**Defects:** three minor ancillary issues (checkpoint wording/behavior, a diagnostic count, and repeated-`init` manifest provenance). No failure was found in the requested validation, replay, deadline, capacity, conditional-status, or aggregate-metric semantics.

## Scope and independence

This was a synthetic, offline, black-box holdout. Inputs were newly designed small UTF-8 documents with Chinese, Greek, slash, and tilde characters. Only `SKILL.md`, `README.md`, `references/*.md`, and CLI `--help`/`--version` were used to derive the interface and expectations. The workbench source files, existing experiments, oracles, baseline/candidate/final runs, official cases, and formal submission materials were not read or used. The Skill was not modified, no network was used, and no formal submission was made.

All calls were real subprocess CLI executions. A case passed only when every invocation had the expected exit code and, where a report was requested, the expected report status, required finding/warning codes, and selected numeric metrics. Thus an expected rejection is a passing negative control, not a false claim that the rejected artifact was valid. Commands, stdout/stderr, expected/actual exits, report hashes, and artifact hashes are retained in `summary.json` and `logs/`.

The `auto` schema backend selected the already installed `jsonschema` 4.25.1 `Draft202012Validator`. This holdout does not claim coverage of the stdlib backend or of unexercised schema features.

## Case matrix

| Case | Purpose and controls | Expected exit(s) | Actual outcome |
|---|---|---:|---|
| **H01 — runtime `init`/`validate`, Unicode and slash keys** | Ran `init`; validated its unresolved scaffold as a negative checkpoint control; validated a populated result using `/参数/温度~1设定` and `/参数/斜率~0值`; deliberately reran `init` to inspect provenance. | `0, 2, 0, 0` | All matched. Populated validation was `passed` with zero errors and executed both escaped pointers. The scaffold had `status: null` and failed validation; see D01. Rerun exited 0 but contaminated the manifest; see D03. |
| **H02 — explicit JSON Pointer escaping, negative** | Used the literal key `温度/设定` but deliberately supplied the unescaped pointer `/参数/温度/设定`. | `2` | `failed`; `EMPTY_REQUIRED` and consequent `STATUS_OVERCLAIM` were reported. This distinguishes a literal slash inside a key from RFC 6901 path separation. |
| **H03 — strict schema failures, negative** | Numeric `case_id` was changed to a string; an additional Unicode property was added; integer/`minLength`/`const` constraints were violated while status claimed `complete`. | `2` | `failed`; `CASE_ID`, five `SCHEMA_VALIDATION` findings, `EMPTY_REQUIRED`, and `STATUS_OVERCLAIM` were reported. Additional-property, identity type/value, type, length, and const failures were all visible. See D02 for the inaccurate count in the status message. |
| **H04 — object-valued versions, positive** | Three real plans used object changes with `path`, `before`, `after`, and `downstream_effect`; paths addressed `/参数/温度~1设定`. | `0` | `passed`; zero errors. Cardinality, parent chain, substantive changes, and object-valued before/after values were accepted. |
| **H05 — object-valued version mutation, negative** | Same valid shape, but the v3 change declared `before: 99` although v2 contained `25`. | `2` | `failed`; `CHANGE_BEFORE_MISMATCH` and `STATUS_OVERCLAIM` were reported. |
| **H06 — delta replay and stale guard** | Diffed Unicode/slash/tilde objects with replace/add/remove and array changes; replayed with an expected-after witness; replayed again from a stale before document. | `0, 0, 2` | Diff emitted six changes (`delta_bytes: 511`, `after_bytes: 157`). Normal replay was `completed`, applied six operations, and verified exact equality/hash. Stale replay was `failed` with `STALE_BEFORE`; no stale output file was created. |
| **H07 — per-unit completion deadline** | A read started at 19 before a deadline of 20 but ended at 21; the repaired control ended exactly at 20. Reaction duration was independently fixed at 10 minutes. | `2, 0` | Late witness was `infeasible` with `DEADLINE_EXCEEDED`, completion 21, deadline 20, slack −1. Endpoint control was `feasible`, confirming that the completion **end** is tested and equality with the deadline is accepted. |
| **H08 — capacity >1 event sweep** | Capacity was two. Positive control had two operations on `[0,10)` and one on `[10,12)`; negative control moved the third start to 9, causing three-way overlap on `[9,10)`. | `0, 2` | Positive was `feasible`, maximum demand 2, confirming half-open endpoint handling. Negative was `infeasible` with `RESOURCE_OVERCAPACITY`, maximum demand 3, and the exact violating interval. |
| **H09 — proposed-throughput conditional status** | Required reader throughput but omitted its value under `missing_policy.throughput=conditionally_feasible`. One result honestly used `conditional`; the mutation claimed `complete`. | `0, 2` | Honest result was `conditionally_feasible` with exit 0 and `MISSING_THROUGHPUT` warning/effect. The mutation was `infeasible` with `STATUS_OVERCLAIM`; the missing-throughput warning remained visible. |
| **H10 — occupied-sum versus makespan** | Two concurrent five-minute reads on a capacity-two resource. Expected `makespan=5`, `operation_duration_sum=10`, and `operation_count=2`; negative control declared the occupied sum as 5. | `0, 2` | Correct metrics were `feasible` with exactly 5/10/2. Wrong-sum control was `infeasible` with `METRIC_MISMATCH` and `STATUS_OVERCLAIM`, while the report still showed the true sum 10 and makespan 5. |

## Defects and documentation observations

### D01 — minor: “early partial result” is actually an invalid null-status scaffold

`plan_workbench.py init --help` describes writing an “early partial result,” and the README similarly describes an early honest checkpoint. In H01 the schema explicitly allowed `partial` and `complete`, but `scaffold.json` contained:

```json
{"case_id":"独立-α/01","status":null,"参数":{"温度/设定":null,"斜率~值":null}}
```

Validating those exact emitted bytes exited 2. `scaffold_validation.json` reports the `status` enum/type failures, null parameter type failures, and an `INPUT_ERROR` when the semantic comparison encounters `None`. The Skill does separately warn that scaffold values are unresolved placeholders and instructs the agent to populate partial-status fields, so this is not a claim that recovery is impossible. The minor mismatch is between “early partial result” terminology and the actual invalid/null checkpoint. Either emitting `partial` when the contract permits it or consistently calling the artifact an “unresolved, not-yet-valid scaffold” would remove the ambiguity.

**Evidence:** `cases/H01_init_validate_unicode_positive/scaffold.json` and `scaffold_validation.json`.

### D02 — minor implementation diagnostic: `STATUS_OVERCLAIM` undercounts errors

H03's report has `error_count_total: 8`, with seven errors already present before the final status error, yet its final message says:

> `status 'complete' conflicts with 1 unresolved validation error(s)`

The rejection and exit code are correct, but the diagnostic count is misleading in a multi-error artifact. The message should use the actual unresolved-error count or omit the number.

**Evidence:** `cases/H03_strict_schema_negative/validation.json`.

### D03 — minor implementation/provenance issue: repeated `init` inventories outputs and its own stale bytes

The fresh H01 manifest had four `input_files` entries (case, checks, prepared result, task). After validation and a second real `init` in the same work/output location, the manifest had ten entries, adding the scaffold, two validation reports, the fresh manifest copy, the work scaffold, and the prior `input_manifest.json` itself. The self-entry retained the old 1,748-byte manifest hash `abfe553c…`; the newly written manifest's actual SHA-256 was `8ab826f7…`, so the self-entry does not authenticate the file containing it.

This does not alter the H01 validation verdict, but it makes repeated-run provenance noisy and self-inconsistent. `init` should exclude its own manifest and generated work/output/report files from `input_files`, or explicitly define a separate generated-artifact inventory without a self-hash.

**Evidence:** `cases/H01_init_validate_unicode_positive/work/input_manifest.fresh.json`, `input_manifest.rerun.json`, and `summary.json` → `defect_observations`.

## Retained artifacts

- `summary.json`: machine-readable pass counts, coverage map, defects, observations, every command and expected/actual exit, semantic assertions, report statuses/codes/metrics, stdout/stderr, and SHA-256 artifact inventory.
- `cases/H01_…` through `cases/H10_…`: all novel inputs, results, sidecars, deltas, replay outputs, scaffolds, manifests, and validator reports.
- `logs/`: 19 individual command logs with expected and actual exit codes and captured streams.
- `run_holdout.py`: reproducibility helper that generates only these synthetic cases and invokes the documented CLIs; it is not a Skill modification or formal submission.

The evidence supports the narrow mechanical behaviors tested here. It does not establish scientific adequacy, safety, source entailment, full JSON Schema conformance, performance on official cases, or correctness of unexercised interface paths.
