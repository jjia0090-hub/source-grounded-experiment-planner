# Inference-centered design and revision

This reference converts research intent into reviewable design objects. Populate only fields permitted by the current contract; the names below are conceptual roles, not mandatory extra JSON keys.

## 1. Design-intent chain

For every hypothesis, record:

- construct and scientific scope;
- observable measurand, instrument/method, unit/scale and time point;
- primary comparison, allocation/treatment level and expected direction;
- observable falsifier and pre-specified decision criterion;
- evidence/source or `proposed` label and applicability limit.

Reject or mark unresolved an objective with no observable endpoint or comparison. A statistically significant result alone does not validate a construct.

## 2. Unit hierarchy and replication

Distinguish:

| Role | Question to answer |
|---|---|
| Biological/inferential unit | What independently contributes to the target population? |
| Allocation unit | What is independently randomized/assigned? |
| Treatment unit | To what is the condition independently applied? |
| Observational unit | What is measured, possibly repeatedly? |
| Batch/block/run | What shared process induces correlation or confounding? |

Use stable parent-child IDs and record allocation/treatment/measurement levels. N is determined at the justified experimental-unit level. Two coupons in one run are not independent run replicates; repeated wells within a lot do not create more lots. If cell and run each occur once, disclose cell–run aliasing.

Sample-size rationale must identify its type: resource constraint, power, precision/AIPE, near-census, heuristic or explicitly absent. Record EU N, effect/variance basis, model, alpha/power or interval target, attrition and resource cap only when supplied. Otherwise use `not_evaluated` and state what is required.

## 3. Control–threat matrix

Each control needs:

`control ID -> contrast -> excluded threat -> comparability requirement -> linked variables -> acceptance/basis -> failure action -> enabled conclusion`.

Mandatory controls and cells cannot be removed merely to meet budget. If the case permits a reduced design, compare estimands, interactions, aliases, independent N and information loss before choosing it. A lower run count is not automatically a better experiment.

Record causal roles and do-not-adjust candidates where relevant. Available covariates are not automatically confounders; mediators/colliders require explicit review.

## 4. Finite-domain selection

For each parameter, preserve original allowed values/tuples, conditional support, selected value, unit, source, design objective and out-of-domain response. Enumerate small domains exactly. Keep hard constraints distinct from soft preferences.

Compare candidates on:

1. required cells/controls and allowed settings;
2. estimand/identifiability/alias structure;
3. EU N, precision/power evaluation status and conclusion scope;
4. measurement/operational burden and failure modes;
5. exact resource, cost and complete timing feasibility.

Do not call a candidate optimal without a defined criterion and evidence. Exact enumeration can establish the best member of a small stated set under that criterion; it does not prove global laboratory optimality.

## 5. Revision and inference impact

Every substantive change record should address:

- parent/as-of boundary and actual before/after values;
- triggering evidence and revision class;
- parameters, quantities, controls, steps, costs and complete timing downstream effects;
- EU N and replicate structure;
- aliases/identifiability, precision/power status and controls/estimands;
- conclusion scope gained/lost and new uncertainty;
- artifact validity, candidate feasibility and release disposition.

Revision classes:

- `resource_only`: price, stock, device, booking or budget information changes; no outcome data are seen.
- `prospective_outcome_adaptive`: outcome-dependent change follows a prespecified rule, access controls, resource cap and valid analysis.
- `unplanned_outcome_deviation`: data-dependent change lacks that prospective structure; do not retain naive confirmatory claims.
- `exploratory`: explicitly hypothesis-generating analysis with limited interpretation.

Resource-only revision does not require clinical alpha-spending, but still requires inference-impact review. A feasible revision can reduce independent replication, alias run with condition or weaken the target population; these effects must be stated rather than hidden by an improved budget total.

## 6. Risks and anomaly decisions

For each material failure mode, specify observable trigger, threshold basis, containment, stop/continue criterion, allowed fallback, required recomputation, inference consequence and responsible confirmation. Separate QC, safety, efficacy/futility and resource stop rules.

Safety, ethics, calibration, equipment compatibility, procurement and bookings remain confirmation items unless actual authoritative evidence is supplied. A conditional plan identifies its assumptions and cannot be represented as unconditional authorization to execute.
