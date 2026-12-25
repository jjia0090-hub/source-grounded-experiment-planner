# Case-derived semantic checks

`plan_workbench.py validate` always checks strict JSON, exact `case_id` value/type, and the discovered output contract. `--checks` adds explicit relations transcribed from the **current case**. The sidecar is a validation adapter, not an output field and not permission to invent relationships.

## File and invocation

The sidecar must be UTF-8 JSON with `schema_version: "plan-checks/v1"`. JSON Pointers use `/` and RFC 6901 escaping (`~0` for `~`, `~1` for `/`). Array indices are zero-based.

```bash
python /skills/weekly-skill/plan_workbench.py validate \
  --case /input/case.json \
  --result /app/output/result.json \
  --checks /app/work/checks.json \
  --report /app/work/validation.json
```

Exit codes: `0` all executed checks passed; `2` a validation error report was written; `1` an outer execution failure occurred. The tool catches ordinary malformed-input/check failures and writes a failed report where possible. A partial result can be valuable while its validation status remains failed.

## Schema backends and strict parsing

`--schema-backend auto` selects an already installed `jsonschema` Draft 2020-12 backend or the declared standard-library subset. Use `stdlib` or `jsonschema` to require a specific backend; requesting an unavailable `jsonschema` installation is an error, never an implicit installation or silent pass. Reports record backend/version, structured instance/schema pointers, error categories, truncation and format-assertion state.

The stdlib backend covers required/types/properties, numeric bounds/`multipleOf`, string length/pattern, arrays/prefixItems/uniqueItems, object counts/additional properties, enum/const, common combinators/conditionals and local references. It is not full Draft 2020-12 conformance. Unsupported assertions, dialects, dynamic/external references and unavailable required vocabularies fail explicitly. Unknown `x-*` annotations are not treated as assertions. Format remains annotation-only unless explicitly requested and supported.

Strict parsing rejects duplicate object keys, `NaN`, `Infinity` and numeric overflow to non-finite values. Contract/schema errors, instance errors, unsupported features and execution failures are distinct categories.

## Minimal shape

```json
{
  "schema_version": "plan-checks/v1",
  "domains": [],
  "calculations": [],
  "comparisons": [],
  "unit_conversions": [],
  "versions": null,
  "schedules": [],
  "evidence": [],
  "nonempty_pointers": [],
  "forbidden_claims": [],
  "status_pointer": "/status",
  "success_values": ["complete"]
}
```

Only configure relations justified by the case. An empty semantic sidecar produces a warning; schema validity alone is not scientific validation.

## Finite domains

```json
{
  "id": "v2-temperature-domain",
  "result_pointer": "/plans/1/temperature",
  "allowed_values": [20, 25, 30]
}
```

Numeric membership uses exact decimal equality, not binary floats. Strings remain categorical and type-sensitive. Allowed tuples are arrays:

```json
{"id": "combo", "result_pointer": "/plans/0/setting", "allowed_values": [[20, "A"], [25, "B"]]}
```

For `{value, unit}` objects, unit conversion occurs only when explicitly declared:

```json
{
  "unit_conversions": [{"from": "uL", "to": "mL", "factor": "0.001"}],
  "domains": [{
    "id": "volume", "result_pointer": "/plans/0/volume",
    "allowed_values": [{"value": 1, "unit": "mL"}, {"value": 2, "unit": "mL"}]
  }]
}
```

Do not infer conversion factors from parameter names. Conditional domains must first be resolved from explicit case conditions; an empty feasible domain is an infeasibility result.

## Arithmetic ledger

An expression is one of:

- `{"pointer": "/plans/0/replicates"}` — read a final serialized operand;
- `{"value": "2.50"}` — a case-supplied literal, preferably a string to preserve decimal intent;
- an operation object with `operation` and `operands`.

Supported operations: `add`/`sum`, `subtract`, `multiply`/`product`, `divide`, `ceil_div`, `ceil`, `floor`, `min`, `max`, and `round`. Rounding modes are `half_up`, `ceiling`, and `floor`; `quantum` defaults to `1`.

```json
{
  "id": "v2-total-cost",
  "operation": "add",
  "operands": [
    {"value": "12.00"},
    {"operation": "multiply", "operands": [
      {"pointer": "/plans/1/replicates"}, {"value": "2.50"}
    ]}
  ],
  "expected_pointer": "/plans/1/total_cost_cny",
  "tolerance": "0"
}
```

Use `expected` for a literal expected result or `expected_pointer` for the stored result. Default tolerance is exact zero; use a nonzero tolerance only when the case states it. `ceil_div` is suitable for pack counts only when that procurement rule is explicit. Show the same formula and operands in the required human-readable artifact.

## Hard comparisons

```json
{
  "id": "v2-budget",
  "left": {"pointer": "/plans/1/total_cost_cny"},
  "operator": "<=",
  "right": {"value": "20.00"}
}
```

