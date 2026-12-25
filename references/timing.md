# Per-unit timing and resource replay

`timing_workbench.py` validates an existing witness. It does not invent throughput, generate a schedule, prove optimality, or establish actual availability. Use it whenever completion deadlines, staggered operations, incubation/cooling, shared instruments or full makespan matter.

## Invocation

```bash
python /skills/weekly-skill/timing_workbench.py validate \
  --result /app/output/result.json \
  --checks /app/work/timing_checks.json \
  --report /app/work/timing_validation.json
```

Exit codes: `0` feasible or conditionally feasible, `2` infeasible, `3` unknown, `1` input/tool failure. Conditional/unknown findings remain in the report and must propagate to result status. A complete replay is required for `feasible`.

## Minimal synthetic shape

```json
{
  "schema_version": "timing-checks/v1",
  "time_unit": "min",
  "duration_unit": "minutes",
  "status_pointer": "/status",
  "success_values": ["complete"],
  "timing": [{
    "id": "assay-witness",
    "operations_pointer": "/operations",
    "keys": {
      "operation_id": "operation_id",
      "unit_id": "unit_id",
      "kind": "kind",
      "start": "start",
      "end": "end",
      "resource": "resource",
      "demand": "demand",
      "dependencies": "dependencies"
    },
    "required_units": ["well-1", "well-2"],
    "required_kinds": ["start", "stop", "read"],
    "resource_capacities": {"pipette": 1, "reader": 1},
    "duration": {"start_kind": "start", "stop_kind": "stop", "min": 10, "max": 10, "tolerance": 0},
    "completion_kind": "read",
    "deadlines": {"well-1": 30, "well-2": 35},
    "matched_order": true,
    "matched_pacing": {"tolerance": 0},
    "required_throughput": ["reader"],
    "throughput": {"reader": 6},
    "missing_policy": {"throughput": "warning", "rules": "unknown", "deadlines": "unknown"}
  }]
}
```

All rules and values must come from the current case. The example does not supply a default incubation, deadline or throughput.

## Operations and time semantics

Each operation has a unique ID, unit/batch member, kind, start/end, resource/demand and optional dependencies. Configure alternate keys through `keys`; relative JSON Pointers also work for fields.

- Numeric times use one declared common unit. ISO-8601 values must be consistently offset-aware or naive; naive values are compared as local times without asserting UTC.
- Numeric durations/delays for ISO witnesses use `duration_unit` (`milliseconds`, `seconds`, `minutes`, `hours`, `days`). ISO durations without years/months are accepted.
- Intervals are half-open `[start,end)` and must have positive duration. Touching endpoints do not overlap.
- A dependency is an operation ID or `{operation_id:"A",delay:5}` and means `start(child) >= end(A) + delay`. `dependency_keys` can change ID/delay keys.
- Resource can be a string or list. Demand defaults to one only as the documented witness convention; capacities/demands must be positive. The event sweep checks simultaneous demand against each capacity.

`resource_capacities`, `deadlines`, `throughput` and `required_units` also have `*_pointer` variants. Capacities/deadlines may be maps or records. `required_kinds` can be a shared list or unit-to-kinds map; `required_kinds_by_unit` supplies overrides.

## Per-unit proof requirements

### Incubation/reaction

Set `duration.start_kind` and `duration.stop_kind`, with numeric or per-unit `min`/`max`/`tolerance`. The validator computes `stop-start` for every unit and checks required coverage. `duration_min`, `duration_max` and `duration_tolerance` are aliases.

A single batch booking does not prove each unit's reaction duration. Include the last stop and any dispensing/stop-handling operations needed by the actual protocol.

### Staggered operations

Set `matched_order: true` only when stop order must match start order. Set `matched_pacing: {"tolerance":0}` only when spacing must match. Otherwise use per-unit duration bounds rather than imposing a uniform stagger.

### Deadlines

Set `completion_kind` and per-unit `deadlines`. The check uses the completion operation's **end**, computes slack and identifies late units. A booking that starts before the deadline can still fail when its completion is late.

`require_deadlines` requests the family without providing values. Missing deadlines then follow `missing_policy.deadlines`; no deadline is invented.

### Full horizon

Reports include first start, last stop/read, last required end, makespan, `operation_duration_sum`, late units and maximum resource demand. Include final read/data collection when required; reaction start or administrative sign-off is not full experimental completion.

Distinguish per-unit duration, sum of occupied operation durations and elapsed makespan. For example, 22 operations of 5 min have an occupied-sum of 110 min even when dependencies produce a 120-min elapsed witness. Use `expected_metrics` with `makespan`, `operation_duration_sum` or `operation_count` to check a case-stated aggregate. `required_operation_ids` and `forbidden_operation_ids` can enforce required steps or reject inactive operations, but their membership must come from the current case.

## Missing inputs and status

Missing policies are `warning`, `conditionally_feasible`, `unknown` or `infeasible`. Defaults are warning for throughput and unknown for rules/deadlines. A family is examined only when requested by its values, `require_deadlines`, `require_coverage`, `required_throughput` or `required_rules` (`capacities`, `coverage`, `duration`, `deadlines`, `throughput`).

- `feasible`: all required operations, rules and constraints replay successfully.
- `conditionally_feasible`: arithmetic/witness works only under explicit conditional assumptions.
- `infeasible`: a declared constraint fails.
- `unknown`: required information is missing; this is not proof of infeasibility.

If `status_pointer` is configured, a success value is an overclaim unless replay is feasible. `success_values` must list only statuses that claim unconditional timing feasibility. If the case defines `complete` as planning-delivery completeness rather than execution feasibility, omit it from `success_values` and retain the conditional execution report separately; the default still rejects `complete` under conditional/unknown replay. A conditionally feasible case must not become an unqualified execution-success result.

When handling/read allowances are proposed assumptions, require throughput for the affected resources and select an explicit missing policy. Do not omit the throughput check merely to make an assumed witness feasible.

## Independent review

The validator checks declared relations, not whether the protocol's terminal event, tolerance, throughput or capacity was correctly chosen. Review those inputs against actual sources and equipment records. It does not solve general RCPSP, infer actual reservations, establish safety or verify future measurements.
