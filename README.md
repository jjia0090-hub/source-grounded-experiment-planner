# Source-grounded experiment planner Skill

A text-only, offline-capable Skill for generating and revising experimental plans under actual source, finite-domain, resource, price and booking constraints. It is designed for the Harbor `generate_and_revise_plan` runtime contract.

## What it adds

- Runtime discovery of the current `output_contract`, with an early honest `result.json` checkpoint and recursive nested-field support.
- Atomic evidence records with actual file hashes and page/section locators.
- Explicit finite-domain membership, exact decimal arithmetic, prospective budget checks, and real three-version diffs with object-valued changes and replay.
- Per-unit start/stop/read timing, completion deadlines, stagger pacing, dependencies and shared-resource capacity replay.
- Immutable as-of snapshots, separate retrospective annotations, measured compact deltas and actual tool lineage.
- Separate artifact validity, candidate feasibility, inference readiness and release readiness.
- Contract-preserving degradation for missing materials, infeasibility, uncertainty and execution failure.

The Skill does not contain official cases, whiteboards, prepared formal answers, benchmark scores or scientific measurements.

## Files

- `SKILL.md`: Agent operating procedure.
- `plan_workbench.py`: standard-library-first contract, arithmetic, lineage, delta and snapshot helper; optional installed `jsonschema` backend.
- `timing_workbench.py`: standard-library per-unit timing/deadline/capacity replay.
- `references/checks.md`: semantic sidecar schema and schema-backend limits.
- `references/timing.md`: timing witness sidecar and status semantics.
- `references/design.md`: hypotheses, unit hierarchy, controls and inference-impact review.
- `references/quality.md`: 16 internal quality gates derived from the public statement.
- `references/methods.md`: implementation-linked method rationale.
- `example/`: synthetic interface example only.
- `SUBMISSION.md`: task, work and verified development effects.

## Development evidence

The curated [`development/`](development/) directory contains the final verification report, release manifest, 60 mechanism/mutation experiment summaries, independent black-box review, and the 50-source targeted research record. The reported 299/300 behavior result is limited to three author-designed synthetic cases and independent fixed oracles; it is not an official score or a prediction of unseen-case performance.

## Dependencies and installation

Python 3.10+ is required; no pip packages or network access are needed by the workbenches. If `jsonschema` is already installed, `--schema-backend auto` uses its Draft 2020-12 validator and records the version; otherwise the declared stdlib subset is used and unsupported features fail explicitly. No package is installed implicitly. `pdftotext`/`pdftoppm` and OCR/renderers are optional runtime tools and must be taken from `environment/resources.yaml` when used. No installation step is needed beyond copying the text files into the Skill directory. The official evaluator location is `/skills/weekly-skill`.

## Input

At runtime:

- `/input/case.json`: original `case_id`, current `output_contract`, task-specific candidates/domains/resource relations;
- `/input/task.md`: current task requirements;
- actual supplied papers/materials/artifacts;
- `environment/resources.yaml` when available.

The helper requires `case_id` and `output_contract`. It recognizes JSON Schema objects, declarative `fields` lists, simple field mappings, and lists of field specifications. Unsupported or ambiguous contract features must be reviewed manually and recorded, not silently replaced by a template.

## Output

- `/app/output/result.json`: all original contract fields, original `case_id`, actual status, sources, uncertainty and change records in their declared locations;
- other case-required actual artifacts and previews;
- `/app/work/input_manifest.json`, requirement/evidence records, immutable candidate snapshots, semantic checks, diffs and validation report as internal review evidence.

## Minimal synthetic invocation

From the installed Skill directory:

```bash
mkdir -p /tmp/plan-example/work /tmp/plan-example/output
python plan_workbench.py init \
  --case example/case.json --task example/task.md \
  --work /tmp/plan-example/work --output /tmp/plan-example/output/result.json

# The checked-in illustrative output is explicitly an example, not a formal result.
python plan_workbench.py validate \
  --case example/case.json --result example/result.example.json \
  --checks example/checks.json --report /tmp/plan-example/work/validation.json
```

Expected synthetic example result: the command exits `0` and writes a passed validation report. This demonstrates interface and arithmetic only; it is not scientific, safety, ethics or official benchmark validation.

For a real case, replace the example result with actual generated content and derive a new `checks.json` from the current case. Do not reuse the example's numbers or relations.

`init` is a recovery scaffold, not a validation pass: required non-nullable numeric/object placeholders remain `null` until real case values are supplied. It never invents neutral numeric parameters merely to satisfy a schema. Repeated initialization preserves the prior input inventory and recomputes those files' hashes; use `--rescan-inputs` only in a clean input root when new source materials must be discovered.

## Self-check and failure interpretation

Run `python plan_workbench.py --version` and the synthetic invocation. During a case, inspect `/app/work/validation.json`: `passed` means all executed mechanical checks passed, not that the experiment is safe or causally valid. `failed` includes per-check IDs/paths; correct the content or preserve an honest partial status. `execution_failure` identifies unreadable input or tool failure separately.

## Maintenance and limits

Version the Skill and helper together. After modifying the helper, rerun contract, mutation, boundary and independent held-out tests with identical metrics. Do not tune against official hidden cases or whiteboards. Mechanical checks cannot prove source entailment, causal adequacy, sample-size sufficiency, compatibility, actual resource availability, safety, ethics or future experimental performance.
