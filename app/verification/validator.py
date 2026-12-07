"""Small JSON-Schema subset validator.

A full JSON Schema implementation is unnecessary for the endpoint contracts in
this project.  This validator supports the keywords used by the registry:
type, required, properties, items, const, minItems and minLength.
"""

from __future__ import annotations

from typing import Any

_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
}


def validate_json_schema(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Return a list of human-readable validation errors (empty means valid)."""

    errors: list[str] = []
    if not schema:
        return errors

    expected_type = schema.get("type")
    if expected_type:
        python_type = _TYPES.get(expected_type)
        if python_type is None:
            errors.append(f"{path}: unsupported schema type {expected_type!r}")
        else:
            # bool is a subclass of int; treat it explicitly.
            if expected_type in {"integer", "number"} and isinstance(value, bool):
                errors.append(f"{path}: expected {expected_type}, got boolean")
            elif not isinstance(value, python_type):
                errors.append(f"{path}: expected {expected_type}, got {type(value).__name__}")

    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: expected constant {schema['const']!r}, got {value!r}")

    if isinstance(value, dict):
        for required in schema.get("required", []):
            if required not in value:
                errors.append(f"{path}: missing required property {required!r}")
        for key, child_schema in (schema.get("properties") or {}).items():
            if key in value:
                errors.extend(validate_json_schema(value[key], child_schema, f"{path}.{key}"))

    if isinstance(value, list):
        min_items = schema.get("minItems")
        if isinstance(min_items, int) and len(value) < min_items:
            errors.append(f"{path}: expected at least {min_items} item(s), got {len(value)}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                errors.extend(validate_json_schema(item, item_schema, f"{path}[{index}]"))

    if isinstance(value, str):
        min_length = schema.get("minLength")
        if isinstance(min_length, int) and len(value) < min_length:
            errors.append(f"{path}: expected at least {min_length} character(s)")

    return errors
