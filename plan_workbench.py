#!/usr/bin/env python3
"""Deterministic, standard-library-first workbench for source-grounded plan Skills.

The tool discovers a case contract, writes an early partial result, validates the
serialized deliverable, and provides replayable deltas and digest-linked snapshots.
It does not generate scientific facts, install packages, fetch schemas, or establish
scientific feasibility/release readiness.  The optional jsonschema backend is used
only when already installed; the stdlib backend is an explicitly bounded subset of
JSON Schema Draft 2020-12, not a claim of full conformance.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import math
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from decimal import Decimal, DecimalException, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from pathlib import Path
from typing import Any
from urllib.parse import unquote

VERSION = "2.1.2"
MISSING = object()
NO_DEFAULT = object()
MAX_DEPTH = 100
MAX_SCHEMA_NODES = 50000
MAX_SCAFFOLD_DEPTH = 40
MAX_SCAFFOLD_NODES = 10000
MAX_SCAFFOLD_ITEMS = 16
DEFAULT_MAX_ERRORS = 200
DRAFT_202012 = "https://json-schema.org/draft/2020-12/schema"


class InputError(Exception):
    """An input/execution failure with a stable machine-readable category."""

    def __init__(self, message: str, code: str = "INPUT_ERROR", category: str = "execution_failure"):
        super().__init__(message)
        self.code = code
        self.category = category


class StrictJSONError(InputError):
    pass


def reject_constant(value: str) -> None:
    raise StrictJSONError(
        f"non-finite JSON number is forbidden: {value}", "NONFINITE_JSON", "invalid_json"
    )


def finite_json_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise StrictJSONError(
            f"non-finite JSON number is forbidden: {value}", "NONFINITE_JSON", "invalid_json"
        )
    return number


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise StrictJSONError(
                f"duplicate JSON object key is forbidden: {key!r}", "DUPLICATE_KEY", "invalid_json"
            )
        result[key] = value
    return result


def loads_json(text: str | bytes, source: str = "<bytes>") -> Any:
    try:
        return json.loads(
            text,
            parse_constant=reject_constant,
            parse_float=finite_json_float,
            object_pairs_hook=reject_duplicate_keys,
        )
    except InputError:
        raise
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        raise StrictJSONError(f"cannot parse JSON {source}: {exc}", "INVALID_JSON", "invalid_json") from exc


def load_json(path: str | Path) -> Any:
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise InputError(f"cannot read JSON {path}: {exc}", "INPUT_READ", "execution_failure") from exc
    return loads_json(data, str(path))


def json_bytes(value: Any, pretty: bool = True) -> bytes:
    if pretty:
        text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    else:
        text = json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    return text.encode("utf-8")


def canonical_bytes(value: Any) -> bytes:
    return json_bytes(value, pretty=False)


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_sha256(value: Any) -> str:
    return digest_bytes(canonical_bytes(value))


def atomic_bytes(path: str | Path, data: bytes, overwrite: bool = True) -> None:
    target = Path(path)
    if target.exists() and not overwrite:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=target.name + ".", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def atomic_json(path: str | Path, value: Any, overwrite: bool = True) -> None:
    atomic_bytes(path, json_bytes(value), overwrite=overwrite)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pointer_escape(token: Any) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def pointer_join(path: str, token: Any) -> str:
    return f"{path}/{pointer_escape(token)}"


def pointer_tokens(pointer: str, allow_append: bool = False) -> list[str]:
    if not isinstance(pointer, str):
        raise InputError("JSON Pointer must be a string", "INVALID_POINTER")
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise InputError(f"JSON Pointer must be empty or start with '/': {pointer!r}", "INVALID_POINTER")
    tokens = []
    for raw in pointer[1:].split("/"):
        for match in re.finditer("~", raw):
            if match.start() + 1 >= len(raw) or raw[match.start() + 1] not in "01":
                raise InputError(f"invalid JSON Pointer escape in {pointer!r}", "INVALID_POINTER")
        token = raw.replace("~1", "/").replace("~0", "~")
        if token == "-" and not allow_append:
            raise InputError(f"'-' is not an evaluable JSON Pointer token: {pointer!r}", "INVALID_POINTER")
        tokens.append(token)
    return tokens


def array_index(token: str, length: int, allow_end: bool = False) -> int:
    if not isinstance(token, str) or not re.fullmatch(r"0|[1-9][0-9]*", token):
        raise InputError(f"invalid array index token: {token!r}", "INVALID_POINTER")
    index = int(token)
    upper = length if allow_end else length - 1
    if index < 0 or index > upper:
        raise InputError(f"array index out of bounds: {token!r}", "INVALID_POINTER")
    return index


def pointer_get(document: Any, pointer: str, default: Any = NO_DEFAULT) -> Any:
    current = document
    try:
        for token in pointer_tokens(pointer):
            if isinstance(current, list):
                current = current[array_index(token, len(current))]
            elif isinstance(current, dict):
                current = current[token]
            else:
                raise KeyError(token)
    except (KeyError, IndexError, TypeError, InputError):
        if default is not NO_DEFAULT:
            return default
        raise InputError(f"JSON pointer not found: {pointer}", "POINTER_NOT_FOUND")
    return current


def change_pointer(path: str) -> str:
    """Explicit legacy dot/slash-path adapter; normalize to a strict JSON Pointer.

    Existing plan-checks used both ``field.child`` and ``field/child``. A
    leading-slash path is instead interpreted solely as RFC 6901. Escapes in
    the legacy form must therefore be written as ~0/~1 just as in a pointer.
    """
    if not isinstance(path, str):
        raise InputError("change path must be a string", "INVALID_POINTER")
    pointer = path if path.startswith("/") or path == "" else "/" + path.replace(".", "/")
    pointer_tokens(pointer)
    return pointer


def schema_kind(contract: Any) -> str:
    if isinstance(contract, dict) and (
        "properties" in contract or "required" in contract
        or contract.get("type") in {"object", "array", "string", "number", "integer", "boolean", "null"}
        or "$schema" in contract or "$defs" in contract or "$ref" in contract
        or any(keyword in contract for keyword in (
            "allOf", "anyOf", "oneOf", "not", "if", "prefixItems", "items", "enum", "const",
            "additionalProperties", "minProperties", "minItems", "minLength", "minimum",
        ))
    ):
        return "json_schema"
    if isinstance(contract, dict) and isinstance(contract.get("fields"), list):
        return "field_list"
    if isinstance(contract, list):
        return "field_list"
    if isinstance(contract, dict):
        return "field_mapping"
    return "unknown"


def local_ref(root: dict[str, Any], ref: str) -> tuple[Any, str]:
    if not isinstance(ref, str) or not ref.startswith("#"):
        raise InputError(f"external or non-fragment reference is unavailable offline: {ref!r}",
                         "UNRESOLVABLE_REFERENCE", "unresolved_reference")
    fragment = unquote(ref[1:])
    if fragment == "":
        return root, ""
    if not fragment.startswith("/"):
        raise InputError(f"anchor/dynamic reference is not resolvable by the local pointer resolver: {ref!r}",
                         "UNRESOLVABLE_REFERENCE", "unresolved_reference")
    try:
        return pointer_get(root, fragment), fragment
    except InputError as exc:
        raise InputError(f"unresolved local reference {ref!r}: {exc}",
                         "UNRESOLVABLE_REFERENCE", "unresolved_reference") from exc


def resolve_ref(schema: Any, root: dict[str, Any]) -> Any:
    """Compatibility resolver for direct local-$ref chains (validation itself handles cycles)."""
    seen: set[str] = set()
    while isinstance(schema, dict) and isinstance(schema.get("$ref"), str):
        ref = schema["$ref"]
        if ref in seen:
            raise InputError(f"cyclic direct $ref chain: {ref}", "UNRESOLVABLE_REFERENCE", "unresolved_reference")
        seen.add(ref)
        schema, _ = local_ref(root, ref)
    return schema


def issue(code: str, message: str, instance_pointer: str = "", schema_pointer: str | None = None,
          keyword: str | None = None, category: str = "instance_error",
          context: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {
        "code": code,
        "category": category,
        "path": instance_pointer,
        "instance_pointer": instance_pointer,
        "message": message,
        "context": context or [],
    }
    if schema_pointer is not None:
        item["schema_pointer"] = schema_pointer
    if keyword is not None:
        item["keyword"] = keyword
    return item


class IssueCollector:
    """Count every issue while retaining a bounded, honestly marked report prefix."""

    def __init__(self, max_errors: int = DEFAULT_MAX_ERRORS):
        self.max_errors = max(1, min(int(max_errors), 1000))
        self.errors: list[dict[str, Any]] = []
        self.total = 0

    def add(self, item: dict[str, Any]) -> None:
        self.total += 1
        if len(self.errors) < self.max_errors:
            self.errors.append(copy.deepcopy(item))

    def extend(self, items: list[dict[str, Any]]) -> None:
        for item in items:
            self.add(item)

    @property
    def truncated(self) -> bool:
        return self.total > len(self.errors)


SUPPORTED_ANNOTATIONS = {
    "title", "description", "default", "examples", "deprecated", "readOnly", "writeOnly",
    "$comment", "$id", "$schema", "$vocabulary", "$defs", "definitions", "format",
}
SUPPORTED_ASSERTIONS = {
    "$ref", "type", "required", "properties", "additionalProperties", "minProperties", "maxProperties",
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength",
    "pattern", "prefixItems", "items", "minItems", "maxItems", "uniqueItems", "enum", "const", "allOf",
    "anyOf", "oneOf", "not", "if", "then", "else",
}
STDLIB_UNSUPPORTED = {
    "$dynamicRef", "$dynamicAnchor", "$recursiveRef", "$recursiveAnchor", "$anchor", "patternProperties",
    "propertyNames", "dependentRequired", "dependentSchemas", "dependencies", "unevaluatedProperties",
    "unevaluatedItems", "contains", "minContains", "maxContains", "contentEncoding", "contentMediaType",
    "contentSchema",
}
KNOWN_VOCABULARIES = {
    "https://json-schema.org/draft/2020-12/vocab/core",
    "https://json-schema.org/draft/2020-12/vocab/applicator",
    "https://json-schema.org/draft/2020-12/vocab/validation",
    "https://json-schema.org/draft/2020-12/vocab/meta-data",
    "https://json-schema.org/draft/2020-12/vocab/format-annotation",
    "https://json-schema.org/draft/2020-12/vocab/format-assertion",
    "https://json-schema.org/draft/2020-12/vocab/content",
}


def _schema_children(schema: dict[str, Any], pointer: str):
    for keyword in ("properties", "$defs", "definitions"):
        group = schema.get(keyword)
        if isinstance(group, dict):
            for key, child in group.items():
                yield child, pointer_join(pointer_join(pointer, keyword), key)
    for keyword in ("prefixItems", "allOf", "anyOf", "oneOf"):
        group = schema.get(keyword)
        if isinstance(group, list):
            for index, child in enumerate(group):
                yield child, pointer_join(pointer_join(pointer, keyword), index)
    for keyword in ("items", "additionalProperties", "not", "if", "then", "else"):
        if keyword in schema:
            yield schema[keyword], pointer_join(pointer, keyword)


def _schema_shape_errors(schema: dict[str, Any], pointer: str, collector: IssueCollector) -> None:
    def shape_error(keyword: str, message: str) -> None:
        collector.add(issue("SCHEMA_ERROR", message, schema_pointer=pointer_join(pointer, keyword),
                            keyword=keyword, category="schema_error"))

    if "type" in schema:
        expected = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        valid = {"object", "array", "string", "number", "integer", "boolean", "null"}
        if not isinstance(schema["type"], (str, list)) or not expected or any(
            not isinstance(item, str) or item not in valid for item in expected
        ) or (isinstance(schema["type"], list) and len(set(schema["type"])) != len(schema["type"])):
            shape_error("type", "type must be a JSON Schema type or a nonempty unique array of types")
    for keyword in ("required",):
        if keyword in schema and (not isinstance(schema[keyword], list) or any(
            not isinstance(item, str) for item in schema[keyword]
        ) or len(set(schema[keyword])) != len(schema[keyword])):
            shape_error(keyword, f"{keyword} must be a unique array of strings")
    for keyword in ("properties", "$defs", "definitions"):
        if keyword in schema and not isinstance(schema[keyword], dict):
            shape_error(keyword, f"{keyword} must be an object")
        elif isinstance(schema.get(keyword), dict):
            for key, child in schema[keyword].items():
                if not isinstance(child, (dict, bool)):
                    collector.add(issue("SCHEMA_ERROR", "child schema must be an object or boolean",
                                        schema_pointer=pointer_join(pointer_join(pointer, keyword), key),
                                        keyword=keyword, category="schema_error"))
    for keyword in ("prefixItems", "allOf", "anyOf", "oneOf"):
        if keyword in schema and (not isinstance(schema[keyword], list) or
                                  (keyword != "prefixItems" and not schema[keyword])):
            shape_error(keyword, f"{keyword} must be a {'nonempty ' if keyword != 'prefixItems' else ''}array")
        elif isinstance(schema.get(keyword), list):
            for index, child in enumerate(schema[keyword]):
                if not isinstance(child, (dict, bool)):
                    shape_error(keyword, f"schema at index {index} must be an object or boolean")
    for keyword in ("minLength", "maxLength", "minItems", "maxItems", "minProperties", "maxProperties"):
        if keyword in schema and (not isinstance(schema[keyword], int) or isinstance(schema[keyword], bool)
                                  or schema[keyword] < 0):
            shape_error(keyword, f"{keyword} must be a nonnegative integer")
    for keyword in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
        if keyword in schema and not is_number(schema[keyword]):
            shape_error(keyword, f"{keyword} must be a finite number")
    if "multipleOf" in schema and (not is_number(schema["multipleOf"]) or
                                   decimal_value(schema["multipleOf"]) <= 0):
        shape_error("multipleOf", "multipleOf must be a finite number greater than zero")
    for keyword in ("uniqueItems",):
        if keyword in schema and not isinstance(schema[keyword], bool):
            shape_error(keyword, f"{keyword} must be boolean")
    if "pattern" in schema:
        if not isinstance(schema["pattern"], str):
            shape_error("pattern", "pattern must be a string")
        else:
            try:
                re.compile(schema["pattern"])
            except re.error as exc:
                shape_error("pattern", f"pattern is not valid for the stdlib regular-expression engine: {exc}")
    if "enum" in schema and (not isinstance(schema["enum"], list) or not schema["enum"]):
        shape_error("enum", "enum must be a nonempty array")
    if "items" in schema and not isinstance(schema["items"], (dict, bool)):
        shape_error("items", "Draft 2020-12 items must be a schema or boolean, not an array")
    if "additionalProperties" in schema and not isinstance(schema["additionalProperties"], (dict, bool)):
        shape_error("additionalProperties", "additionalProperties must be a schema or boolean")
    for keyword in ("not", "if", "then", "else"):
        if keyword in schema and not isinstance(schema[keyword], (dict, bool)):
            shape_error(keyword, f"{keyword} must be a schema or boolean")
    if "format" in schema and not isinstance(schema["format"], str):
        shape_error("format", "format must be a string")


def audit_schema(schema: Any, root: dict[str, Any], backend: str, assert_formats: bool,
                 max_errors: int = DEFAULT_MAX_ERRORS) -> IssueCollector:
    collector = IssueCollector(max_errors)
    seen: set[int] = set()
    state = {"nodes": 0}

    def walk(current: Any, pointer: str) -> None:
        state["nodes"] += 1
        if state["nodes"] > MAX_SCHEMA_NODES:
            collector.add(issue("VALIDATION_BUDGET_EXCEEDED", "schema audit node budget exceeded",
                                schema_pointer=pointer, category="unsupported_feature"))
            return
        if isinstance(current, bool):
            return
        if not isinstance(current, dict):
            collector.add(issue("SCHEMA_ERROR", "schema must be an object or boolean",
                                schema_pointer=pointer, category="schema_error"))
            return
        identity = id(current)
        if identity in seen:
            return
        seen.add(identity)
        if pointer == "" and "$schema" in current:
            dialect = current["$schema"]
            if not isinstance(dialect, str) or dialect.rstrip("#") != DRAFT_202012:
                collector.add(issue("UNSUPPORTED_SCHEMA_FEATURE",
                                    f"only explicit Draft 2020-12 is supported, got {dialect!r}",
                                    schema_pointer="/$schema", keyword="$schema", category="unsupported_feature"))
        if pointer == "" and "$vocabulary" in current:
            vocabulary = current["$vocabulary"]
            if not isinstance(vocabulary, dict):
                collector.add(issue("SCHEMA_ERROR", "$vocabulary must be an object",
                                    schema_pointer="/$vocabulary", keyword="$vocabulary", category="schema_error"))
            else:
                for uri, required in vocabulary.items():
                    if required is True and uri not in KNOWN_VOCABULARIES:
                        collector.add(issue("UNSUPPORTED_SCHEMA_FEATURE", f"required vocabulary is unknown: {uri}",
                                            schema_pointer=pointer_join("/$vocabulary", uri),
                                            keyword="$vocabulary", category="unsupported_feature"))
                    if (required is True and uri == "https://json-schema.org/draft/2020-12/vocab/format-assertion"
                            and (backend == "stdlib" or not assert_formats)):
                        detail = ("stdlib backend cannot assert format vocabulary" if backend == "stdlib" else
                                  "required format-assertion vocabulary needs --assert-formats")
                        collector.add(issue("UNSUPPORTED_SCHEMA_FEATURE", detail,
                                            schema_pointer=pointer_join("/$vocabulary", uri),
                                            keyword="format", category="unsupported_feature"))
        if "$ref" in current:
            ref = current["$ref"]
            if not isinstance(ref, str):
                collector.add(issue("SCHEMA_ERROR", "$ref must be a string", schema_pointer=pointer_join(pointer, "$ref"),
                                    keyword="$ref", category="schema_error"))
            else:
                try:
                    target, target_pointer = local_ref(root, ref)
                    walk(target, target_pointer)
                except InputError as exc:
                    collector.add(issue("UNRESOLVABLE_REFERENCE", str(exc), schema_pointer=pointer_join(pointer, "$ref"),
                                        keyword="$ref", category="unresolved_reference"))
        # Dynamic/recursive references are supported only by jsonschema, but
        # even there no external URI may trigger an implicit offline retrieval.
        if backend == "jsonschema":
            for reference_keyword in ("$dynamicRef", "$recursiveRef"):
                if reference_keyword in current:
                    ref = current[reference_keyword]
                    if not isinstance(ref, str) or not ref.startswith("#"):
                        collector.add(issue("UNRESOLVABLE_REFERENCE",
                                            f"external {reference_keyword} is unavailable offline: {ref!r}",
                                            schema_pointer=pointer_join(pointer, reference_keyword),
                                            keyword=reference_keyword, category="unresolved_reference"))
        if backend == "stdlib":
            for keyword in sorted(STDLIB_UNSUPPORTED & set(current)):
                collector.add(issue("UNSUPPORTED_SCHEMA_FEATURE", f"stdlib backend does not implement {keyword}",
                                    schema_pointer=pointer_join(pointer, keyword), keyword=keyword,
                                    category="unsupported_feature"))
            if assert_formats and "format" in current:
                collector.add(issue("UNSUPPORTED_SCHEMA_FEATURE", "stdlib format support is annotation-only",
                                    schema_pointer=pointer_join(pointer, "format"), keyword="format",
                                    category="unsupported_feature"))
            for keyword in current:
                if (keyword not in SUPPORTED_ASSERTIONS and keyword not in SUPPORTED_ANNOTATIONS
                        and not keyword.startswith("x-")):
                    collector.add(issue("UNSUPPORTED_SCHEMA_FEATURE",
                                        f"unrecognized keyword is not assumed harmless: {keyword}",
                                        schema_pointer=pointer_join(pointer, keyword), keyword=keyword,
                                        category="unsupported_feature"))
        _schema_shape_errors(current, pointer, collector)
        for child, child_pointer in _schema_children(current, pointer):
            walk(child, child_pointer)

    walk(schema, "")
    return collector


def type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "number":
        return is_number(value)
    if expected == "integer":
        return is_number(value) and (isinstance(value, int) or float(value).is_integer())
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return False


def is_number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and (not isinstance(value, float) or math.isfinite(value)))


def schema_equal(left: Any, right: Any) -> bool:
    """JSON Schema value equality: bool is not numeric; numerically equal numbers compare equal."""
    if is_number(left) and is_number(right):
        try:
            return decimal_value(left) == decimal_value(right)
        except InputError:
            return False
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(schema_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return set(left) == set(right) and all(schema_equal(left[key], right[key]) for key in left)
    return left == right


def exact_equal(left: Any, right: Any) -> bool:
    """Type- and structure-sensitive equality for delta guards and replay."""
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(exact_equal(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return set(left) == set(right) and all(exact_equal(left[key], right[key]) for key in left)
    return left == right


def _subschema_valid(value: Any, schema: Any, root: dict[str, Any], path: str, schema_path: str,
                     state: dict[str, Any], active: set[tuple[int, int]], max_errors: int):
    collector = IssueCollector(min(max_errors, 50))
    _stdlib_validate(value, schema, root, path, schema_path, collector, state, set(active), 0)
    return collector.total == 0, collector.errors


def _stdlib_validate(value: Any, schema: Any, root: dict[str, Any], path: str, schema_path: str,
                     collector: IssueCollector, state: dict[str, Any], active: set[tuple[int, int]],
                     depth: int) -> None:
    state["nodes"] = state.get("nodes", 0) + 1
    if depth > MAX_DEPTH or state["nodes"] > MAX_SCHEMA_NODES:
        collector.add(issue("VALIDATION_BUDGET_EXCEEDED", "instance/schema validation budget exceeded",
                            path, schema_path, category="unsupported_feature"))
        return
    if schema is True:
        return
    if schema is False:
        collector.add(issue("FALSE_SCHEMA", "boolean false schema rejects every value", path, schema_path,
                            category="instance_error"))
        return
    if not isinstance(schema, dict):
        collector.add(issue("SCHEMA_ERROR", "schema must be an object or boolean", path, schema_path,
                            category="schema_error"))
        return
    # A recursive schema applied again to the exact same instance node is a
    # coinductive cycle, not a new assertion pass. Child calls receive a copy
    # of this active set, so sibling branches remain independent.
    pair = (id(schema), id(value))
    if pair in active:
        return
    active.add(pair)
    if "$ref" in schema and isinstance(schema["$ref"], str):
        try:
            target, target_path = local_ref(root, schema["$ref"])
            _stdlib_validate(value, target, root, path, target_path, collector, state, active, depth + 1)
        except InputError as exc:
            collector.add(issue("UNRESOLVABLE_REFERENCE", str(exc), path, pointer_join(schema_path, "$ref"),
                                "$ref", "unresolved_reference"))

    for keyword, branches in (("allOf", schema.get("allOf", [])),):
        for index, child in enumerate(branches if isinstance(branches, list) else []):
            _stdlib_validate(value, child, root, path, pointer_join(pointer_join(schema_path, keyword), index),
                             collector, state, set(active), depth + 1)
    if isinstance(schema.get("anyOf"), list):
        outcomes = [_subschema_valid(value, child, root, path, pointer_join(pointer_join(schema_path, "anyOf"), i),
                                     state, active, collector.max_errors)
                    for i, child in enumerate(schema["anyOf"])]
        if not any(valid for valid, _ in outcomes):
            context = [entry for _, errors in outcomes for entry in errors[:10]][:50]
            item = issue("ANY_OF", "value does not match any anyOf branch", path,
                         pointer_join(schema_path, "anyOf"), "anyOf", context=context)
            item["context_truncated"] = sum(min(len(errors), 10) for _, errors in outcomes) > len(context)
            collector.add(item)
    if isinstance(schema.get("oneOf"), list):
        outcomes = [_subschema_valid(value, child, root, path, pointer_join(pointer_join(schema_path, "oneOf"), i),
                                     state, active, collector.max_errors)
                    for i, child in enumerate(schema["oneOf"])]
        if sum(1 for valid, _ in outcomes if valid) != 1:
            context = [entry for _, errors in outcomes for entry in errors[:10]][:50]
            item = issue("ONE_OF", "value must match exactly one oneOf branch", path,
                         pointer_join(schema_path, "oneOf"), "oneOf", context=context)
            item["context_truncated"] = sum(min(len(errors), 10) for _, errors in outcomes) > len(context)
            collector.add(item)
    if "not" in schema:
        valid, _ = _subschema_valid(value, schema["not"], root, path, pointer_join(schema_path, "not"),
                                    state, active, collector.max_errors)
        if valid:
            collector.add(issue("NOT", "value matches forbidden not schema", path, pointer_join(schema_path, "not"), "not"))
    if "if" in schema:
        condition, _ = _subschema_valid(value, schema["if"], root, path, pointer_join(schema_path, "if"),
                                        state, active, collector.max_errors)
        selected = "then" if condition else "else"
        if selected in schema:
            _stdlib_validate(value, schema[selected], root, path, pointer_join(schema_path, selected),
                             collector, state, set(active), depth + 1)

    if "const" in schema and not schema_equal(value, schema["const"]):
        collector.add(issue("CONST", "value differs from const", path, pointer_join(schema_path, "const"), "const"))
    if "enum" in schema and isinstance(schema["enum"], list) and not any(
        schema_equal(value, option) for option in schema["enum"]
    ):
        collector.add(issue("ENUM", "value is not in enum", path, pointer_join(schema_path, "enum"), "enum"))
    expected = schema.get("type")
    expected_types = expected if isinstance(expected, list) else [expected] if expected else []
    if expected_types and not any(isinstance(item, str) and type_matches(value, item) for item in expected_types):
        collector.add(issue("TYPE", f"expected {expected_types}", path, pointer_join(schema_path, "type"), "type"))
        return

    if is_number(value):
        number = decimal_value(value)
        for keyword, passed in (
            ("minimum", "minimum" not in schema or number >= decimal_value(schema["minimum"])),
            ("maximum", "maximum" not in schema or number <= decimal_value(schema["maximum"])),
            ("exclusiveMinimum", "exclusiveMinimum" not in schema or number > decimal_value(schema["exclusiveMinimum"])),
            ("exclusiveMaximum", "exclusiveMaximum" not in schema or number < decimal_value(schema["exclusiveMaximum"])),
        ):
            if not passed:
                collector.add(issue(keyword.upper(), f"numeric bound {keyword} failed", path,
                                    pointer_join(schema_path, keyword), keyword))
        if "multipleOf" in schema and is_number(schema["multipleOf"]):
            divisor = decimal_value(schema["multipleOf"])
            try:
                integral = divisor > 0 and (number / divisor) == (number / divisor).to_integral_value()
            except DecimalException:
                integral = False
            if not integral:
                collector.add(issue("MULTIPLE_OF", f"value is not a multiple of {divisor}", path,
                                    pointer_join(schema_path, "multipleOf"), "multipleOf"))

    if isinstance(value, str):
        if "minLength" in schema and isinstance(schema["minLength"], int) and len(value) < schema["minLength"]:
            collector.add(issue("MIN_LENGTH", "string is shorter than minLength", path,
                                pointer_join(schema_path, "minLength"), "minLength"))
        if "maxLength" in schema and isinstance(schema["maxLength"], int) and len(value) > schema["maxLength"]:
            collector.add(issue("MAX_LENGTH", "string is longer than maxLength", path,
                                pointer_join(schema_path, "maxLength"), "maxLength"))
        if isinstance(schema.get("pattern"), str):
            try:
                matched = re.search(schema["pattern"], value) is not None
            except re.error:
                matched = False
            if not matched:
                collector.add(issue("PATTERN", "string does not match pattern", path,
                                    pointer_join(schema_path, "pattern"), "pattern"))

    if isinstance(value, list):
        if "minItems" in schema and isinstance(schema["minItems"], int) and len(value) < schema["minItems"]:
            collector.add(issue("MIN_ITEMS", "too few items", path, pointer_join(schema_path, "minItems"), "minItems"))
        if "maxItems" in schema and isinstance(schema["maxItems"], int) and len(value) > schema["maxItems"]:
            collector.add(issue("MAX_ITEMS", "too many items", path, pointer_join(schema_path, "maxItems"), "maxItems"))
        prefix = schema.get("prefixItems", [])
        if isinstance(prefix, list):
            for index, child in enumerate(prefix[:len(value)]):
                _stdlib_validate(value[index], child, root, pointer_join(path, index),
                                 pointer_join(pointer_join(schema_path, "prefixItems"), index),
                                 collector, state, set(active), depth + 1)
        start = len(prefix) if isinstance(prefix, list) else 0
        if "items" in schema:
            for index in range(start, len(value)):
                _stdlib_validate(value[index], schema["items"], root, pointer_join(path, index),
                                 pointer_join(schema_path, "items"), collector, state, set(active), depth + 1)
        if schema.get("uniqueItems") is True:
            comparisons = 0
            exhausted = False
            for left in range(len(value)):
                duplicate = None
                for right in range(left + 1, len(value)):
                    comparisons += 1
                    if comparisons > MAX_SCHEMA_NODES:
                        collector.add(issue("VALIDATION_BUDGET_EXCEEDED", "uniqueItems comparison budget exceeded",
                                            path, pointer_join(schema_path, "uniqueItems"), "uniqueItems",
                                            "unsupported_feature"))
                        exhausted = True
                        break
                    if schema_equal(value[left], value[right]):
                        duplicate = right
                        break
                if duplicate is not None:
                    collector.add(issue("UNIQUE_ITEMS", f"array items {left} and {duplicate} are not unique",
                                        pointer_join(path, duplicate), pointer_join(schema_path, "uniqueItems"),
                                        "uniqueItems"))
                if exhausted:
                    break

    if isinstance(value, dict):
        if "minProperties" in schema and isinstance(schema["minProperties"], int) and len(value) < schema["minProperties"]:
            collector.add(issue("MIN_PROPERTIES", "too few object properties", path,
                                pointer_join(schema_path, "minProperties"), "minProperties"))
        if "maxProperties" in schema and isinstance(schema["maxProperties"], int) and len(value) > schema["maxProperties"]:
            collector.add(issue("MAX_PROPERTIES", "too many object properties", path,
                                pointer_join(schema_path, "maxProperties"), "maxProperties"))
        required = schema.get("required", [])
        if isinstance(required, list):
            for key in required:
                if isinstance(key, str) and key not in value:
                    collector.add(issue("REQUIRED", "required field missing", pointer_join(path, key),
                                        pointer_join(schema_path, "required"), "required"))
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            properties = {}
        for key, child in value.items():
            if key in properties:
                _stdlib_validate(child, properties[key], root, pointer_join(path, key),
                                 pointer_join(pointer_join(schema_path, "properties"), key),
                                 collector, state, set(active), depth + 1)
            elif "additionalProperties" in schema:
                additional = schema["additionalProperties"]
                if additional is False:
                    collector.add(issue("ADDITIONAL_PROPERTIES", "additional field forbidden", pointer_join(path, key),
                                        pointer_join(schema_path, "additionalProperties"), "additionalProperties"))
                elif additional is not True:
                    _stdlib_validate(child, additional, root, pointer_join(path, key),
                                     pointer_join(schema_path, "additionalProperties"),
                                     collector, state, set(active), depth + 1)


def validate_schema(value: Any, schema: Any, root: dict[str, Any], path: str = "") -> list[dict[str, Any]]:
    """Compatibility entry point: run the stdlib subset with a bounded error list."""
    collector = IssueCollector(DEFAULT_MAX_ERRORS)
    audit = audit_schema(schema, root, "stdlib", False)
    collector.extend(audit.errors)
    if audit.total == 0:
        _stdlib_validate(value, schema, root, path, "", collector, {"nodes": 0}, set(), 0)
    return collector.errors


def backend_information(requested: str) -> dict[str, Any]:
    info: dict[str, Any] = {
        "requested": requested,
        "selected": None,
        "available": {"stdlib": True, "jsonschema": False},
        "jsonschema_version": None,
        "validator": None,
        "dialect": DRAFT_202012,
        "schema_checked": False,
        "format_assertion": {"requested": False, "enabled": False, "state": "annotation_only"},
        "offline_references": "local JSON Pointer fragments only",
        "limitations": ["Schema validity establishes artifact validity only, not scientific feasibility or release readiness."],
    }
    # Discovery is always honest; import/selection still depends on the request.
    found = importlib.util.find_spec("jsonschema") is not None
    info["available"]["jsonschema"] = found
    if found:
        try:
            info["jsonschema_version"] = importlib.metadata.version("jsonschema")
        except importlib.metadata.PackageNotFoundError:
            info["jsonschema_version"] = "unknown"
    if requested in {"auto", "jsonschema"}:
        if found:
            info["selected"] = "jsonschema"
        elif requested == "auto":
            info["selected"] = "stdlib"
            info["limitations"].append("jsonschema is not installed; selected the declared stdlib subset without installation.")
        else:
            info["selected"] = "jsonschema"
    else:
        info["selected"] = "stdlib"
    if info["selected"] == "jsonschema" and info["available"]["jsonschema"]:
        info["validator"] = "Draft202012Validator"
    elif info["selected"] == "stdlib":
        info["validator"] = "stdlib-draft202012-subset"
        info["limitations"].extend([
            "Python re approximates, but is not identical to, ECMA-262 regular expressions.",
            "The stdlib subset excludes dynamic/external references, content assertions, patternProperties, dependencies, contains, and unevaluated keywords.",
        ])
    return info


def _jsonschema_issue(error: Any, depth: int = 0, budget: list[int] | None = None) -> dict[str, Any]:
    instance_pointer = ""
    for token in getattr(error, "absolute_path", []):
        instance_pointer = pointer_join(instance_pointer, token)
    schema_pointer = ""
    for token in getattr(error, "absolute_schema_path", []):
        schema_pointer = pointer_join(schema_pointer, token)
    keyword = str(getattr(error, "validator", "validation"))
    budget = budget if budget is not None else [50]
    raw_context = list(getattr(error, "context", []))
    context = []
    if depth < 4:
        for child in raw_context:
            if budget[0] <= 0:
                break
            budget[0] -= 1
            context.append(_jsonschema_issue(child, depth + 1, budget))
    item = issue("SCHEMA_VALIDATION", str(getattr(error, "message", error)), instance_pointer,
                 schema_pointer, keyword, "instance_error", context)
    item["context_truncated"] = len(context) < len(raw_context) or depth >= 4 and bool(raw_context)
    return item


def validate_with_backend(value: Any, schema: Any, requested: str, assert_formats: bool,
                          max_errors: int) -> tuple[IssueCollector, dict[str, Any]]:
    info = backend_information(requested)
    info["format_assertion"]["requested"] = bool(assert_formats)
    collector = IssueCollector(max_errors)
    selected = info["selected"]
    if selected == "jsonschema" and not info["available"]["jsonschema"]:
        collector.add(issue("BACKEND_UNAVAILABLE", "jsonschema backend requested but package is not installed; no installation attempted",
                            category="execution_failure"))
        return collector, info
    if selected == "jsonschema" and assert_formats:
        info["format_assertion"].update(enabled=True, state="asserted")
    elif assert_formats:
        info["format_assertion"]["state"] = "requested_but_unsupported"
    audit = audit_schema(schema, schema, selected or "stdlib", assert_formats, max_errors)
    collector.extend(audit.errors)
    info["schema_checked"] = True
    if collector.total:
        return collector, info
    if selected == "jsonschema":
        try:
            module = importlib.import_module("jsonschema")
            validator_class = module.Draft202012Validator
            validator_class.check_schema(schema)
            checker = module.FormatChecker() if assert_formats else None
            validator = validator_class(schema, format_checker=checker)
            errors = sorted(
                validator.iter_errors(value),
                key=lambda item: ("".join(pointer_join("", token) for token in item.absolute_path),
                                  "".join(pointer_join("", token) for token in item.absolute_schema_path)),
            )
            for validation_error in errors:
                collector.add(_jsonschema_issue(validation_error))
        except Exception as exc:  # optional third-party exceptions are converted, never swallowed as a pass
            name = type(exc).__name__
            if name in {"SchemaError"}:
                code, category = "SCHEMA_ERROR", "schema_error"
            elif any(token in name for token in ("Unresolvable", "PointerToNowhere", "ReferencingError", "NoSuchResource")):
                code, category = "UNRESOLVABLE_REFERENCE", "unresolved_reference"
            else:
                code, category = "VALIDATION_EXECUTION", "execution_failure"
            collector.add(issue(code, f"jsonschema {name}: {exc}", category=category))
    else:
        _stdlib_validate(value, schema, schema, "", "", collector, {"nodes": 0}, set(), 0)
    return collector, info


def scaffold_schema(schema: Any, root: dict[str, Any], depth: int = 0) -> Any:
    state = {"nodes": 0}
    return _scaffold_schema(schema, root, state, set(), depth)


def _merge_scaffold(base: Any, overlay: Any) -> Any:
    if isinstance(base, dict) and isinstance(overlay, dict):
        result = copy.deepcopy(base)
        for key, value in overlay.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = _merge_scaffold(result[key], value)
            else:
                result[key] = copy.deepcopy(value)
        return result
    return copy.deepcopy(overlay)


def _scaffold_schema(schema: Any, root: dict[str, Any], state: dict[str, int],
                     active_refs: set[str], depth: int) -> Any:
    state["nodes"] += 1
    if depth > MAX_SCAFFOLD_DEPTH or state["nodes"] > MAX_SCAFFOLD_NODES:
        raise InputError("schema scaffold depth/node budget exceeded", "SCAFFOLD_BUDGET")
    if schema is True:
        return None
    if schema is False or not isinstance(schema, dict):
        return None
    if "$ref" in schema:
        ref = schema["$ref"]
        target, _ = local_ref(root, ref)
        if ref in active_refs:
            return None  # recursive placeholders stop at the currently known boundary
        active_refs.add(ref)
        base = _scaffold_schema(target, root, state, active_refs, depth + 1)
        active_refs.discard(ref)
        # Retain Draft 2020-12 assertion siblings, but do not mistake $defs,
        # dialect declarations, or annotations for a second scaffold schema.
        siblings = {key: copy.deepcopy(value) for key, value in schema.items()
                    if key != "$ref" and key in SUPPORTED_ASSERTIONS}
        if siblings:
            overlay = _scaffold_schema(siblings, root, state, active_refs, depth + 1)
            value_producing = {"const", "default", "type", "properties", "prefixItems", "items",
                               "allOf", "anyOf", "oneOf"}
            if overlay is None and isinstance(base, dict) and not (value_producing & set(siblings)):
                return base  # assertion-only siblings do not erase an object scaffold
            return _merge_scaffold(base, overlay)
        return base
    if "const" in schema:
        return copy.deepcopy(schema["const"])
    if "default" in schema:
        return copy.deepcopy(schema["default"])
    for keyword in ("allOf", "anyOf", "oneOf"):
        branches = schema.get(keyword)
        if isinstance(branches, list) and branches:
            selected = branches if keyword == "allOf" else branches[:1]
            result: Any = MISSING
            for child in selected:
                part = _scaffold_schema(child, root, state, active_refs, depth + 1)
                if result is MISSING:
                    result = part
                elif part is None and isinstance(result, dict):
                    result = result  # assertion-only allOf branch
                elif result is None and isinstance(part, dict):
                    result = part
                else:
                    result = _merge_scaffold(result, part)
            if result is not MISSING:
                return result
    kinds = schema.get("type")
    kind = kinds[0] if isinstance(kinds, list) and kinds else kinds
    if kind == "object" or "properties" in schema:
        required = set(schema.get("required", []))
        result: dict[str, Any] = {}
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for key, child in properties.items():
                if key in required:
                    result[key] = _scaffold_schema(child, root, state, active_refs, depth + 1)
        return result
    if kind == "array" or "prefixItems" in schema or "items" in schema:
        prefix = schema.get("prefixItems", []) if isinstance(schema.get("prefixItems", []), list) else []
        minimum = schema.get("minItems", 0)
        count = max(len(prefix), minimum if isinstance(minimum, int) and not isinstance(minimum, bool) else 0)
        if count > MAX_SCAFFOLD_ITEMS:
            raise InputError(f"scaffold array size {count} exceeds {MAX_SCAFFOLD_ITEMS}", "SCAFFOLD_BUDGET")
        result = []
        for index in range(count):
            child = prefix[index] if index < len(prefix) else schema.get("items", True)
            result.append(_scaffold_schema(child, root, state, active_refs, depth + 1))
        return result
    return None


def field_specs(contract: Any) -> list[dict[str, Any]]:
    raw = contract.get("fields", []) if isinstance(contract, dict) else contract
    if isinstance(raw, dict):
        raw = [{"name": key, **(value if isinstance(value, dict) else {"type": value})}
               for key, value in raw.items()]
    specs = []
    for item in raw or []:
        if isinstance(item, str):
            specs.append({"name": item, "required": True})
        elif isinstance(item, dict) and ("name" in item or "path" in item or "field" in item):
            specs.append(item)
    return specs


def spec_path(spec: dict[str, Any]) -> str:
    return str(spec.get("path", spec.get("name", spec.get("field", ""))))


def spec_pointer(spec: dict[str, Any]) -> str:
    path = spec_path(spec)
    if "path" in spec and path.startswith("/"):
        pointer_tokens(path)
        return path
    # Explicit paths may use '/' or '.' as nesting separators. A declarative
    # field *name* is a literal key except for the documented dot-path adapter;
    # in particular, slashes and tildes in names must be escaped, not reinterpreted.
    separator = r"[./]" if "path" in spec else r"[.]"
    return "/" + "/".join(pointer_escape(part) for part in re.split(separator, path) if part != "")


def child_specs(spec: dict[str, Any]) -> list[dict[str, Any]]:
    raw = spec.get("fields", spec.get("children", spec.get("properties", [])))
    return field_specs(raw)


def _relative_spec_pointer(spec: dict[str, Any]) -> tuple[str, bool]:
    path = spec_path(spec)
    explicit_absolute = "path" in spec and path.startswith("/")
    if explicit_absolute:
        pointer_tokens(path)
        return path, True
    return spec_pointer(spec), False


def scaffold_field_value(spec: dict[str, Any], depth: int = 0, state: dict[str, int] | None = None) -> Any:
    state = state if state is not None else {"nodes": 0}
    state["nodes"] += 1
    if depth > MAX_SCAFFOLD_DEPTH or state["nodes"] > MAX_SCAFFOLD_NODES:
        raise InputError("declarative field scaffold budget exceeded", "SCAFFOLD_BUDGET")
    if "const" in spec:
        return copy.deepcopy(spec["const"])
    if "default" in spec:
        return copy.deepcopy(spec["default"])
    children = child_specs(spec)
    kind = spec.get("type")
    if kind == "array" or "items" in spec:
        item_spec = spec.get("items")
        count = spec.get("scaffold_items", spec.get("minItems", 0))
        if not isinstance(count, int) or isinstance(count, bool) or count < 0 or count > MAX_SCAFFOLD_ITEMS:
            raise InputError(f"declarative scaffold_items must be an integer from 0 to {MAX_SCAFFOLD_ITEMS}",
                             "SCAFFOLD_BUDGET")
        output = []
        for _ in range(count):
            if isinstance(item_spec, dict):
                output.append(scaffold_field_value(item_spec, depth + 1, state))
            elif children:
                output.append(scaffold_field_value({"type": "object", "fields": children}, depth + 1, state))
            else:
                output.append(None)
        return output
    if kind == "object" or children:
        output: dict[str, Any] = {}
        for child in children:
            if child.get("required", True) is False:
                continue
            path = spec_path(child)
            if "path" in child or "." in path:
                # Nested explicit paths remain relative inside this local child scaffold.
                relative, _ = _relative_spec_pointer(child)
                tokens = pointer_tokens(relative)
            else:
                tokens = [path]
            if not tokens:
                continue
            target = output
            for token in tokens[:-1]:
                if token not in target:
                    target[token] = {}
                target = target[token]
            target[tokens[-1]] = scaffold_field_value(child, depth + 1, state)
        return output
    return None


def scaffold_contract(contract: Any) -> Any:
    kind = schema_kind(contract)
    if kind == "json_schema":
        return scaffold_schema(contract, contract)
    if kind == "field_mapping" and "fields" not in contract:
        contract = [{"name": key, **(value if isinstance(value, dict) else {"type": value})}
                    for key, value in contract.items()]
    result: dict[str, Any] = {}
    state = {"nodes": 0}
    for spec in field_specs(contract):
        if spec.get("required", True) is False:
            continue
        pointer = spec_pointer(spec)
        tokens = pointer_tokens(pointer)
        if not tokens:
            continue
        target: dict[str, Any] = result
        for token in tokens[:-1]:
            if token not in target:
                target[token] = {}
            if not isinstance(target[token], dict):
                raise InputError(f"declarative scaffold path collides with a scalar: {pointer}", "SCAFFOLD_PATH")
            target = target[token]
        target[tokens[-1]] = scaffold_field_value(spec, state=state)
    return result


def validate_fields(result: Any, contract: Any) -> list[dict[str, Any]]:
    collector = IssueCollector(DEFAULT_MAX_ERRORS)
    if isinstance(contract, dict) and "fields" not in contract and schema_kind(contract) == "field_mapping":
        contract = [{"name": key, **(value if isinstance(value, dict) else {"type": value})}
                    for key, value in contract.items()]

    def validate_present(spec: dict[str, Any], value: Any, pointer: str, depth: int) -> None:
        if depth > MAX_SCAFFOLD_DEPTH:
            collector.add(issue("VALIDATION_BUDGET_EXCEEDED", "declarative field depth budget exceeded",
                                pointer, category="unsupported_feature"))
            return
        expected = spec.get("type")
        if isinstance(expected, str) and not type_matches(value, expected):
            collector.add(issue("TYPE", f"expected {expected}", pointer))
            return
        if "const" in spec and not schema_equal(value, spec["const"]):
            collector.add(issue("CONST", "value differs from const", pointer))
        if "enum" in spec and isinstance(spec["enum"], list) and not any(
            schema_equal(value, option) for option in spec["enum"]
        ):
            collector.add(issue("ENUM", "value is not in enum", pointer))
        children = child_specs(spec)
        if children:
            if isinstance(value, list):
                for index, item in enumerate(value):
                    walk(children, pointer_join(pointer, index), depth + 1)
            elif isinstance(value, dict):
                walk(children, pointer, depth + 1)
        item_spec = spec.get("items")
        if isinstance(item_spec, dict) and isinstance(value, list):
            for index, item in enumerate(value):
                validate_present(item_spec, item, pointer_join(pointer, index), depth + 1)

    def walk(specs: list[dict[str, Any]], base: str, depth: int) -> None:
        if depth > MAX_SCAFFOLD_DEPTH:
            collector.add(issue("VALIDATION_BUDGET_EXCEEDED", "declarative field depth budget exceeded",
                                base, category="unsupported_feature"))
            return
        for spec in specs:
            relative, explicit_absolute = _relative_spec_pointer(spec)
            pointer = relative if explicit_absolute or not base else base + relative
            value = pointer_get(result, pointer, MISSING)
            required = spec.get("required", True) is not False
            if value is MISSING:
                if required:
                    collector.add(issue("REQUIRED", "required field missing", pointer))
                continue
            validate_present(spec, value, pointer, depth)

    walk(field_specs(contract), "", 0)
    return collector.errors


def _partial_status_allowed(schema: Any) -> bool:
    if schema is True:
        return True
    if not isinstance(schema, dict):
        return False
    if "const" in schema:
        return schema_equal(schema["const"], "partial")
    if isinstance(schema.get("enum"), list):
        return any(schema_equal(item, "partial") for item in schema["enum"])
    kinds = schema.get("type")
    return kinds == "string" or (isinstance(kinds, list) and "string" in kinds)


def _contract_status_schema(contract: Any) -> Any:
    if schema_kind(contract) == "json_schema" and isinstance(contract, dict):
        return contract.get("properties", {}).get("status", MISSING)
    for spec in field_specs(contract):
        if spec_pointer(spec) == "/status":
            return spec
    return MISSING


def command_init(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    if not isinstance(case, dict) or "case_id" not in case or "output_contract" not in case:
        raise InputError("case must be an object containing case_id and output_contract")
    contract = case["output_contract"]
    result = scaffold_contract(contract)
    if not isinstance(result, dict):
        raise InputError("top-level result scaffold is not an object; inspect the contract manually")
    result["case_id"] = copy.deepcopy(case["case_id"])
    status_schema = _contract_status_schema(contract)
    if result.get("status", MISSING) is None and _partial_status_allowed(status_schema):
        result["status"] = "partial"
    manifest = {
        "schema_version": "plan-workbench-manifest/v1",
        "tool_version": VERSION,
        "case_id": case["case_id"],
        "case_id_type": type(case["case_id"]).__name__,
        "contract_kind": schema_kind(contract),
        "task_path": str(args.task) if args.task else None,
        "top_level_case_keys": sorted(case.keys()),
        "input_files": [],
        "warning": "Scaffold values are unresolved placeholders, not scientific content; required non-nullable numeric/object fields may remain contract-invalid until populated from the case.",
    }
    input_root = Path(args.case).resolve().parent
    work_root = Path(args.work).resolve()
    output_path = Path(args.output).resolve()
    manifest_path = work_root / "input_manifest.json"
    exclude_work_subtree = work_root != input_root and input_root in work_root.parents
    previous_paths: list[Path] | None = None
    if manifest_path.is_file() and not args.rescan_inputs:
        try:
            previous = load_json(manifest_path)
            if exact_equal(previous.get("case_id"), case["case_id"]) and previous.get("task_path") == manifest["task_path"]:
                previous_paths = [Path(item["path"]) for item in previous.get("input_files", []) if isinstance(item, dict) and "path" in item]
        except (InputError, OSError, ValueError, TypeError):
            previous_paths = None
    candidates = previous_paths if previous_paths is not None else sorted(input_root.rglob("*"))
    for path in candidates:
        if not path.is_file() or path.is_symlink():
            if previous_paths is not None:
                raise InputError(f"previously inventoried input is unavailable: {path}", "INPUT_MISSING")
            continue
        resolved = path.resolve()
        if resolved in (output_path, manifest_path) or (exclude_work_subtree and work_root in resolved.parents):
            continue
        manifest["input_files"].append({"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)})
    atomic_json(manifest_path, manifest)
    atomic_json(args.output, result, overwrite=False)
    atomic_json(Path(args.work) / "result.scaffold.json", result)
    print(json.dumps({"status": "initialized", "contract_kind": manifest["contract_kind"],
                      "output": str(args.output), "manifest": str(Path(args.work) / "input_manifest.json")},
                     ensure_ascii=False))
    return 0


def decimal_value(value: Any) -> Decimal:
    if value is None or isinstance(value, bool):
        raise InputError(f"not a numeric operand: {value!r}")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise InputError(f"not a decimal operand: {value!r}") from exc
    if not number.is_finite():
        raise InputError("non-finite arithmetic operand")
    return number


def time_value(value: Any) -> Any:
    """Return Decimal for numeric times or datetime for ISO-8601 strings."""
    try:
        return decimal_value(value)
    except InputError:
        if not isinstance(value, str):
            raise
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise InputError(f"time must be numeric in a common unit or ISO-8601: {value!r}") from exc


def evaluate_expression(expression: Any, result: Any) -> Decimal:
    if not isinstance(expression, dict):
        return decimal_value(expression)
    if "pointer" in expression:
        return decimal_value(pointer_get(result, expression["pointer"]))
    if "value" in expression:
        return decimal_value(expression["value"])
    operation = expression.get("operation")
    operands = expression.get("operands", [])
    values = [evaluate_expression(item, result) for item in operands]
    if operation in {"add", "sum"}:
        output = sum(values, Decimal(0))
    elif operation == "subtract":
        if not values:
            raise InputError("subtract requires an operand")
        output = values[0] - sum(values[1:], Decimal(0))
    elif operation in {"multiply", "product"}:
        output = Decimal(1)
        for value in values:
            output *= value
    elif operation == "divide":
        if len(values) != 2 or values[1] == 0:
            raise InputError("divide requires two operands and a nonzero divisor")
        output = values[0] / values[1]
    elif operation == "ceil_div":
        if len(values) != 2 or values[1] <= 0:
            raise InputError("ceil_div requires two operands and a positive divisor")
        output = (values[0] / values[1]).to_integral_value(rounding=ROUND_CEILING)
    elif operation == "ceil":
        if len(values) != 1:
            raise InputError("ceil requires one operand")
        output = values[0].to_integral_value(rounding=ROUND_CEILING)
    elif operation == "floor":
        if len(values) != 1:
            raise InputError("floor requires one operand")
        output = values[0].to_integral_value(rounding=ROUND_FLOOR)
    elif operation in {"min", "max"}:
        if not values:
            raise InputError(f"{operation} requires operands")
        output = min(values) if operation == "min" else max(values)
    elif operation == "round":
        if len(values) != 1:
            raise InputError("round requires one operand")
        rounding = {"ceiling": ROUND_CEILING, "floor": ROUND_FLOOR,
                    "half_up": ROUND_HALF_UP}.get(expression.get("rounding", "half_up"))
        if rounding is None:
            raise InputError(f"unsupported rounding mode: {expression.get('rounding')}")
        output = values[0].quantize(Decimal(str(expression.get("quantum", "1"))), rounding=rounding)
    else:
        raise InputError(f"unsupported arithmetic operation: {operation}")
    if not output.is_finite():
        raise InputError("non-finite arithmetic result")
    return output


def error(check_id: str, code: str, message: str, path: str | None = None) -> dict[str, Any]:
    item = {"code": code, "check_id": check_id, "message": message, "category": "semantic_error", "context": []}
    if path is not None:
        item["path"] = path
        item["instance_pointer"] = path
    return item


def normalized_text(value: Any) -> str:
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return re.sub(r"\s+", " ", value).strip()


def domain_equal(selected: Any, allowed: Any, conversions: list[dict[str, Any]]) -> bool:
    if isinstance(selected, dict) and isinstance(allowed, dict) and "value" in selected and "value" in allowed:
        selected_unit = selected.get("unit")
        allowed_unit = allowed.get("unit")
        factor = Decimal(1)
        if selected_unit != allowed_unit:
            match = next((item for item in conversions
                          if item.get("from") == selected_unit and item.get("to") == allowed_unit), None)
            if match is None:
                return False
            factor = decimal_value(match["factor"])
        if selected_unit == allowed_unit:
            return domain_equal(selected["value"], allowed["value"], [])
        return decimal_value(selected["value"]) * factor == decimal_value(allowed["value"])
    if is_number(selected) and is_number(allowed):
        return decimal_value(selected) == decimal_value(allowed)
    if isinstance(selected, list) and isinstance(allowed, list):
        return len(selected) == len(allowed) and all(domain_equal(a, b, conversions) for a, b in zip(selected, allowed))
    return type(selected) is type(allowed) and selected == allowed


def _operation_for(before: Any, after: Any) -> str:
    if before is MISSING:
        return "add"
    if after is MISSING:
        return "remove"
    return "replace"


def normalize_change_entry(entry: Any, parent: dict[str, Any], child: dict[str, Any]) -> dict[str, Any]:
    """Normalize by a validated pointer; never hash a dict-valued change entry."""
    if isinstance(entry, str):
        pointer = change_pointer(entry)
        normalized: dict[str, Any] = {"path": pointer}
    elif isinstance(entry, dict):
        if "path" not in entry:
            raise InputError("object-valued change entry requires path", "INVALID_CHANGE_RECORD")
        normalized = copy.deepcopy(entry)
        normalized["path"] = change_pointer(entry["path"])
    else:
        raise InputError("change entries must be strings or objects", "INVALID_CHANGE_RECORD")
    pointer = normalized["path"]
    actual_before = pointer_get(parent, pointer, MISSING)
    actual_after = pointer_get(child, pointer, MISSING)
    normalized["op"] = _operation_for(actual_before, actual_after)
    normalized["before"] = None if actual_before is MISSING else copy.deepcopy(actual_before)
    normalized["after"] = None if actual_after is MISSING else copy.deepcopy(actual_after)
    normalized["_before_missing"] = actual_before is MISSING
    normalized["_after_missing"] = actual_after is MISSING
    return normalized


def _declared_value_matches(entry: dict[str, Any], key: str, actual: Any) -> bool:
    if key not in entry:
        return True
    return actual is not MISSING and exact_equal(entry[key], actual)


def _path_is_covered(change_path: str, declared_path: str) -> bool:
    if declared_path == "":
        return True  # the root pointer covers the complete compared object
    if change_path == declared_path:
        return True
    return change_path.startswith(declared_path + "/")


def _history_policy(spec: dict[str, Any]) -> dict[str, Any] | None:
    policy = spec.get("history_policy", spec.get("historical_policy", spec.get("future_reference_policy")))
    if isinstance(policy, str):
        return {"enabled": True, "policy": policy}
    if isinstance(policy, dict) and (policy.get("enabled", True) is not False):
        return policy
    return None


def _contains_future_id(value: Any, future_ids: list[str], ignored_keys: set[str]) -> str | None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key not in ignored_keys:
                found = _contains_future_id(child, future_ids, ignored_keys)
                if found:
                    return found
    elif isinstance(value, list):
        for child in value:
            found = _contains_future_id(child, future_ids, ignored_keys)
            if found:
                return found
    elif isinstance(value, str):
        for ident in future_ids:
            if re.search(r"(?<![A-Za-z0-9_.-])" + re.escape(ident) + r"(?![A-Za-z0-9_.-])", value):
                return ident
    return None


def _validate_version_history(plans: list[dict[str, Any]], by_id: dict[Any, dict[str, Any]],
                              spec: dict[str, Any], ident: str,
                              errors: list[dict[str, Any]], warnings: list[str]) -> None:
    id_key = spec.get("id_key", "version")
    parent_key = spec.get("parent_key", "parent")
    state: dict[Any, int] = {}

    def visit(node: Any, trail: list[Any]) -> None:
        if state.get(node) == 2:
            return
        if state.get(node) == 1:
            errors.append(error(ident, "VERSION_CYCLE", "parent graph contains a cycle: " + " -> ".join(map(str, trail + [node]))))
            return
        state[node] = 1
        parent = by_id.get(node, {}).get(parent_key)
        if parent in by_id:
            visit(parent, trail + [node])
        state[node] = 2

    for node in by_id:
        visit(node, [])
    policy = _history_policy(spec)
    if not policy:
        return
    action = str(policy.get("policy", policy.get("future_reference_policy", "forbid"))).lower()
    if action in {"off", "ignore", "disabled", "allow"}:
        return
    as_of_key = policy.get("as_of_key", "as_of")
    explicit_order = policy.get("version_order")
    if isinstance(explicit_order, list) and all(item in by_id for item in explicit_order):
        order = {item: index for index, item in enumerate(explicit_order)}
    else:
        dated = []
        for index, item in enumerate(plans):
            boundary = item.get(as_of_key)
            if boundary is None:
                dated.append((index, index, item.get(id_key)))
            else:
                try:
                    parsed = datetime.fromisoformat(str(boundary).replace("Z", "+00:00"))
                    dated.append((parsed, index, item.get(id_key)))
                except ValueError:
                    errors.append(error(ident, "HISTORY_AS_OF", f"invalid as_of boundary: {boundary!r}"))
                    return
        try:
            dated.sort(key=lambda entry: (entry[0], entry[1]))
        except TypeError:
            errors.append(error(ident, "HISTORY_AS_OF", "as_of boundaries must use comparable ISO timezone awareness"))
            return
        order = {ident_: index for index, (_, _, ident_) in enumerate(dated)}
    ignored_keys = set(policy.get("ignored_keys", ["retrospective_annotations", "annotations"]))
    for item in plans:
        item_id = item.get(id_key)
        future_ids = [other for other in by_id if order.get(other, 0) > order.get(item_id, 0)]
        found = _contains_future_id(item, [str(value) for value in future_ids], ignored_keys)
        if found:
            message = f"historical version {item_id!r} contains future-version reference {found!r}"
            if action in {"warn", "warning"}:
                warnings.append(message)
            else:
                errors.append(error(ident, "HISTORICAL_FUTURE_REFERENCE", message))


def validate_semantics(result: Any, checks: dict[str, Any], prior_error_count: int = 0) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    errors: list[dict[str, Any]] = []
    warnings: list[str] = []
    executed: list[str] = []
    conversions = checks.get("unit_conversions", [])
    for spec in checks.get("domains", []):
        ident = str(spec.get("id", f"domain-{len(executed)}"))
        executed.append(ident)
        value = pointer_get(result, spec["result_pointer"])
        allowed = spec.get("allowed_values", spec.get("allowed"))
        if not isinstance(allowed, list) or not allowed:
            errors.append(error(ident, "EMPTY_DOMAIN", "allowed_values must be a nonempty finite list", spec["result_pointer"]))
        elif not any(domain_equal(value, option, conversions) for option in allowed):
            errors.append(error(ident, "DOMAIN", "selected value is not an explicit allowed member", spec["result_pointer"]))
    for spec in checks.get("calculations", []):
        ident = str(spec.get("id", f"calculation-{len(executed)}"))
        executed.append(ident)
        actual = evaluate_expression(spec, result)
        expected = pointer_get(result, spec["expected_pointer"]) if "expected_pointer" in spec else spec["expected"]
        expected_number = decimal_value(expected)
        tolerance = decimal_value(spec.get("tolerance", "0"))
        if abs(actual - expected_number) > tolerance:
            errors.append(error(ident, "ARITHMETIC", f"computed {actual} but stored {expected_number}; tolerance {tolerance}",
                                spec.get("expected_pointer")))
    for spec in checks.get("comparisons", []):
        ident = str(spec.get("id", f"comparison-{len(executed)}"))
        executed.append(ident)
        left = evaluate_expression(spec["left"], result)
        right = evaluate_expression(spec["right"], result)
        operator = spec["operator"]
        passed = {"<": left < right, "<=": left <= right, ">": left > right,
                  ">=": left >= right, "==": left == right, "!=": left != right}.get(operator)
        if passed is None:
            raise InputError(f"unsupported comparison operator: {operator}")
        if not passed:
            errors.append(error(ident, "CONSTRAINT", f"comparison failed: {left} {operator} {right}"))
    for pointer in checks.get("nonempty_pointers", []):
        ident = f"nonempty:{pointer}"
        executed.append(ident)
        value = pointer_get(result, pointer, MISSING)
        if value is MISSING or value is None or value == "" or value == [] or value == {}:
            errors.append(error(ident, "EMPTY_REQUIRED", "required evidence/content collection is empty", pointer))
    for spec in checks.get("forbidden_claims", []):
        ident = str(spec.get("id", f"claim-{len(executed)}"))
        executed.append(ident)
        value = pointer_get(result, spec["pointer"], MISSING)
        if value is MISSING:
            errors.append(error(ident, "EVIDENCE_LOCATOR", "claim-check pointer not found", spec["pointer"]))
            continue
        text = normalized_text(value)
        for pattern in spec.get("patterns", []):
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match and not any(re.search(exception, text, flags=re.IGNORECASE)
                                 for exception in spec.get("unless_patterns", [])):
                errors.append(error(ident, "UNSUPPORTED_CLAIM", f"forbidden unsupported claim matched: {match.group(0)}",
                                    spec["pointer"]))
    version_spec = checks.get("versions")
    if version_spec:
        ident = str(version_spec.get("id", "versions"))
        executed.append(ident)
        plans = pointer_get(result, version_spec["collection_pointer"])
        if not isinstance(plans, list):
            errors.append(error(ident, "VERSION_COLLECTION", "candidate collection is not an array", version_spec["collection_pointer"]))
        else:
            expected_count = version_spec.get("expected_count", 3)
            if len(plans) != expected_count:
                errors.append(error(ident, "VERSION_COUNT", f"expected {expected_count} candidates, found {len(plans)}"))
            id_key = version_spec.get("id_key", "version")
            parent_key = version_spec.get("parent_key", "parent")
            ids = [item.get(id_key) if isinstance(item, dict) else None for item in plans]
            hashable_ids = all(isinstance(item, (str, int, float, bool, type(None))) for item in ids)
            if (not hashable_ids or any(item in (None, "") for item in ids)
                    or len({json.dumps(item, sort_keys=True) for item in ids}) != len(ids)):
                errors.append(error(ident, "VERSION_ID", "candidate IDs must be present, scalar, and unique"))
            by_id = {item.get(id_key): item for item in plans
                     if isinstance(item, dict) and isinstance(item.get(id_key), (str, int, float, bool))}
            for item in plans:
                if not isinstance(item, dict):
                    errors.append(error(ident, "VERSION_TYPE", "candidate must be an object"))
                    continue
                parent = item.get(parent_key)
                if parent is not None and parent not in by_id:
                    errors.append(error(ident, "VERSION_PARENT", f"unknown parent {parent!r} for {item.get(id_key)!r}"))
            _validate_version_history([item for item in plans if isinstance(item, dict)], by_id,
                                      version_spec, ident, errors, warnings)
            records = pointer_get(result, version_spec["change_records_pointer"], [])
            if not isinstance(records, list):
                errors.append(error(ident, "CHANGE_RECORDS", "change records must be an array"))
                records = []
            version_key = version_spec.get("version_key", "version")
            record_by_version: dict[Any, dict[str, Any]] = {}
            for record in records:
                if not isinstance(record, dict):
                    errors.append(error(ident, "CHANGE_RECORD", "change record must be an object"))
                    continue
                record_id = record.get(version_key)
                if record_id in record_by_version:
                    errors.append(error(ident, "CHANGE_RECORD_DUPLICATE", f"duplicate change record for {record_id!r}"))
                record_by_version[record_id] = record
            for item in plans:
                if not isinstance(item, dict):
                    continue
                parent_id = item.get(parent_key)
                if parent_id not in by_id:
                    continue
                parent = by_id[parent_id]
                comparable = {k: v for k, v in item.items() if k not in {id_key, parent_key}}
                parent_comparable = {k: v for k, v in parent.items() if k not in {id_key, parent_key}}
                if exact_equal(comparable, parent_comparable) and not version_spec.get("allow_identical", False):
                    errors.append(error(ident, "VERSION_ALIAS", f"{item.get(id_key)} has no substantive serialized change"))
                record = record_by_version.get(item.get(id_key), {})
                declared_raw = record.get(version_spec.get("changes_key", "changes"), [])
                if not isinstance(declared_raw, list):
                    errors.append(error(ident, "INVALID_CHANGE_RECORD", "changes must be an array"))
                    continue
                declared = []
                seen_paths: set[str] = set()
                for raw_change in declared_raw:
                    try:
                        normalized = normalize_change_entry(raw_change, parent_comparable, comparable)
                    except InputError as exc:
                        errors.append(error(ident, exc.code, str(exc)))
                        continue
                    pointer = normalized["path"]
                    if pointer in seen_paths:
                        errors.append(error(ident, "CHANGE_DUPLICATE", f"duplicate declared change path {pointer}"))
                    seen_paths.add(pointer)
                    before_actual = MISSING if normalized.pop("_before_missing") else normalized["before"]
                    after_actual = MISSING if normalized.pop("_after_missing") else normalized["after"]
                    if isinstance(raw_change, dict):
                        if "op" in raw_change and raw_change["op"] != normalized["op"]:
                            errors.append(error(ident, "CHANGE_OPERATION_MISMATCH",
                                                f"{item.get(id_key)} declares {raw_change['op']} at {pointer}, actual {normalized['op']}"))
                        if not _declared_value_matches(raw_change, "before", before_actual):
                            errors.append(error(ident, "CHANGE_BEFORE_MISMATCH",
                                                f"{item.get(id_key)} declared before value differs at {pointer}", pointer))
                        if not _declared_value_matches(raw_change, "after", after_actual):
                            errors.append(error(ident, "CHANGE_AFTER_MISMATCH",
                                                f"{item.get(id_key)} declared after value differs at {pointer}", pointer))
                    declared.append(normalized)
                actual_changes = json_diff(parent_comparable, comparable)
                for changed in declared:
                    pointer = changed["path"]
                    if not any(_path_is_covered(actual["path"], pointer) for actual in actual_changes):
                        errors.append(error(ident, "STALE_CHANGE_RECORD",
                                            f"{item.get(id_key)} declares unchanged path {pointer}", pointer))
                for actual in actual_changes:
                    if not any(_path_is_covered(actual["path"], changed["path"]) for changed in declared):
                        errors.append(error(ident, "UNRECORDED_CHANGE",
                                            f"{item.get(id_key)} changed {actual['path']} without a change record",
                                            actual["path"]))
    for spec in checks.get("schedules", []):
        ident = str(spec.get("id", f"schedule-{len(executed)}"))
        executed.append(ident)
        bookings = pointer_get(result, spec["collection_pointer"])
        resource_key = spec.get("resource_key", "resource")
        start_key = spec.get("start_key", "start")
        end_key = spec.get("end_key", "end")
        normalized = []
        for index, booking in enumerate(bookings):
            start = time_value(booking[start_key])
            end = time_value(booking[end_key])
            if end <= start:
                errors.append(error(ident, "INTERVAL", f"nonpositive interval at index {index}"))
            normalized.append((index, booking.get(resource_key), start, end))
        for left_index, left in enumerate(normalized):
            for right in normalized[left_index + 1:]:
                if left[1] == right[1] and left[2] < right[3] and right[2] < left[3]:
                    errors.append(error(ident, "DOUBLE_BOOKING",
                                        f"exclusive resource {left[1]!r} overlaps at indices {left[0]} and {right[0]}"))
        for window in spec.get("allowed_windows", []):
            matched = False
            for index, resource, start, end in normalized:
                if resource == window.get("resource") and start >= time_value(window["start"]) and end <= time_value(window["end"]):
                    matched = True
            if window.get("require_booking") and not matched:
                errors.append(error(ident, "BOOKING_WINDOW", f"no contained booking for resource {window.get('resource')!r}"))
        for index, resource, start, end in normalized:
            windows = [item for item in spec.get("allowed_windows", []) if item.get("resource") == resource]
            if windows and not any(start >= time_value(item["start"]) and end <= time_value(item["end"]) for item in windows):
                errors.append(error(ident, "BOOKING_WINDOW", f"booking {index} lies outside every allowed window"))
        for dependency in spec.get("dependencies", []):
            before_index = dependency["before"]
            after_index = dependency["after"]
            if not isinstance(before_index, int) or not isinstance(after_index, int) or \
                    before_index < 0 or after_index < 0 or before_index >= len(normalized) or after_index >= len(normalized):
                errors.append(error(ident, "DEPENDENCY", "dependency booking index is invalid"))
                continue
            before = normalized[before_index]
            after = normalized[after_index]
            relation = dependency.get("relation", "finish_start")
            if relation == "finish_start" and before[3] > after[2]:
                errors.append(error(ident, "DEPENDENCY", f"booking {before_index} ends after booking {after_index} starts"))
            elif relation == "start_start" and before[2] > after[2]:
                errors.append(error(ident, "DEPENDENCY", f"booking {before_index} starts after booking {after_index} starts"))
            elif relation not in {"finish_start", "start_start"}:
                errors.append(error(ident, "DEPENDENCY", f"unsupported relation {relation!r}"))
    for spec in checks.get("evidence", []):
        ident = str(spec.get("id", f"evidence-{len(executed)}"))
        executed.append(ident)
        source = Path(spec["source_path"])
        text_path = Path(spec["text_path"])
        if not source.is_file():
            errors.append(error(ident, "SOURCE_MISSING", f"source does not exist: {source}"))
            continue
        if "sha256" in spec and sha256(source) != spec["sha256"]:
            errors.append(error(ident, "SOURCE_HASH", "source hash differs from inventoried source"))
        if not text_path.is_file():
            errors.append(error(ident, "EXTRACTION_MISSING", f"extraction does not exist: {text_path}"))
            continue
        text = text_path.read_text(encoding="utf-8")
        if "page" in spec:
            pages = text.split("\f")
            page = spec["page"]
            text = pages[page - 1] if isinstance(page, int) and 1 <= page <= len(pages) else ""
        if normalized_text(spec.get("excerpt", "")) not in normalized_text(text):
            errors.append(error(ident, "EVIDENCE_LOCATOR", "supporting excerpt not found at declared extraction/page"))
    status_pointer = checks.get("status_pointer")
    if status_pointer:
        executed.append("status-consistency")
        status = pointer_get(result, status_pointer, MISSING)
        if status in checks.get("success_values", ["complete", "success", "passed"]) and (errors or prior_error_count):
            errors.append(error("status-consistency", "STATUS_OVERCLAIM",
                                f"status {status!r} conflicts with {prior_error_count + len(errors)} unresolved validation error(s)", status_pointer))
    if not executed:
        warnings.append("No semantic checks configured; schema validity alone does not establish scientific or resource validity.")
    return errors, warnings, executed


def command_validate(args: argparse.Namespace) -> int:
    collector = IssueCollector(getattr(args, "max_errors", DEFAULT_MAX_ERRORS))
    warnings: list[str] = []
    executed = ["strict_json", "case_id", "output_contract"]
    case: Any = None
    backend = backend_information(args.schema_backend)
    backend["format_assertion"]["requested"] = bool(args.assert_formats)
    try:
        case = load_json(args.case)
        result = load_json(args.result)
        if not isinstance(result, dict):
            collector.add(issue("TOP_LEVEL", "result must be an object", category="instance_error"))
        elif "case_id" not in result:
            collector.add(issue("CASE_ID", "case_id missing", "/case_id"))
        elif not exact_equal(result["case_id"], case.get("case_id")):
            collector.add(issue("CASE_ID", "case_id value or type mismatch", "/case_id"))
        contract = case.get("output_contract")
        if schema_kind(contract) == "json_schema":
            schema_collector, backend = validate_with_backend(
                result, contract, args.schema_backend, args.assert_formats, collector.max_errors
            )
            collector.extend(schema_collector.errors)
            collector.total += max(0, schema_collector.total - len(schema_collector.errors))
        else:
            collector.extend(validate_fields(result, contract))
            backend["selected"] = None
            backend["validator"] = None
            backend["schema_checked"] = False
            backend["format_assertion"]["state"] = "not_applicable"
        if args.checks:
            checks = load_json(args.checks)
            if not isinstance(checks, dict) or checks.get("schema_version") != "plan-checks/v1":
                raise InputError("checks must be an object with schema_version plan-checks/v1")
            semantic_errors, warnings, semantic_executed = validate_semantics(result, checks, collector.total)
            collector.extend(semantic_errors)
            executed.extend(semantic_executed)
    except (InputError, OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        if isinstance(exc, InputError):
            collector.add(issue(exc.code, str(exc), category=exc.category))
        else:
            collector.add(issue("VALIDATION_EXECUTION", str(exc), category="execution_failure"))
    report = {
        "schema_version": "plan-workbench-validation/v1",
        "tool_version": VERSION,
        "case_id": case.get("case_id") if isinstance(case, dict) else None,
        "status": "passed" if collector.total == 0 else "failed",
        "errors": collector.errors,
        "error_count": collector.total,
        "error_count_total": collector.total,
        "errors_returned": len(collector.errors),
        "errors_truncated": collector.truncated,
        "max_errors": collector.max_errors,
        "warnings": warnings[:100],
        "warnings_truncated": len(warnings) > 100,
        "checks_run": executed,
        "backend": backend,
        "schema_backend": backend,
        "format_assertion": backend["format_assertion"],
        "scope": "Artifact/schema/declared semantic checks only; not scientific feasibility or release readiness.",
    }
    atomic_json(args.report, report)
    print(json.dumps({"status": report["status"], "errors": collector.total, "warnings": len(warnings),
                      "errors_truncated": collector.truncated, "backend": backend["selected"],
                      "report": str(args.report)}, ensure_ascii=False))
    return 0 if collector.total == 0 else 2


def json_diff(before: Any, after: Any, path: str = "") -> list[dict[str, Any]]:
    """Return deterministic, sequential, value-level audit delta records."""
    if not exact_equal(before, after) and (type(before) is not type(after) or not isinstance(before, (dict, list))):
        return [{"op": "replace", "change": "modified", "path": path,
                 "before": copy.deepcopy(before), "after": copy.deepcopy(after)}]
    if exact_equal(before, after):
        return []
    if isinstance(before, dict):
        output: list[dict[str, Any]] = []
        for key in sorted(set(before) | set(after)):
            child = pointer_join(path, key)
            if key not in before:
                output.append({"op": "add", "change": "added", "path": child,
                               "before": None, "after": copy.deepcopy(after[key])})
            elif key not in after:
                output.append({"op": "remove", "change": "removed", "path": child,
                               "before": copy.deepcopy(before[key]), "after": None})
            else:
                output.extend(json_diff(before[key], after[key], child))
        return output
    if isinstance(before, list):
        output = []
        common = min(len(before), len(after))
        for index in range(common):
            output.extend(json_diff(before[index], after[index], pointer_join(path, index)))
        # Removals are highest-index first so sequential replay never shifts a stale target.
        for index in range(len(before) - 1, len(after) - 1, -1):
            output.append({"op": "remove", "change": "removed", "path": pointer_join(path, index),
                           "before": copy.deepcopy(before[index]), "after": None})
        for index in range(len(before), len(after)):
            output.append({"op": "add", "change": "added", "path": pointer_join(path, index),
                           "before": None, "after": copy.deepcopy(after[index])})
        return output
    return []


def _parent_tokens(operations: list[dict[str, Any]], index: int) -> tuple[list[str], str]:
    operation = operations[index]
    tokens = pointer_tokens(operation["path"], allow_append=True)
    if not tokens:
        raise InputError("operation has no parent at the root", "INVALID_DELTA")
    return tokens[:-1], tokens[-1]


def apply_delta(document: Any, operations: list[dict[str, Any]], expected_after: Any = MISSING) -> Any:
    """Apply guarded add/remove/replace operations sequentially to a deep copy."""
    result = copy.deepcopy(document)
    if not isinstance(operations, list):
        raise InputError("delta operations must be an array", "INVALID_DELTA")
    for position, operation in enumerate(operations):
        if not isinstance(operation, dict) or operation.get("op") not in {"add", "remove", "replace"}:
            raise InputError(f"invalid delta operation at index {position}", "INVALID_DELTA")
        op = operation["op"]
        pointer = operation.get("path")
        tokens = pointer_tokens(pointer, allow_append=True)
        if not tokens:
            if op == "remove":
                raise InputError("root remove is not representable as a JSON result", "INVALID_DELTA")
            if op == "replace" and "before" in operation and not exact_equal(operation["before"], result):
                raise InputError("stale before value at root", "STALE_BEFORE")
            if "after" not in operation:
                raise InputError("root add/replace requires after", "INVALID_DELTA")
            result = copy.deepcopy(operation["after"])
            continue
        parent_tokens, token = tokens[:-1], tokens[-1]
        parent_pointer = "".join("/" + pointer_escape(part) for part in parent_tokens)
        parent = pointer_get(result, parent_pointer)
        old = MISSING
        if isinstance(parent, dict):
            if token in parent:
                old = parent[token]
            if op == "add" and old is not MISSING:
                raise InputError(f"add target already exists: {pointer}", "STALE_BEFORE")
            if op in {"remove", "replace"} and old is MISSING:
                raise InputError(f"target does not exist: {pointer}", "STALE_BEFORE")
        elif isinstance(parent, list):
            if token == "-" and op == "add":
                index = len(parent)
            else:
                index = array_index(token, len(parent), allow_end=(op == "add"))
            if index < len(parent):
                old = parent[index]
            if op == "add" and old is not MISSING:
                raise InputError(f"array add must append at the old end: {pointer}", "INVALID_DELTA")
        else:
            raise InputError(f"operation parent is not a container: {parent_pointer}", "INVALID_DELTA")
        if op in {"remove", "replace"} and "before" in operation and not exact_equal(operation["before"], old):
            raise InputError(f"stale before value at {pointer}", "STALE_BEFORE")
        if op in {"add", "replace"} and "after" not in operation:
            raise InputError(f"{op} requires after at {pointer}", "INVALID_DELTA")
        if isinstance(parent, dict):
            if op == "remove":
                del parent[token]
            else:
                parent[token] = copy.deepcopy(operation["after"])
        else:
            if op == "remove":
                del parent[index]
            elif op == "add":
                parent.insert(index, copy.deepcopy(operation["after"]))
            else:
                parent[index] = copy.deepcopy(operation["after"])
    if expected_after is not MISSING and not exact_equal(result, expected_after):
        raise InputError("replayed document is not exactly equal to expected after", "REPLAY_MISMATCH")
    return result


def delta_operations(delta: Any) -> list[dict[str, Any]]:
    if isinstance(delta, list):
        return delta
    if isinstance(delta, dict):
        for key in ("changes", "operations", "delta"):
            if isinstance(delta.get(key), list):
                return delta[key]
    raise InputError("delta must be an operation array or an object containing changes/operations/delta", "INVALID_DELTA")


def _file_metadata(path: str | Path, value: Any, data: bytes | None = None) -> dict[str, Any]:
    raw = Path(path).read_bytes() if data is None else data
    return {"path": str(path), "bytes": len(raw), "byte_sha256": digest_bytes(raw),
            "canonical_sha256": canonical_sha256(value)}


def command_diff(args: argparse.Namespace) -> int:
    before_data = Path(args.before).read_bytes()
    after_data = Path(args.after).read_bytes()
    before = loads_json(before_data, args.before)
    after = loads_json(after_data, args.after)
    changes = json_diff(before, after)
    replayed = apply_delta(before, changes, expected_after=after)
    delta_size = len(canonical_bytes(changes))
    report = {
        "schema_version": "plan-workbench-diff/v1",
        "tool_version": VERSION,
        "changes": changes,
        "operations": copy.deepcopy(changes),
        "change_count": len(changes),
        "operation_count": len(changes),
        "before": _file_metadata(args.before, before, before_data),
        "after": _file_metadata(args.after, after, after_data),
        "sizes": {
            "delta_bytes": delta_size,
            "before_bytes": len(before_data),
            "after_bytes": len(after_data),
            "combined_snapshot_bytes": len(before_data) + len(after_data),
            "delta_minus_after_bytes": delta_size - len(after_data),
        },
        "replay": {"exact_equal": exact_equal(replayed, after), "canonical_sha256": canonical_sha256(replayed)},
        "size_note": "Measured sizes only; deltas are not claimed to be universally smaller than snapshots.",
    }
    atomic_json(args.report, report)
    print(json.dumps({"status": "completed", "change_count": len(changes), "delta_bytes": delta_size,
                      "after_bytes": len(after_data), "report": str(args.report)}, ensure_ascii=False))
    return 0


def _declared_hash_matches(metadata: Any, actual_data: bytes, value: Any, label: str) -> None:
    if not isinstance(metadata, dict):
        return
    if "byte_sha256" in metadata and metadata["byte_sha256"] != digest_bytes(actual_data):
        raise InputError(f"declared {label} exact-byte hash does not match", "STALE_BEFORE" if label == "before" else "REPLAY_MISMATCH")
    if "canonical_sha256" in metadata and metadata["canonical_sha256"] != canonical_sha256(value):
        raise InputError(f"declared {label} canonical hash does not match", "STALE_BEFORE" if label == "before" else "REPLAY_MISMATCH")


def command_apply(args: argparse.Namespace) -> int:
    output_data: bytes | None = None
    try:
        before_data = Path(args.before).read_bytes()
        before = loads_json(before_data, args.before)
        delta = load_json(args.delta)
        operations = delta_operations(delta)
        if isinstance(delta, dict):
            _declared_hash_matches(delta.get("before"), before_data, before, "before")
        result = apply_delta(before, operations)
        if args.after:
            after_data = Path(args.after).read_bytes()
            after = loads_json(after_data, args.after)
            if not exact_equal(result, after):
                raise InputError("replayed result differs from --after", "REPLAY_MISMATCH")
            _declared_hash_matches(delta.get("after") if isinstance(delta, dict) else None,
                                   after_data, after, "after")
        elif isinstance(delta, dict) and isinstance(delta.get("after"), dict) and "canonical_sha256" in delta["after"]:
            if canonical_sha256(result) != delta["after"]["canonical_sha256"]:
                raise InputError("replayed result differs from declared after canonical hash", "REPLAY_MISMATCH")
        output_data = json_bytes(result)
        atomic_bytes(args.output, output_data)
        report = {
            "schema_version": "plan-workbench-replay/v1",
            "tool_version": VERSION,
            "status": "completed",
            "command": args.command,
            "operation_count": len(operations),
            "before": _file_metadata(args.before, before, before_data),
            "after": _file_metadata(args.output, result, output_data),
            "sizes": {"delta_bytes": len(canonical_bytes(operations)), "output_bytes": len(output_data)},
            "exact_equality_verified": True,
            "size_note": "No universal delta-size advantage is claimed.",
        }
        if args.report:
            atomic_json(args.report, report)
        print(json.dumps({"status": "completed", "operation_count": len(operations),
                          "output": str(args.output), "after_sha256": report["after"]["byte_sha256"],
                          "report": str(args.report) if args.report else None}, ensure_ascii=False))
        return 0
    except (InputError, OSError, ValueError, KeyError, TypeError) as exc:
        code = exc.code if isinstance(exc, InputError) else "REPLAY_EXECUTION"
        message = str(exc)
        report = {"schema_version": "plan-workbench-replay/v1", "tool_version": VERSION,
                  "status": "failed", "command": args.command,
                  "errors": [issue(code, message, category="execution_failure")]}
        if args.report:
            atomic_json(args.report, report)
        print(json.dumps({"status": "failed", "error": message,
                          "report": str(args.report) if args.report else None}, ensure_ascii=False))
        return 2


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _snapshot_entries(manifest: Any) -> list[dict[str, Any]]:
    if isinstance(manifest, dict) and isinstance(manifest.get("snapshots"), list):
        return manifest["snapshots"]
    if isinstance(manifest, dict) and "snapshot_id" in manifest:
        return [manifest]
    raise InputError("snapshot manifest must contain snapshots or be a snapshot entry", "SNAPSHOT_MANIFEST")


def command_snapshot(args: argparse.Namespace) -> int:
    data = Path(args.result).read_bytes()
    value = loads_json(data, args.result)
    artifact = Path(args.snapshot) if args.snapshot else Path(args.result)
    if args.snapshot:
        atomic_bytes(artifact, data, overwrite=False)
        stored_data = artifact.read_bytes()
        if stored_data != data:
            raise InputError("snapshot artifact already exists with different bytes", "SNAPSHOT_EXISTS")
    entry: dict[str, Any] = {
        "snapshot_id": args.snapshot_id,
        "path": str(artifact.resolve()),
        "bytes": len(data),
        "byte_sha256": digest_bytes(data),
        "canonical_sha256": canonical_sha256(value),
        "parent_snapshot_id": args.parent_snapshot_id,
        "parent_sha256": args.parent_sha256,
        "relation": "wasRevisionOf" if args.parent_snapshot_id else None,
        "as_of": args.as_of,
        "created_at": _now_iso(),
    }
    if Path(args.manifest).exists():
        manifest = load_json(args.manifest)
        entries = _snapshot_entries(manifest)
    else:
        manifest = {"schema_version": "plan-workbench-snapshots/v1", "tool_version": VERSION, "snapshots": []}
        entries = manifest["snapshots"]
    if any(item.get("snapshot_id") == args.snapshot_id for item in entries):
        raise InputError(f"snapshot ID already exists: {args.snapshot_id}", "SNAPSHOT_EXISTS")
    by_id = {item.get("snapshot_id"): item for item in entries}
    if args.parent_manifest:
        parent_manifest = load_json(args.parent_manifest)
        parent_entries = _snapshot_entries(parent_manifest)
        matches = [item for item in parent_entries if item.get("snapshot_id") == args.parent_snapshot_id]
        if not matches and len(parent_entries) == 1 and not args.parent_snapshot_id:
            matches = parent_entries
        if not matches:
            raise InputError("parent snapshot not found in --parent-manifest", "SNAPSHOT_PARENT")
        parent = matches[-1]
        entry["parent_snapshot_id"] = parent["snapshot_id"]
        entry["parent_sha256"] = parent["byte_sha256"]
        entry["relation"] = "wasRevisionOf"
    if entry["parent_snapshot_id"]:
        if not entry["parent_sha256"]:
            parent = by_id.get(entry["parent_snapshot_id"])
            if not parent:
                raise InputError("parent hash or an existing parent entry is required", "SNAPSHOT_PARENT")
            entry["parent_sha256"] = parent.get("byte_sha256")
        # Follow the current manifest's parent chain; reject parent-graph cycles.
        seen = {args.snapshot_id}
        current = entry["parent_snapshot_id"]
        while current:
            if current in seen:
                raise InputError("snapshot parent graph contains a cycle", "SNAPSHOT_CYCLE")
            seen.add(current)
            current = by_id.get(current, {}).get("parent_snapshot_id")
    entries.append(entry)
    manifest["tool_version"] = VERSION
    atomic_json(args.manifest, manifest)
    print(json.dumps({"status": "snapshotted", "snapshot_id": args.snapshot_id,
                      "byte_sha256": entry["byte_sha256"], "manifest": str(args.manifest)}, ensure_ascii=False))
    return 0


def command_annotate(args: argparse.Namespace) -> int:
    manifest = load_json(args.manifest)
    matches = [entry for entry in _snapshot_entries(manifest) if entry.get("snapshot_id") == args.snapshot_id]
    if not matches:
        raise InputError(f"snapshot not found: {args.snapshot_id}", "SNAPSHOT_NOT_FOUND")
    snapshot = matches[-1]
    path = Path(snapshot["path"])
    data = path.read_bytes()
    if digest_bytes(data) != snapshot["byte_sha256"]:
        raise InputError("snapshot exact-byte hash differs; retrospective annotation refused", "SNAPSHOT_HASH")
    payload = load_json(args.annotation)
    record = {
        "schema_version": "plan-workbench-annotation/v1",
        "kind": "retrospective",
        "about_snapshot_id": args.snapshot_id,
        "about_sha256": snapshot["byte_sha256"],
        "recorded_at": args.recorded_at or _now_iso(),
        "payload": copy.deepcopy(payload),
    }
    atomic_json(args.output, record)
    print(json.dumps({"status": "annotated", "about_snapshot_id": args.snapshot_id,
                      "about_sha256": snapshot["byte_sha256"], "output": str(args.output)}, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="discover contract and save an early partial result")
    init.add_argument("--case", required=True)
    init.add_argument("--task")
    init.add_argument("--work", required=True)
    init.add_argument("--output", required=True)
    init.add_argument("--rescan-inputs", action="store_true",
                      help="rediscover new input files instead of preserving the prior inventory")
    init.set_defaults(func=command_init)
    validate = sub.add_parser("validate", help="validate final serialized result")
    validate.add_argument("--case", required=True)
    validate.add_argument("--result", required=True)
    validate.add_argument("--report", required=True)
    validate.add_argument("--checks", help="explicit case-derived semantic checks (plan-checks/v1)")
    validate.add_argument("--schema-backend", choices=("auto", "stdlib", "jsonschema"), default="auto")
    validate.add_argument("--assert-formats", action="store_true",
                          help="assert format only with the optional jsonschema backend; default is annotation-only")
    validate.add_argument("--max-errors", type=int, default=DEFAULT_MAX_ERRORS,
                          help="bounded retained errors (1..1000); total count and truncation are reported")
    validate.set_defaults(func=command_validate)
    diff = sub.add_parser("diff", help="compute a real serialized JSON diff and verify replay")
    diff.add_argument("--before", required=True)
    diff.add_argument("--after", required=True)
    diff.add_argument("--report", required=True)
    diff.set_defaults(func=command_diff)
    for name in ("apply", "replay"):
        apply_parser = sub.add_parser(name, help="apply/replay a guarded deterministic delta")
        apply_parser.add_argument("--before", required=True)
        apply_parser.add_argument("--delta", required=True)
        apply_parser.add_argument("--after", help="optional expected after JSON for exact comparison")
        apply_parser.add_argument("--output", required=True)
        apply_parser.add_argument("--report")
        apply_parser.set_defaults(func=command_apply)
    snapshot = sub.add_parser("snapshot", help="record an exact-byte snapshot and parent/as-of lineage")
    snapshot.add_argument("--result", required=True)
    snapshot.add_argument("--snapshot-id", required=True)
    snapshot.add_argument("--manifest", required=True)
    snapshot.add_argument("--as-of", required=True)
    snapshot.add_argument("--snapshot", help="optional frozen copy; exact source bytes are retained")
    snapshot.add_argument("--parent-snapshot-id")
    snapshot.add_argument("--parent-sha256")
    snapshot.add_argument("--parent-manifest")
    snapshot.set_defaults(func=command_snapshot)
    annotate = sub.add_parser("annotate", help="write a separate retrospective annotation about a snapshot digest")
    annotate.add_argument("--manifest", required=True)
    annotate.add_argument("--snapshot-id", required=True)
    annotate.add_argument("--annotation", required=True, help="JSON payload file")
    annotate.add_argument("--output", required=True)
    annotate.add_argument("--recorded-at")
    annotate.set_defaults(func=command_annotate)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except (InputError, OSError, ValueError) as exc:
        code = exc.code if isinstance(exc, InputError) else "EXECUTION_FAILURE"
        category = exc.category if isinstance(exc, InputError) else "execution_failure"
        print(json.dumps({"status": "execution_failure", "error": str(exc),
                          "code": code, "category": category}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
