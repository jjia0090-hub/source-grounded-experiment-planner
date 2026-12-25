# Experiment-planning Skill v2.1.2 — final development report

## Release object

- Candidate directory: `bohrium/experiment_plan_skill_v2/`
- Candidate archive: `bohrium/experiment_plan_v2_dev/final-candidate-v2.1.2.zip`
- Archive SHA-256: `64c40ef36df8695c91408b060e547f6114916daddf9ff01d44d9716de087f1e4`
- Archive size: 74,017 bytes
- Contents: 16 UTF-8 text files, 247,965 uncompressed bytes; largest file 111,269 bytes
- Public repository: `https://github.com/jjia0090-hub/source-grounded-experiment-planner` (commit `cb05b2d1db0e3c9ffcfd73969ae7fce6cf0b0f25`)
- Helper versions: `plan_workbench.py` 2.1.2; `timing_workbench.py` 2.1.0
- No symlinks, caches, secret-pattern matches, broken relative links, binary documents, or official answers; `GITHUB_URL.txt` contains the anonymously verified public repository URL

The candidate was not formally submitted. The earlier `现在提交` authorization was consumed by attempt 180684; no second authorization has been given.

## Official baseline and interpretation boundary

Attempt 180684 completed with score **67.6667/100**, zero Harbor errors, outcome `partial`. Its submitted archive SHA-256 was `6027b721333a3cb1e6b82391aedbaa79dd5162a97c67a467193eb7a6de9bcb2d`. Detailed official per-case failures were unavailable: viewer access returned HTTP 401 and attempt logs were restricted to challenge owners/collaborators/admins. No official failure distribution is inferred.

All improvements below are development results. They do not predict an official score.

## Implemented second-generation changes

1. Object-valued change records with guarded before/after values, path-indexed normalization, deep copies and acyclic lineage.
2. Exact sequential delta replay, measured compactness, immutable as-of snapshots and separate retrospective annotations.
3. Strict duplicate-key/nonfinite JSON rejection, recursive declarative/JSON Schema scaffolds and explicit stdlib/optional-`jsonschema` backend reporting.
4. Literal `/` in declarative `name`, escaped Pointer handling and explicit `path` semantics; repeated-init inventory stability and complete status-error counts.
5. Per-unit start/stop/read timing, individual completion deadlines, stagger order/pacing, dependency delays, resource-capacity event sweeps, full makespan and occupied-duration sums.
6. Required/forbidden operation IDs and expected aggregate metrics; feasible/conditional/infeasible/unknown states and planning-versus-execution status semantics.
7. Adaptive inference-centered design guidance: construct/measurand/falsifier chains, EU/OU hierarchy, control–threat mapping, finite-domain selection and revision inference impact.
8. Separate artifact validity, candidate feasibility, inference readiness and release readiness, with known blockers assigned to canonical checks.

## Experimental record

### Mechanism and mutation experiments

- E01–E30: final 30/30 expected outcomes; unchanged v1 baseline 15/30 in the second-generation comparison.
- E31–E50: 20/20 expected outcomes.
- E51–E60: 10/10 expected outcomes.
- Total: **60/60 final mechanism/mutation experiments** after documented harness and implementation corrections.
- Core tests: **18/18**, including 150 seeded randomized delta round trips and focused init/status regressions.

Real inputs, outputs, return codes, reports and timings are retained under `bohrium/experiment_plan_dev/experiments/`, `bohrium/experiment_plan_v2_dev/experiments/`, and the experiment summary JSON files.

### Agent behavior on three synthetic research cases

The same cases and independent fixed oracles were used for baseline, intermediate and final runs:

| Case | Baseline | v2.0 candidate | Final v2.1 behavior |
|---|---:|---:|---:|
| Colorimetric | 100 | 100 | 100 |
| Annealing | 96 | 98 | 99 |
| Enzyme | 99 | 98 | 100 |
| **Total** | **295/300** | **296/300** | **299/300** |

Final result sizes: A 171,862 bytes; B 137,969 bytes; C 318,098 bytes. B's prior 539,080-byte duplication was removed. C remains relatively large because complete per-version event witnesses and evidence are retained; compactness is not claimed as solved.

All three final behavior artifacts passed again under `python -S` with the stdlib schema backend, zero errors and zero warnings. This tests operation without site-packages; it does not establish scientific validity.

### Independent black-box holdout

An independent agent used only public documentation and CLI behavior, without reading implementation source or existing experiments. Ten novel cases and 19 real CLI calls matched expected behavior. It identified three init/status/inventory issues; subsequent regressions fixed the diagnostic and inventory defects. Non-nullable placeholders intentionally remain `null` until actual case values are supplied, because automatic zeros would fabricate scientific parameters. This limitation is explicit in the documentation.

## Targeted research

The second-generation review contains **50 deduplicated targeted sources**:

- P01: 12 scheduling/timing sources
- P02: 14 schema/delta/provenance sources
- P03: 14 experimental-design/revision sources
- P04: 10 Bohr/runtime/open-source sources

`research/synthesis.md` maps evidence to implemented mechanisms and experiments. `research/claim_index.json` records claim anchors, verification and limitations. Abstract/search-excerpt evidence is not represented as full-text review.

## Packaging verification

- Archive integrity: `unzip -t` passed.
- CLI trajectory validation: 13/13 events usable.
- CLI dry-run: passed before the text-only `GITHUB_URL.txt` addition; no attempt was created and no upload was performed.
- Dry-run ARM bundle SHA-256: `736ae4970ce6a87216669ae19cf2cc4737fc049bc8607054b19f5b65fc61b680`
- Dry-run ARM bundle size: 624,855 bytes
- After adding the public URL, the candidate archive was rebuilt and `unzip -t` passed again. A further CLI dry-run was unavailable after the runtime removed the CLI; no new dry-run result is claimed.

## Remaining limits

- Official rubrics/cases and detailed attempt-180684 failures remain unavailable.
- The 299/300 behavior score is limited to three author-designed synthetic cases and independent fixed oracles.
- No helper proves causal adequacy, scientific validity, source entailment, actual equipment capability, safety/ethics approval, real reservations or schedule optimality.
- Generic init is a recovery scaffold, not necessarily a schema-valid result until real values replace non-nullable placeholders.
- Deltas are not universally smaller; historical future-value text still requires case-scoped review beyond lexical version-ID checks.
- The public GitHub repository was created with user device authorization; anonymous Git and raw-file access were verified. Repository bonus eligibility remains subject to the official evaluator.
