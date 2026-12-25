#!/usr/bin/env python3
"""Offline replay validator for laboratory timing witnesses (Python 3.10+).

The input is a serialized result plus a ``timing-checks/v1`` document.  No
network, solver, third-party package, or scientific default is used.  This tool
validates an existing witness; it deliberately does not generate or optimize a
schedule (in particular, EDF is not presented as a general RCPSP guarantee).

Canonical check document (all times and rules are case-derived examples only)::

    {
      "schema_version": "timing-checks/v1",
      "time_unit": "s",                 # numeric witnesses; a label, not a conversion
      "duration_unit": "s",            # numeric ISO durations/delays; default: seconds
      "status_pointer": "/status",   # optional overclaim check
      "success_values": ["complete", "feasible"],
      "timing": [{
        "id": "assay-schedule",
        "operations_pointer": "/operations",
        "keys": {                       # defaults shown; relative pointers also work
          "operation_id": "operation_id", "unit_id": "unit_id",
          "kind": "kind", "start": "start", "end": "end",
          "resource": "resource", "demand": "demand",
          "dependencies": "dependencies"
        },
        "required_units": ["well-1", "well-2"],
        "required_kinds": ["start", "stop", "read"],
        "resource_capacities": {"pipette": 1, "reader": 1},
        "duration": {"start_kind": "start", "stop_kind": "stop",
                     "min": 600, "max": 600, "tolerance": 0},
        "completion_kind": "read",
        "deadlines": {"well-1": 900, "well-2": 960},
        "matched_order": false,
        "matched_pacing": {"tolerance": 0},  # checked only when present/true
        "required_throughput": ["reader"], # completeness only; never inferred
        "throughput": {"reader": 6},
        "missing_policy": {"throughput": "warning",
                           "rules": "unknown", "deadlines": "unknown"}
      }]
    }

``resource_capacities``, ``deadlines``, ``throughput``, and ``required_units``
also have ``*_pointer`` variants resolving a value from the result.  Capacities
and deadlines may be lists of records (``resource``/``capacity`` and
``unit_id``/``deadline``).  ``required_kinds`` may instead be a unit-to-kinds
object, and ``required_kinds_by_unit`` supplies per-unit overrides.  Duration
bounds may be numbers, ISO-8601 durations for ISO witnesses, or unit-to-bound
objects.  A numeric ``duration`` is an exact duration.  Top-level
``duration_min``, ``duration_max``, and ``duration_tolerance`` are aliases.

A dependency is an operation ID, or ``{"operation_id": "A", "delay": 5}``.
It means ``start(child) >= end(A) + delay``; an omitted delay is exactly zero.
``dependency_keys`` can change its ID/delay keys.  Resource may be a string or
list.  For a resource list, demand may be a common number or a resource-to-
demand object.  An omitted demand has the conventional value one; set
``default_demand`` explicitly when a different witness convention is required.
Resource demands and capacities must be positive.  Intervals are half-open:
at equal timestamps, ends are removed before starts are tested.

Numeric times must all be JSON numbers in one common unit.  ISO times must all
be ISO-8601 strings and consistently all offset-aware or all naive; naive ISO
values are comparable local times, not asserted UTC.  Numeric delays, duration
bounds, pacing tolerances, and deadline tolerances for ISO witnesses use
``duration_unit`` (milliseconds, seconds, minutes, hours, or days), defaulting
to seconds.  ISO-8601 durations without years/months are also accepted.

Missing policies are ``warning`` (replay remains feasible if otherwise full),
``conditionally_feasible``, ``unknown``, or ``infeasible``.  Defaults are
warning for throughput, unknown for rules, and unknown for deadlines.  A
missing rule/deadline is examined only when its check is requested (for
example, by ``deadlines``, ``require_deadlines``, ``required_throughput``, a
referenced resource, or ``required_rules``).  No throughput, tolerance,
capacity, deadline, or completion kind is fabricated.  Deadline checking
requires an explicit ``completion_kind``.  ``require_deadlines`` and
``require_coverage`` request those families without supplying values;
``required_rules`` may contain ``capacities``, ``coverage``, ``duration``,
``deadlines``, or ``throughput``.

The report distinguishes feasible, conditionally_feasible, infeasible, and
unknown.  Errors imply infeasible; otherwise unresolved replay inputs imply
unknown; otherwise explicit conditional findings imply conditionally_feasible.
Feasible requires a complete replay.  A configured success status is an
overclaim unless the replay is feasible.  CLI exit codes are 0 for feasible or
conditionally_feasible, 2 for infeasible, 3 for unknown, and 1 for input/tool
failure.  Validation findings have check_id, code, pointer, and message fields.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

VERSION = "2.1.0"
MISSING = object()
DEFAULT_KEYS = {
    "operation_id": "operation_id", "unit_id": "unit_id", "kind": "kind",
    "start": "start", "end": "end", "resource": "resource",
    "demand": "demand", "dependencies": "dependencies",
}
DURATION_SCALES = {
    "microsecond": Decimal("0.000001"), "microseconds": Decimal("0.000001"),
    "us": Decimal("0.000001"), "millisecond": Decimal("0.001"),
    "milliseconds": Decimal("0.001"), "ms": Decimal("0.001"),
    "second": Decimal(1), "seconds": Decimal(1), "s": Decimal(1),
    "minute": Decimal(60), "minutes": Decimal(60), "min": Decimal(60),
    "hour": Decimal(3600), "hours": Decimal(3600), "h": Decimal(3600),
    "day": Decimal(86400), "days": Decimal(86400), "d": Decimal(86400),
}
ISO_DURATION = re.compile(
    r"^P(?:(?P<days>\d+(?:\.\d+)?)D)?"
    r"(?:T(?:(?P<hours>\d+(?:\.\d+)?)H)?"
    r"(?:(?P<minutes>\d+(?:\.\d+)?)M)?"
    r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?$",
    re.IGNORECASE,
)


class InputError(Exception):
    """Unreadable or structurally invalid tool input."""


def reject_constant(value: str) -> None:
    raise InputError(f"non-finite JSON number is forbidden: {value}")


def load_json(path: str | Path) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle, parse_constant=reject_constant)
    except InputError:
        raise
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"cannot read JSON {path}: {exc}") from exc


def atomic_json(path: str | Path, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=target.name + ".", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def pointer_get(document: Any, pointer: str, default: Any = MISSING) -> Any:
    if pointer == "":
        return document
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        if default is not MISSING:
            return default
        raise InputError(f"invalid JSON pointer: {pointer!r}")
    current = document
    for raw in pointer[1:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(current, list):
                if token.startswith("-") or (len(token) > 1 and token.startswith("0")):
                    raise ValueError
                current = current[int(token)]
            else:
                current = current[token]
        except (KeyError, IndexError, TypeError, ValueError):
            if default is not MISSING:
                return default
            raise InputError(f"JSON pointer not found: {pointer}")
    return current


def escape_token(value: Any) -> str:
    return str(value).replace("~", "~0").replace("/", "~1")


def child_pointer(parent: str, token: Any) -> str:
    return parent + "/" + escape_token(token)


def json_number(value: Decimal | int | float | None) -> int | float | None:
    if value is None:
        return None
    number = value if isinstance(value, Decimal) else Decimal(str(value))
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def decimal_number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def identifier(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    text = str(value)
    return text if text else None


def finding(check_id: str, code: str, message: str, pointer: str = "", **details: Any) -> dict[str, Any]:
    item: dict[str, Any] = {
        "check_id": check_id, "code": code, "pointer": pointer, "message": message,
    }
    if details:
        item["details"] = details
    return item


def field_value(record: dict[str, Any], key: str) -> tuple[Any, str]:
    if key.startswith("/"):
        return pointer_get(record, key, MISSING), key
    return record.get(key, MISSING), "/" + escape_token(key)


def records_to_map(value: Any, kind: str) -> Any:
    """Accept a map or a list of resource/capacity or unit/deadline records."""
    if not isinstance(value, list):
        return value
    output: dict[str, Any] = {}
    for record in value:
        if not isinstance(record, dict):
            return value
        if kind == "deadlines":
            ident = identifier(record.get("unit_id", record.get("unit")))
            val = record.get("deadline", MISSING)
        else:
            ident = identifier(record.get("resource", record.get("resource_id")))
            val = record.get("capacity" if kind == "capacities" else "throughput", MISSING)
        if ident is None or val is MISSING:
            return value
        output[ident] = val
    return output


@dataclass
class Operation:
    index: int
    pointer: str
    raw: dict[str, Any]
    operation_id: str | None = None
    unit_id: str | None = None
    kind: str | None = None
    start: Decimal | None = None
    end: Decimal | None = None
    start_raw: Any = None
    end_raw: Any = None
    dependencies: Any = None
    resource_value: Any = None
    demand_value: Any = None
    key_pointers: dict[str, str] = field(default_factory=dict)

    @property
    def interval_valid(self) -> bool:
        return self.start is not None and self.end is not None and self.end > self.start


class TimeCodec:
    def __init__(self, owner: "TimingValidator") -> None:
        self.owner = owner
        self.mode: str | None = None
        self.aware: bool | None = None
        self.duration_unit = owner.spec.get("duration_unit") or owner.spec.get("time_unit") or "seconds"
        if not isinstance(self.duration_unit, str):
            self.duration_unit = str(self.duration_unit)
        self.scale = DURATION_SCALES.get(self.duration_unit.lower())

    def parse_time(self, value: Any, pointer: str) -> Decimal | None:
        numeric = decimal_number(value)
        if numeric is not None:
            if self.mode == "iso8601":
                self.owner.error("INCONSISTENT_TIME_MODE", "numeric time mixed with ISO-8601 times", pointer)
                return None
            self.mode = "numeric"
            return numeric
        if not isinstance(value, str):
            self.owner.error("INVALID_TIME", "time must be a finite JSON number or ISO-8601 string", pointer)
            return None
        if self.mode == "numeric":
            self.owner.error("INCONSISTENT_TIME_MODE", "ISO-8601 time mixed with numeric times", pointer)
            return None
        text = value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            self.owner.error("INVALID_ISO8601_TIME", f"invalid ISO-8601 time: {value!r}", pointer)
            return None
        aware = parsed.tzinfo is not None and parsed.utcoffset() is not None
        if self.aware is not None and aware != self.aware:
            self.owner.error("INCONSISTENT_TIMEZONE", "mixing offset-aware and naive ISO-8601 times is forbidden", pointer)
            return None
        self.mode = "iso8601"
        self.aware = aware
        if aware:
            parsed = parsed.astimezone(timezone.utc)
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc if aware else None)
        delta = parsed - epoch
        return Decimal(delta.days * 86400 + delta.seconds) + Decimal(delta.microseconds) / Decimal(1000000)

    def parse_duration(self, value: Any, pointer: str, *, nonnegative: bool = True) -> Decimal | None:
        numeric = decimal_number(value)
        if numeric is not None:
            if self.mode == "iso8601":
                if self.scale is None:
                    self.owner.error("UNKNOWN_DURATION_UNIT", f"unknown duration_unit {self.duration_unit!r}", pointer)
                    return None
                number = numeric * self.scale
            else:
                number = numeric
        elif isinstance(value, str) and self.mode == "iso8601":
            match = ISO_DURATION.fullmatch(value.strip())
            if not match or not any(match.groupdict().values()):
                self.owner.error("INVALID_DURATION", f"invalid ISO-8601 duration: {value!r}", pointer)
                return None
            number = Decimal(0)
            for part, multiplier in (("days", 86400), ("hours", 3600), ("minutes", 60), ("seconds", 1)):
                if match.group(part):
                    number += Decimal(match.group(part)) * multiplier
        else:
            self.owner.error("INVALID_DURATION", "duration must be numeric in the common time unit" +
                             (" or an ISO-8601 duration" if self.mode == "iso8601" else ""), pointer)
            return None
        if nonnegative and number < 0:
            self.owner.error("INVALID_DURATION", "duration/delay cannot be negative", pointer)
            return None
        return number

    def display_duration(self, value: Decimal | None) -> int | float | None:
        if value is None:
            return None
        if self.mode == "iso8601":
            if self.scale is None:
                return None
            value /= self.scale
        return json_number(value)

    def display_time(self, value: Decimal | None, raw: Any) -> Any:
        return raw if self.mode == "iso8601" else json_number(value)


class TimingValidator:
    def __init__(self, result: dict[str, Any], spec: dict[str, Any], index: int) -> None:
        self.result = result
        self.spec = spec
        self.index = index
        raw_id = spec.get("id", spec.get("check_id", f"timing-{index}"))
        self.check_id = identifier(raw_id) or f"timing-{index}"
        self.errors: list[dict[str, Any]] = []
        self.warnings: list[dict[str, Any]] = []
        self.unknowns: list[dict[str, Any]] = []
        self.conditional = False
        self.complete = True
        self.operations: list[Operation] = []
        self.by_id: dict[str, Operation] = {}
        self.codec = TimeCodec(self)
        self.keys = dict(DEFAULT_KEYS)
        configured_keys = spec.get("keys", {})
        if isinstance(configured_keys, dict):
            for name in DEFAULT_KEYS:
                value = configured_keys.get(name, spec.get(name + "_key", DEFAULT_KEYS[name]))
                if isinstance(value, str) and value:
                    self.keys[name] = value
                else:
                    self.error("INVALID_KEY_CONFIGURATION", f"key {name!r} must be a nonempty string", "/keys/" + name)
        else:
            self.error("INVALID_KEY_CONFIGURATION", "keys must be an object", "/keys")
        self.units: dict[str, dict[str, Any]] = {}
        self.resource_details: dict[str, dict[str, Any]] = {}
        self.late_units: list[str] = []
        self.summary: dict[str, Any] = {}
        self._last_stop_key: Decimal | None = None
        self._last_read_key: Decimal | None = None
        self._first_start_key: Decimal | None = None
        self._last_end_key: Decimal | None = None

    def error(self, code: str, message: str, pointer: str = "", **details: Any) -> None:
        self.errors.append(finding(self.check_id, code, message, pointer, **details))

    def warn(self, code: str, message: str, pointer: str = "", **details: Any) -> None:
        self.warnings.append(finding(self.check_id, code, message, pointer, **details))

    def missing(self, category: str, code: str, message: str, pointer: str = "", **details: Any) -> None:
        policies = self.spec.get("missing_policy", {})
        if isinstance(policies, str):
            policy = policies
        elif isinstance(policies, dict):
            policy = policies.get(category, {"throughput": "warning", "rules": "unknown", "deadlines": "unknown"}.get(category, "unknown"))
        else:
            policy = "unknown"
        normalized = {"warn": "warning", "conditional": "conditionally_feasible", "error": "infeasible"}.get(str(policy), str(policy))
        item = finding(self.check_id, code, message, pointer, category=category, missing_policy=normalized, **details)
        if normalized == "warning":
            self.warnings.append(item)
        elif normalized == "conditionally_feasible":
            item["effect"] = "conditionally_feasible"
            self.warnings.append(item)
            self.conditional = True
        elif normalized == "infeasible":
            self.errors.append(item)
        else:
            item["effect"] = "unknown"
            self.unknowns.append(item)
            self.complete = False

    def operation_list(self) -> list[Any] | None:
        pointer = self.spec.get("operations_pointer", "/operations")
        if not isinstance(pointer, str):
            self.error("INVALID_OPERATIONS_POINTER", "operations_pointer must be a string", "/operations_pointer")
            return None
        self.operations_pointer = pointer
        operations = pointer_get(self.result, pointer, MISSING)
        if operations is MISSING:
            self.unknowns.append(finding(self.check_id, "OPERATIONS_NOT_FOUND", "operations pointer does not resolve", pointer, effect="unknown"))
            self.complete = False
            return None
        if not isinstance(operations, list):
            self.error("OPERATIONS_NOT_ARRAY", "resolved operations value must be an array", pointer)
            return None
        if not operations:
            self.unknowns.append(finding(self.check_id, "EMPTY_OPERATIONS", "an empty witness cannot establish completion or makespan", pointer, effect="unknown"))
            self.complete = False
        return operations

    def parse_operations(self, raw_operations: list[Any]) -> None:
        for index, raw in enumerate(raw_operations):
            pointer = child_pointer(self.operations_pointer, index)
            if not isinstance(raw, dict):
                self.error("OPERATION_NOT_OBJECT", "operation must be an object", pointer)
                continue
            op = Operation(index=index, pointer=pointer, raw=raw)
            self.operations.append(op)
            for name in ("operation_id", "unit_id", "kind"):
                value, relative = field_value(raw, self.keys[name])
                op.key_pointers[name] = relative
                ident = identifier(value)
                if ident is None:
                    self.error("INVALID_" + name.upper(), f"{name} must be a nonempty string or integer", pointer + relative)
                else:
                    setattr(op, name, ident)
            for name in ("start", "end"):
                value, relative = field_value(raw, self.keys[name])
                op.key_pointers[name] = relative
                if value is MISSING:
                    self.error("MISSING_TIME", f"operation is missing {name}", pointer + relative)
                    continue
                setattr(op, name + "_raw", value)
                parsed = self.codec.parse_time(value, pointer + relative)
                setattr(op, name, parsed)
            if op.start is not None and op.end is not None and op.end <= op.start:
                self.error("NONPOSITIVE_INTERVAL", "operation end must be strictly after start", pointer,
                           operation_id=op.operation_id, start=op.start_raw, end=op.end_raw)
            dependencies, relative = field_value(raw, self.keys["dependencies"])
            op.dependencies = [] if dependencies in (MISSING, None) else dependencies
            op.key_pointers["dependencies"] = relative
            op.resource_value, op.key_pointers["resource"] = field_value(raw, self.keys["resource"])
            op.demand_value, op.key_pointers["demand"] = field_value(raw, self.keys["demand"])
            if op.operation_id is not None:
                if op.operation_id in self.by_id:
                    self.error("DUPLICATE_OPERATION_ID", f"duplicate operation ID {op.operation_id!r}", pointer + op.key_pointers["operation_id"],
                               operation_id=op.operation_id, first_pointer=self.by_id[op.operation_id].pointer)
                else:
                    self.by_id[op.operation_id] = op

    def configured_value(self, inline: str, pointer_name: str, category: str, code: str) -> Any:
        if inline in self.spec:
            return self.spec[inline]
        if pointer_name in self.spec:
            pointer = self.spec[pointer_name]
            value = pointer_get(self.result, pointer, MISSING) if isinstance(pointer, str) else MISSING
            if value is MISSING:
                self.missing(category, code, f"{pointer_name} does not resolve", str(pointer))
            return value
        return MISSING

    def required_coverage(self) -> tuple[list[str], dict[str, list[str]]]:
        required_raw = self.configured_value("required_units", "required_units_pointer", "rules", "MISSING_REQUIRED_UNITS")
        required_kinds_raw = self.spec.get("required_kinds", MISSING)
        kinds_by_unit: dict[str, list[str]] = {}
        if isinstance(required_kinds_raw, dict):
            kinds_by_unit = {key: value for key, value in ((identifier(k), v) for k, v in required_kinds_raw.items()) if key is not None}
            if required_raw is MISSING:
                required_raw = list(kinds_by_unit)
            required_kinds_raw = MISSING
        overrides = self.spec.get("required_kinds_by_unit", {})
        if isinstance(overrides, dict):
            for key, value in overrides.items():
                ident = identifier(key)
                if ident is not None:
                    kinds_by_unit[ident] = value
        coverage_requested = self.spec.get("require_coverage") or "coverage" in self.spec.get("required_rules", [])
        if coverage_requested and required_kinds_raw is MISSING and not kinds_by_unit:
            self.missing("rules", "MISSING_REQUIRED_KINDS", "per-unit kind coverage was requested but required_kinds is absent", "/required_kinds")
        if required_raw is MISSING:
            required = sorted({op.unit_id for op in self.operations if op.unit_id is not None})
            if coverage_requested:
                self.missing("rules", "MISSING_REQUIRED_UNITS", "required-unit coverage was requested but required_units is absent", "/required_units")
        elif isinstance(required_raw, list):
            required = []
            for pos, value in enumerate(required_raw):
                ident = identifier(value)
                if ident is None:
                    self.error("INVALID_REQUIRED_UNIT", "required unit IDs must be strings or integers", f"/required_units/{pos}")
                elif ident not in required:
                    required.append(ident)
        else:
            self.error("INVALID_REQUIRED_UNITS", "required_units must resolve to an array", "/required_units")
            required = []
        common_kinds: list[str] = []
        if required_kinds_raw not in (MISSING, None):
            if isinstance(required_kinds_raw, list):
                for value in required_kinds_raw:
                    ident = identifier(value)
                    if ident is None:
                        self.error("INVALID_REQUIRED_KIND", "required kind IDs must be strings or integers", "/required_kinds")
                    else:
                        common_kinds.append(ident)
            else:
                self.error("INVALID_REQUIRED_KINDS", "required_kinds must be an array or unit-to-array object", "/required_kinds")
        observed = {op.unit_id for op in self.operations if op.unit_id is not None}
        for unit in required:
            if unit not in observed:
                self.error("MISSING_REQUIRED_UNIT", f"required unit {unit!r} has no operation", self.operations_pointer, unit_id=unit)
                continue
            selected = kinds_by_unit.get(unit, common_kinds)
            if not isinstance(selected, list):
                self.error("INVALID_REQUIRED_KINDS", f"required kinds for {unit!r} must be an array", "/required_kinds_by_unit")
                continue
            available = {op.kind for op in self.operations if op.unit_id == unit}
            for kind in selected:
                kind_id = identifier(kind)
                if kind_id is not None and kind_id not in available:
                    self.error("MISSING_REQUIRED_KIND", f"unit {unit!r} lacks required kind {kind_id!r}", self.operations_pointer,
                               unit_id=unit, kind=kind_id)
        for unit in required:
            self.units.setdefault(unit, {"unit_id": unit})
        return required, kinds_by_unit

    def resolve_capacities(self) -> dict[str, Decimal | None]:
        value = self.configured_value("resource_capacities", "resource_capacities_pointer", "rules", "MISSING_RESOURCE_CAPACITIES")
        if value is MISSING and "resources" in self.spec:
            value = self.spec["resources"]
        if value is MISSING and "capacities" in self.spec:
            value = self.spec["capacities"]
        value = records_to_map(value, "capacities")
        output: dict[str, Decimal | None] = {}
        if isinstance(value, dict):
            for raw_name, raw_capacity in value.items():
                name = identifier(raw_name)
                if name is None:
                    self.error("INVALID_RESOURCE_ID", "resource IDs must be strings or integers", "/resource_capacities")
                    continue
                if isinstance(raw_capacity, dict):
                    raw_capacity = raw_capacity.get("capacity")
                capacity = decimal_number(raw_capacity)
                if raw_capacity is None:
                    output[name] = None
                elif capacity is None or capacity <= 0:
                    self.error("INVALID_RESOURCE_CAPACITY", "resource capacity must be a positive finite number", "/resource_capacities/" + escape_token(raw_name), resource=name)
                else:
                    output[name] = capacity
        return output

    def resource_pairs(self, op: Operation) -> list[tuple[str, Decimal]]:
        value = op.resource_value
        if value in (MISSING, None):
            return []
        resources = value if isinstance(value, list) else [value]
        names: list[str] = []
        for pos, raw_name in enumerate(resources):
            name = identifier(raw_name)
            if name is None:
                self.error("INVALID_RESOURCE_ID", "operation resource must be a nonempty ID or ID array", op.pointer + op.key_pointers["resource"])
            else:
                names.append(name)
        default_demand = self.spec.get("default_demand", 1)
        demand_value = default_demand if op.demand_value is MISSING else op.demand_value
        pairs: list[tuple[str, Decimal]] = []
        for name in names:
            if isinstance(demand_value, dict):
                raw_demand = demand_value.get(name, MISSING)
                if raw_demand is MISSING:
                    self.error("MISSING_RESOURCE_DEMAND", f"demand for resource {name!r} is absent", op.pointer + op.key_pointers["demand"], resource=name)
                    continue
            else:
                raw_demand = demand_value
            demand = decimal_number(raw_demand)
            if demand is None or demand <= 0:
                self.error("INVALID_RESOURCE_DEMAND", "resource demand must be a positive finite number", op.pointer + op.key_pointers["demand"], resource=name)
            else:
                pairs.append((name, demand))
        return pairs

    def check_resources(self) -> None:
        capacities = self.resolve_capacities()
        events: dict[str, list[tuple[Decimal, Decimal, Operation]]] = {}
        missing_capacity: set[str] = set()
        for op in self.operations:
            if not op.interval_valid:
                continue
            for resource, demand in self.resource_pairs(op):
                events.setdefault(resource, []).append((op.start, demand, op))
                events.setdefault(resource, []).append((op.end, -demand, op))
                if resource not in capacities:
                    capacities[resource] = None
                if capacities[resource] is None and resource not in missing_capacity:
                    self.missing("rules", "MISSING_RESOURCE_CAPACITY", f"no usable capacity rule for referenced resource {resource!r}",
                                 op.pointer + op.key_pointers["resource"], resource=resource)
                    missing_capacity.add(resource)
        for resource in sorted(events):
            grouped: dict[Decimal, Decimal] = {}
            for time, delta, _ in events[resource]:
                grouped[time] = grouped.get(time, Decimal(0)) + delta
            active = Decimal(0)
            maximum = Decimal(0)
            violations: list[dict[str, Any]] = []
            times = sorted(grouped)
            capacity = capacities.get(resource)
            for pos, time in enumerate(times):
                # Grouping makes all ends at t precede all starts at t: [start,end).
                active += grouped[time]
                maximum = max(maximum, active)
                next_time = times[pos + 1] if pos + 1 < len(times) else None
                if capacity is not None and active > capacity and next_time is not None and next_time > time:
                    violations.append({
                        "from": self.codec.display_time(time, str(time)),
                        "to": self.codec.display_time(next_time, str(next_time)),
                        "demand": json_number(active), "capacity": json_number(capacity),
                    })
            detail: dict[str, Any] = {
                "capacity": json_number(capacity), "max_demand": json_number(maximum),
                "violation_count": len(violations),
            }
            self.resource_details[resource] = detail
            if violations:
                self.error("RESOURCE_OVERCAPACITY", f"resource {resource!r} exceeds capacity in {len(violations)} interval(s)",
                           self.operations_pointer, resource=resource, max_demand=json_number(maximum),
                           capacity=json_number(capacity), violations=violations[:20])
        if ("capacities" in self.spec.get("required_rules", []) or self.spec.get("require_capacities")) and not capacities:
            self.missing("rules", "MISSING_RESOURCE_CAPACITIES", "capacity rules were required but none were supplied", "/resource_capacities")

    def dependency_records(self, dependencies: Any) -> list[tuple[Any, Any, str, str]]:
        """Return parent, delay, dependency pointer suffix, and delay suffix."""
        id_keys = self.spec.get("dependency_keys", {})
        id_key = id_keys.get("operation_id", "operation_id") if isinstance(id_keys, dict) else "operation_id"
        delay_key = id_keys.get("delay", "delay") if isinstance(id_keys, dict) else "delay"
        single_record = isinstance(dependencies, dict) and any(
            key in dependencies for key in (id_key, "id", "predecessor", "depends_on"))
        if isinstance(dependencies, dict):
            if single_record:
                dependencies = [dependencies]
            else:
                return [(key, value, "/" + escape_token(key), "") for key, value in dependencies.items()]
        if not isinstance(dependencies, list):
            return [(None, None, "", "")]
        output: list[tuple[Any, Any, str, str]] = []
        for pos, dependency in enumerate(dependencies):
            suffix = "" if single_record else "/" + str(pos)
            if isinstance(dependency, (str, int)) and not isinstance(dependency, bool):
                output.append((dependency, 0, suffix, ""))
            elif isinstance(dependency, dict):
                dep_id = dependency.get(id_key, MISSING)
                if dep_id is MISSING:
                    for alias in ("id", "predecessor", "depends_on"):
                        if alias in dependency:
                            dep_id = dependency[alias]
                            break
                actual_delay_key = next((key for key in (delay_key, "min_delay", "lag") if key in dependency), None)
                delay = dependency[actual_delay_key] if actual_delay_key is not None else 0
                delay_suffix = "/" + escape_token(actual_delay_key) if actual_delay_key is not None else ""
                output.append((dep_id, delay, suffix, delay_suffix))
            else:
                output.append((None, None, suffix, ""))
        return output

    def check_dependencies(self) -> None:
        for op in self.operations:
            for raw_parent, raw_delay, suffix, delay_suffix in self.dependency_records(op.dependencies):
                pointer = op.pointer + op.key_pointers["dependencies"] + suffix
                parent_id = identifier(raw_parent)
                if parent_id is None:
                    self.error("INVALID_DEPENDENCY", "dependency must identify an operation", pointer)
                    continue
                parent = self.by_id.get(parent_id)
                if parent is None:
                    self.error("MISSING_DEPENDENCY", f"dependency {parent_id!r} does not exist", pointer, operation_id=op.operation_id, dependency=parent_id)
                    continue
                if parent is op:
                    self.error("DEPENDENCY_SELF", "an operation cannot depend on itself", pointer, operation_id=op.operation_id)
                    continue
                if not parent.interval_valid or op.start is None:
                    self.complete = False
                    continue
                delay = self.codec.parse_duration(raw_delay, pointer + delay_suffix)
                if delay is None:
                    continue
                actual = op.start - (parent.end + delay)
                if actual < 0:
                    self.error("DEPENDENCY_DELAY", "finish-start dependency delay is not satisfied", pointer,
                               operation_id=op.operation_id, dependency=parent_id,
                               required_delay=self.codec.display_duration(delay),
                               actual_finish_to_start=self.codec.display_duration(op.start - parent.end),
                               shortfall=self.codec.display_duration(-actual))

    def events_for(self, unit: str, kind: str) -> list[Operation]:
        return [op for op in self.operations if op.unit_id == unit and op.kind == kind and op.start is not None and op.end is not None]

    def one_event(self, unit: str, kind: str, purpose: str) -> Operation | None:
        events = self.events_for(unit, kind)
        if not events:
            self.error("MISSING_" + purpose.upper().replace(" ", "_") + "_EVENT",
                       f"unit {unit!r} lacks {kind!r} event for {purpose}", self.operations_pointer, unit_id=unit, kind=kind)
            return None
        if len(events) > 1:
            self.error("AMBIGUOUS_" + purpose.upper().replace(" ", "_") + "_EVENT",
                       f"unit {unit!r} has multiple {kind!r} events for {purpose}", self.operations_pointer,
                       unit_id=unit, kind=kind, operation_ids=[op.operation_id for op in events])
            return None
        return events[0]

    def bound_for(self, value: Any, unit: str) -> Any:
        if isinstance(value, dict):
            return value.get(unit, MISSING)
        return value

    def check_durations(self, required: list[str]) -> None:
        config = self.spec.get("duration", MISSING)
        aliases_present = any(key in self.spec for key in ("duration_min", "duration_max", "min_duration", "max_duration"))
        required_rule = "duration" in self.spec.get("required_rules", []) or self.spec.get("require_duration")
        if config is MISSING and not aliases_present:
            if required_rule:
                self.missing("rules", "MISSING_DURATION_RULE", "duration checking was required but no bounds were supplied", "/duration")
            return
        if isinstance(config, dict):
            start_kind = identifier(config.get("start_kind", "start")) or "start"
            stop_kind = identifier(config.get("stop_kind", "stop")) or "stop"
            minimum = config.get("min", config.get("minimum", config.get("min_duration", MISSING)))
            maximum = config.get("max", config.get("maximum", config.get("max_duration", MISSING)))
            if "exact" in config:
                minimum = maximum = config["exact"]
            tolerance = config.get("tolerance", 0)
        else:
            start_kind, stop_kind = "start", "stop"
            minimum = maximum = config
            tolerance = 0
        minimum = self.spec.get("duration_min", self.spec.get("min_duration", minimum))
        maximum = self.spec.get("duration_max", self.spec.get("max_duration", maximum))
        tolerance = self.spec.get("duration_tolerance", tolerance)
        if minimum is MISSING and maximum is MISSING:
            self.missing("rules", "MISSING_DURATION_RULE", "duration checking needs an explicit min, max, or exact value", "/duration")
            return
        tolerance_value = self.codec.parse_duration(tolerance, "/duration/tolerance")
        if tolerance_value is None:
            return
        units = sorted(set(required) | {unit for unit in self.units})
        for unit in units:
            start = self.one_event(unit, start_kind, "duration start")
            stop = self.one_event(unit, stop_kind, "duration stop")
            if start is None or stop is None:
                continue
            duration = stop.start - start.start
            detail = self.units.setdefault(unit, {"unit_id": unit})
            detail.update({
                "start": self.codec.display_time(start.start, start.start_raw),
                "stop": self.codec.display_time(stop.start, stop.start_raw),
                "duration": self.codec.display_duration(duration),
            })
            if duration <= 0:
                self.error("NONPOSITIVE_UNIT_DURATION", "stop event must start after start event", stop.pointer,
                           unit_id=unit, duration=self.codec.display_duration(duration))
                continue
            raw_min = self.bound_for(minimum, unit)
            raw_max = self.bound_for(maximum, unit)
            if raw_min is MISSING or raw_max is MISSING:
                if (raw_min is MISSING and minimum is not MISSING) or (raw_max is MISSING and maximum is not MISSING):
                    self.missing("rules", "MISSING_UNIT_DURATION_BOUND", f"duration bound for unit {unit!r} is absent", "/duration", unit_id=unit)
            if raw_min not in (MISSING, None):
                lower = self.codec.parse_duration(raw_min, "/duration/min")
                if lower is not None:
                    detail["duration_min"] = self.codec.display_duration(lower)
                    if duration + tolerance_value < lower:
                        self.error("DURATION_BELOW_MIN", f"unit {unit!r} duration is below its minimum", stop.pointer,
                                   unit_id=unit, observed=self.codec.display_duration(duration), minimum=self.codec.display_duration(lower))
            if raw_max not in (MISSING, None):
                upper = self.codec.parse_duration(raw_max, "/duration/max")
                if upper is not None:
                    detail["duration_max"] = self.codec.display_duration(upper)
                    if duration - tolerance_value > upper:
                        self.error("DURATION_ABOVE_MAX", f"unit {unit!r} duration is above its maximum", stop.pointer,
                                   unit_id=unit, observed=self.codec.display_duration(duration), maximum=self.codec.display_duration(upper))

    def check_deadlines(self, required: list[str]) -> None:
        configured = self.configured_value("deadlines", "deadlines_pointer", "deadlines", "MISSING_DEADLINES")
        requested = configured is not MISSING or self.spec.get("require_deadlines") or "deadlines" in self.spec.get("required_rules", [])
        if not requested:
            return
        completion_kind = identifier(self.spec.get("completion_kind", self.spec.get("completion_event")))
        if completion_kind is None:
            self.missing("rules", "MISSING_COMPLETION_RULE", "deadline checking requires an explicit completion_kind", "/completion_kind")
            return
        configured = records_to_map(configured, "deadlines")
        if configured is MISSING or configured is None:
            configured = {}
        if not isinstance(configured, dict):
            self.error("INVALID_DEADLINES", "deadlines must resolve to a unit-to-deadline object or record array", "/deadlines")
            return
        units = sorted(set(required) | {identifier(key) for key in configured if identifier(key) is not None})
        tolerance_raw = self.spec.get("deadline_tolerance", 0)
        tolerance = self.codec.parse_duration(tolerance_raw, "/deadline_tolerance")
        if tolerance is None:
            return
        for unit in units:
            detail = self.units.setdefault(unit, {"unit_id": unit})
            raw_deadline = configured.get(unit, MISSING)
            if isinstance(raw_deadline, dict):
                raw_deadline = raw_deadline.get("deadline", raw_deadline.get("time"))
            if raw_deadline is MISSING or raw_deadline is None:
                self.missing("deadlines", "MISSING_DEADLINE", f"deadline for unit {unit!r} is absent", "/deadlines/" + escape_token(unit), unit_id=unit)
                continue
            completion = self.one_event(unit, completion_kind, "completion")
            if completion is None:
                continue
            deadline = self.codec.parse_time(raw_deadline, "/deadlines/" + escape_token(unit))
            if deadline is None or completion.end is None:
                continue
            slack = deadline - completion.end
            detail.update({
                "completion": self.codec.display_time(completion.end, completion.end_raw),
                "completion_operation_id": completion.operation_id,
                "deadline": raw_deadline, "slack": self.codec.display_duration(slack),
            })
            if slack + tolerance < 0:
                detail["late"] = True
                if unit not in self.late_units:
                    self.late_units.append(unit)
                self.error("DEADLINE_EXCEEDED", f"unit {unit!r} completes after its deadline", completion.pointer + completion.key_pointers["end"],
                           unit_id=unit, completion=self.codec.display_time(completion.end, completion.end_raw),
                           deadline=raw_deadline, slack=self.codec.display_duration(slack))
            else:
                detail["late"] = False
        self.late_units.sort()

    def check_matched(self, required: list[str], duration_config: Any) -> None:
        matched_order = self.spec.get("matched_order", self.spec.get("matched_start_stop_order", False))
        pacing = self.spec.get("matched_pacing", False)
        if not matched_order and not pacing:
            return
        if isinstance(duration_config, dict):
            start_kind = identifier(duration_config.get("start_kind", "start")) or "start"
            stop_kind = identifier(duration_config.get("stop_kind", "stop")) or "stop"
        else:
            start_kind, stop_kind = "start", "stop"
        units = sorted(set(required) | set(self.units))
        starts: list[Operation] = []
        stops_by_unit: dict[str, Operation] = {}
        for unit in units:
            start = self.one_event(unit, start_kind, "matched start")
            stop = self.one_event(unit, stop_kind, "matched stop")
            if start is not None and stop is not None:
                starts.append(start)
                stops_by_unit[unit] = stop
        starts.sort(key=lambda op: (op.start, op.unit_id))
        stop_order = sorted(stops_by_unit.values(), key=lambda op: (op.start, op.unit_id))
        if matched_order:
            start_units = [op.unit_id for op in starts]
            stop_units = [op.unit_id for op in stop_order]
            if start_units != stop_units:
                self.error("MATCHED_ORDER_MISMATCH", "stop order does not match start order", self.operations_pointer,
                           start_order=start_units, stop_order=stop_units)
            for label, events in (("start", starts), ("stop", stop_order)):
                for left, right in zip(events, events[1:]):
                    if left.start == right.start and left.unit_id != right.unit_id:
                        self.unknowns.append(finding(self.check_id, "AMBIGUOUS_EVENT_ORDER",
                            f"simultaneous {label} events do not establish a physical order", self.operations_pointer,
                            unit_ids=[left.unit_id, right.unit_id], effect="unknown"))
                        self.complete = False
        if pacing:
            tolerance_raw = pacing.get("tolerance", 0) if isinstance(pacing, dict) else 0
            tolerance = self.codec.parse_duration(tolerance_raw, "/matched_pacing/tolerance")
            if tolerance is None:
                return
            for previous, current in zip(starts, starts[1:]):
                previous_stop = stops_by_unit[previous.unit_id]
                current_stop = stops_by_unit[current.unit_id]
                start_delta = current.start - previous.start
                stop_delta = current_stop.start - previous_stop.start
                mismatch = abs(start_delta - stop_delta)
                if mismatch > tolerance:
                    self.error("MATCHED_PACING_MISMATCH", "stop pacing does not match start pacing", current_stop.pointer,
                               previous_unit=previous.unit_id, unit_id=current.unit_id,
                               start_delta=self.codec.display_duration(start_delta),
                               stop_delta=self.codec.display_duration(stop_delta),
                               mismatch=self.codec.display_duration(mismatch), tolerance=self.codec.display_duration(tolerance))

    def check_throughput(self, required: list[str]) -> None:
        required_raw = self.spec.get("required_throughput", False)
        value = self.configured_value("throughput", "throughput_pointer", "throughput", "MISSING_THROUGHPUT")
        requested = bool(required_raw) or "throughput" in self.spec.get("required_rules", []) or "throughput" in self.spec or "throughput_pointer" in self.spec
        if not requested:
            return
        if required_raw is True:
            resources = sorted(self.resource_details)
        elif isinstance(required_raw, list):
            resources = [identifier(item) for item in required_raw if identifier(item) is not None]
        elif isinstance(required_raw, str):
            resources = [required_raw]
        elif isinstance(value, dict):
            resources = sorted(value)
        else:
            resources = []
        if value is MISSING or value is None:
            for resource in resources or [None]:
                self.missing("throughput", "MISSING_THROUGHPUT", "required throughput is absent", "/throughput",
                             **({"resource": resource} if resource else {}))
            return
        if resources and not isinstance(value, dict):
            self.error("INVALID_THROUGHPUT", "resource-specific throughput requires an object", "/throughput")
            return
        if isinstance(value, dict):
            for resource in resources:
                if value.get(resource, MISSING) in (MISSING, None):
                    self.missing("throughput", "MISSING_THROUGHPUT", f"throughput for resource {resource!r} is absent",
                                 "/throughput/" + escape_token(resource), resource=resource)

    def make_summary(self) -> None:
        valid = [op for op in self.operations if op.interval_valid]
        first = min(valid, key=lambda op: (op.start, op.index), default=None)
        last = max(valid, key=lambda op: (op.end, op.index), default=None)
        duration_config = self.spec.get("duration", {})
        stop_kind = duration_config.get("stop_kind", "stop") if isinstance(duration_config, dict) else "stop"
        read_kind = self.spec.get("read_kind", "read")
        stops = [op for op in valid if op.kind == stop_kind]
        reads = [op for op in valid if op.kind == read_kind]
        last_stop = max(stops, key=lambda op: (op.end, op.index), default=None)
        last_read = max(reads, key=lambda op: (op.end, op.index), default=None)
        self._last_stop_key = last_stop.end if last_stop else None
        self._last_read_key = last_read.end if last_read else None
        self._first_start_key = first.start if first else None
        self._last_end_key = last.end if last else None
        makespan = last.end - first.start if first and last else None
        occupied_sum = sum((op.end - op.start for op in valid), Decimal(0))
        maxima = {resource: decimal_number(detail["max_demand"]) for resource, detail in self.resource_details.items()}
        numeric_maxima = [value for value in maxima.values() if value is not None]
        self.summary = {
            "first_start": self.codec.display_time(first.start, first.start_raw) if first else None,
            "last_stop": self.codec.display_time(last_stop.end, last_stop.end_raw) if last_stop else None,
            "last_read": self.codec.display_time(last_read.end, last_read.end_raw) if last_read else None,
            "last_required_event_end": self.codec.display_time(last.end, last.end_raw) if last else None,
            "makespan": self.codec.display_duration(makespan),
            "operation_duration_sum": self.codec.display_duration(occupied_sum),
            "late_units": list(self.late_units),
            "max_demand": json_number(max(numeric_maxima)) if numeric_maxima else (0 if valid else None),
            "max_demand_by_resource": {resource: detail["max_demand"] for resource, detail in sorted(self.resource_details.items())},
            "operation_count": len(self.operations),
            "time_mode": self.codec.mode,
            "time_unit": self.spec.get("time_unit"),
            "duration_unit": self.codec.duration_unit if self.codec.mode == "iso8601" else self.spec.get("time_unit", self.codec.duration_unit),
        }

    def check_operation_ids_and_metrics(self) -> None:
        present = set(self.by_id)
        required_ids = self.spec.get("required_operation_ids", [])
        forbidden_ids = self.spec.get("forbidden_operation_ids", [])
        if isinstance(required_ids, list):
            for operation_id in sorted({identifier(item) for item in required_ids if identifier(item) is not None} - present):
                self.error("REQUIRED_OPERATION_MISSING", f"required operation {operation_id!r} is absent", self.operations_pointer,
                           operation_id=operation_id)
        if isinstance(forbidden_ids, list):
            for operation_id in sorted({identifier(item) for item in forbidden_ids if identifier(item) is not None} & present):
                self.error("FORBIDDEN_OPERATION_PRESENT", f"inactive/forbidden operation {operation_id!r} is present", self.by_id[operation_id].pointer,
                           operation_id=operation_id)
        expected = self.spec.get("expected_metrics", {})
        if not isinstance(expected, dict):
            self.error("INVALID_EXPECTED_METRICS", "expected_metrics must be an object", "/expected_metrics")
            return
        for metric in ("makespan", "operation_duration_sum", "operation_count"):
            if metric not in expected:
                continue
            configured = expected[metric]
            tolerance_raw = configured.get("tolerance", 0) if isinstance(configured, dict) else 0
            expected_raw = configured.get("value") if isinstance(configured, dict) else configured
            actual_raw = self.summary.get(metric)
            if metric == "operation_count":
                if actual_raw != expected_raw:
                    self.error("METRIC_MISMATCH", f"{metric} expected {expected_raw!r} but replay gives {actual_raw!r}",
                               "/expected_metrics/" + metric, expected=expected_raw, actual=actual_raw)
                continue
            expected_number = self.codec.parse_duration(expected_raw, "/expected_metrics/" + metric)
            tolerance = self.codec.parse_duration(tolerance_raw, "/expected_metrics/" + metric + "/tolerance")
            actual_number = self.codec.parse_duration(actual_raw, "/summary/" + metric)
            if expected_number is None or tolerance is None or actual_number is None:
                continue
            if abs(actual_number - expected_number) > tolerance:
                self.error("METRIC_MISMATCH", f"{metric} expected {expected_raw!r} but replay gives {actual_raw!r}",
                           "/expected_metrics/" + metric, expected=expected_raw, actual=actual_raw,
                           tolerance=self.codec.display_duration(tolerance))

    def run(self) -> dict[str, Any]:
        self.operations_pointer = self.spec.get("operations_pointer", "/operations")
        raw_operations = self.operation_list()
        required: list[str] = []
        if raw_operations is not None:
            self.parse_operations(raw_operations)
            required, _ = self.required_coverage()
            self.check_resources()
            self.check_dependencies()
            self.check_durations(required)
            self.check_deadlines(required)
            self.check_matched(required, self.spec.get("duration", {}))
            self.check_throughput(required)
        self.make_summary()
        if raw_operations is not None:
            self.check_operation_ids_and_metrics()
        if self.errors:
            status = "infeasible"
        elif self.unknowns or not self.complete:
            status = "unknown"
        elif self.conditional:
            status = "conditionally_feasible"
        else:
            status = "feasible"
        return {
            "check_id": self.check_id, "status": status, "complete_replay": self.complete,
            "operations_pointer": self.operations_pointer, "summary": self.summary,
            "units": {key: self.units[key] for key in sorted(self.units)},
            "resources": {key: self.resource_details[key] for key in sorted(self.resource_details)},
            "errors": self.errors, "warnings": self.warnings, "unknowns": self.unknowns,
        }


def inherited_spec(checks: dict[str, Any], spec: Any, index: int) -> dict[str, Any]:
    if not isinstance(spec, dict):
        return {"id": f"timing-{index}", "operations_pointer": None}
    output: dict[str, Any] = {}
    for key in ("time_unit", "duration_unit", "keys", "dependency_keys", "missing_policy"):
        if key in checks and key not in spec:
            output[key] = checks[key]
    output.update(spec)
    return output


def aggregate_summary(check_reports: list[dict[str, Any]]) -> dict[str, Any]:
    if len(check_reports) == 1:
        return dict(check_reports[0]["summary"])
    valid_summaries = [item["summary"] for item in check_reports]
    maxima = [decimal_number(item.get("max_demand")) for item in valid_summaries]
    maxima = [value for value in maxima if value is not None]
    makespans = [decimal_number(item.get("makespan")) for item in valid_summaries]
    makespans = [value for value in makespans if value is not None]
    by_resource: dict[str, Any] = {}
    for item in valid_summaries:
        for resource, value in item.get("max_demand_by_resource", {}).items():
            old = decimal_number(by_resource.get(resource))
            new = decimal_number(value)
            if old is None or (new is not None and new > old):
                by_resource[resource] = value
    occupied_sums = [decimal_number(item.get("operation_duration_sum")) for item in valid_summaries]
    occupied_sums = [value for value in occupied_sums if value is not None]
    return {
        "last_stop": None, "last_read": None,
        "makespan": json_number(max(makespans)) if makespans else None,
        "operation_duration_sum": json_number(sum(occupied_sums, Decimal(0))) if occupied_sums else None,
        "late_units": sorted({unit for item in valid_summaries for unit in item.get("late_units", [])}),
        "max_demand": json_number(max(maxima)) if maxima else None,
        "max_demand_by_resource": by_resource,
        "note": "For multiple timing specs, last_stop/last_read are per-check; makespan is the maximum per-check makespan.",
    }


def validate_documents(result: Any, checks: Any) -> dict[str, Any]:
    """Validate loaded JSON values and return a JSON-serializable report."""
    if not isinstance(result, dict):
        raise InputError("result must be a JSON object")
    if not isinstance(checks, dict) or checks.get("schema_version") != "timing-checks/v1":
        raise InputError("checks must be an object with schema_version timing-checks/v1")
    timing = checks.get("timing")
    if not isinstance(timing, list):
        raise InputError("checks.timing must be an array")
    reports: list[dict[str, Any]] = []
    for index, raw_spec in enumerate(timing):
        spec = inherited_spec(checks, raw_spec, index)
        if not isinstance(raw_spec, dict):
            report = {
                "check_id": f"timing-{index}", "status": "infeasible", "complete_replay": False,
                "operations_pointer": "", "summary": {}, "units": {}, "resources": {},
                "errors": [finding(f"timing-{index}", "INVALID_TIMING_SPEC", "timing entry must be an object", f"/timing/{index}")],
                "warnings": [], "unknowns": [],
            }
        else:
            report = TimingValidator(result, spec, index).run()
        reports.append(report)
    errors = [item for report in reports for item in report["errors"]]
    warnings = [item for report in reports for item in report["warnings"]]
    unknowns = [item for report in reports for item in report["unknowns"]]
    if not reports:
        unknowns.append(finding("timing", "NO_TIMING_CHECKS", "timing array is empty; no replay was performed", "/timing", effect="unknown"))
    if errors:
        status = "infeasible"
    elif unknowns or not reports or any(not report["complete_replay"] for report in reports):
        status = "unknown"
    elif any(report["status"] == "conditionally_feasible" for report in reports):
        status = "conditionally_feasible"
    else:
        status = "feasible"
    status_config = checks.get("status", {})
    status_pointer = checks.get("status_pointer", status_config.get("pointer") if isinstance(status_config, dict) else None)
    success_values = checks.get("success_values", status_config.get("success_values", ["complete", "success", "passed", "feasible"]) if isinstance(status_config, dict) else ["complete", "success", "passed", "feasible"])
    if status_pointer is not None:
        raw_status = pointer_get(result, status_pointer, MISSING) if isinstance(status_pointer, str) else MISSING
        if raw_status is MISSING:
            warnings.append(finding("result-status", "STATUS_NOT_FOUND", "configured result status pointer does not resolve", str(status_pointer)))
        elif isinstance(success_values, list) and raw_status in success_values and status != "feasible":
            errors.append(finding("result-status", "STATUS_OVERCLAIM",
                                  f"result status {raw_status!r} claims success while replay is {status}", str(status_pointer),
                                  replay_status=status, result_status=raw_status))
            status = "infeasible"
    return {
        "schema_version": "timing-workbench-validation/v1",
        "tool_version": VERSION,
        "status": status,
        "complete_replay": bool(reports) and all(report["complete_replay"] for report in reports),
        "errors": errors, "warnings": warnings, "unknowns": unknowns,
        "checks_run": [report["check_id"] for report in reports],
        "checks": reports,
        "summary": aggregate_summary(reports),
    }


def empty_report(code: str, message: str) -> dict[str, Any]:
    return {
        "schema_version": "timing-workbench-validation/v1", "tool_version": VERSION,
        "status": "unknown", "complete_replay": False,
        "errors": [finding("input", code, message)], "warnings": [],
        "unknowns": [finding("input", code, "validation could not be executed", effect="unknown")],
        "checks_run": [], "checks": [],
        "summary": {"last_stop": None, "last_read": None, "makespan": None, "late_units": [], "max_demand": None},
    }


def command_validate(args: argparse.Namespace) -> int:
    try:
        result_path = Path(args.result).resolve()
        checks_path = Path(args.checks).resolve()
        report_path = Path(args.report).resolve()
        if report_path in (result_path, checks_path):
            raise InputError("report path must not overwrite result or checks")
        result = load_json(result_path)
        checks = load_json(checks_path)
        report = validate_documents(result, checks)
        exit_code = {"feasible": 0, "conditionally_feasible": 0, "infeasible": 2, "unknown": 3}[report["status"]]
    except (InputError, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        report = empty_report("VALIDATION_EXECUTION", str(exc))
        exit_code = 1
    try:
        atomic_json(args.report, report)
    except OSError as exc:
        print(json.dumps({"status": "execution_failure", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps({"status": report["status"], "errors": len(report["errors"]),
                      "warnings": len(report["warnings"]), "unknowns": len(report["unknowns"]),
                      "report": str(args.report)}, ensure_ascii=False, sort_keys=True))
    return exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=VERSION)
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="independently replay a serialized timing witness")
    validate.add_argument("--result", required=True)
    validate.add_argument("--checks", required=True)
    validate.add_argument("--report", required=True)
    validate.set_defaults(func=command_validate)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except (InputError, OSError, ValueError) as exc:
        print(json.dumps({"status": "execution_failure", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