Operators: `<`, `<=`, `>`, `>=`, `==`, `!=`. Comparisons use `Decimal`. Encode only case-stated hard/soft relationships; a soft preference must not be converted into a hard failure.

## Version lineage and real diffs

```json
{
  "versions": {
    "id": "candidate-lineage",
    "collection_pointer": "/plans",
    "expected_count": 3,
    "id_key": "version",
    "parent_key": "parent",
    "change_records_pointer": "/change_records",
    "version_key": "version",
    "changes_key": "changes"
  }
}
```

The check requires exact cardinality, present/unique IDs, valid acyclic parents, substantive serialized changes, declared paths that really changed, and records for actual plan changes. `allow_identical: true` disables only the substantive-change rejection when the case explicitly permits identical candidates.

Changes may be strings or contract-rich objects. Object entries preserve `downstream_effect` and verify `before` against the parent and `after` against the child:

```json
{
  "version": "v2",
  "changes": [{
    "path": "/parameters/temperature_c",
    "before": 20,
    "after": 25,
    "downstream_effect": ["recompute duration", "review inference scope"]
  }]
}
```

Paths are JSON Pointers; objects are indexed by path, never hashed. Optional `history_policy` can enable lexical future-reference checks with an explicit `as_of_key`; this is a guard, not general temporal reasoning. Retrospective annotations belong outside immutable historical snapshots.

`diff` independently emits leaf-level add/remove/replace values, measured sizes and replay evidence:

```bash
python /skills/weekly-skill/plan_workbench.py diff \
  --before /app/work/plan_v1.json --after /app/work/plan_v2.json \
  --report /app/work/diff_v1_v2.json
```

`replay` applies operations sequentially to a deep copy, rejects stale/missing before values and verifies exact after equality/hash. Array deltas are positional and not guaranteed minimal; root removal is unsupported. Compare `delta_bytes` with snapshot bytes rather than assuming compactness.

Use `snapshot` to freeze exact bytes with SHA-256, parent, `as_of` and `wasRevisionOf` lineage. Use `annotate` for later retrospective notes about a trusted snapshot digest; annotations do not rewrite history. Hashes provide tamper evidence, not immutable storage, signatures or scientific/release validity.

## Booking intervals and dependencies

```json
{
  "schedules": [{
    "id": "instrument-schedule",
    "collection_pointer": "/bookings",
    "resource_key": "resource",
    "start_key": "start",
    "end_key": "end",
    "allowed_windows": [
      {"resource": "reader", "start": 0, "end": 120}
    ],
    "dependencies": [
      {"before": 0, "after": 1, "relation": "finish_start"}
    ]
  }]
}
```

Times may be numbers in one explicitly stated common unit or consistent ISO-8601 strings. ISO values must have compatible timezone awareness; the tool does not assume a local timezone. Intervals are treated as `[start, end)`, so touching endpoints do not overlap. Same-resource positive-overlap intervals fail. Every booking must fit one declared window for its resource. `finish_start` requires the first booking's end no later than the second's start; `start_start` is also supported. Other temporal relations require explicit manual validation.

The validator does not infer capacity, setup/cleanup, time zones, or whether a wait occupies a resource. Encode only supplied relations and record unmodeled constraints.

## Evidence resolution

```json
{
  "evidence": [{
    "id": "paper-method-temperature",
    "source_path": "/input/actual.pdf",
    "sha256": "SHA256_FROM_INPUT_MANIFEST",
    "text_path": "/app/work/actual.txt",
    "page": 4,
    "excerpt": "short supporting excerpt"
  }]
}
```

The source must exist, its hash must match when supplied, and whitespace-normalized excerpt text must occur at the declared extraction/page. Form-feed page separators from `pdftotext` define page indexing. This checks resolution, not whether the excerpt entails the generated claim; claim-level scientific review remains mandatory.

## Required content, language, and status

- `nonempty_pointers`: rejects `null`, empty string/array/object at each pointer.
- `forbidden_claims`: each item has `id`, `pointer`, regex `patterns`, and optional `unless_patterns`. Use for precise case-specific unsupported claims such as actual purchase, booking, approval, or measured outcomes. Scope separate checks to historical candidate pointers for future-only limits/ranges/resource choices. Broad patterns can false-positive; inspect every match.
- `status_pointer` and `success_values`: if any earlier error exists, a success value adds `STATUS_OVERCLAIM`.
- Encode known blockers in canonical checks: indispensable unknown ranges/facts belong in `nonempty_pointers`; schema `const` or another declared relation should constrain required partial/false status where the contract supports it. Test that flipping status to success while retaining the missing fact fails. Prose-only blockers are not mechanical release gates.

Do not use a language scan as a substitute for factual provenance. A sentence can avoid forbidden words and still be unsupported.

## Independent scientific review

The script cannot prove causal adequacy, correct control choice, sample-size justification, instrument/reagent compatibility, source entailment, safety, ethics, or actual availability. Complete [quality.md](quality.md) manually/model-assistedly and report those limits separately from mechanical pass/fail.
