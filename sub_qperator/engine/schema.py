"""The answer Savant returns: one JSON Schema and one Pydantic model, both built from the profile.

SubQ's strict structured output documents an object root, every property required,
``additionalProperties: false`` and the types string, number, integer, boolean, enum, array and
object. It documents no null, ``$ref`` or ``anyOf``, and asks for flat schemas and a fallback value
for missing data. So each field is a small object two levels deep whose ``value`` is a string in the
field's canonical form, ``""`` when there is nothing; code types it right after.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, create_model

from sub_qperator.desk import directory_keys
from sub_qperator.fieldtypes import TYPES
from sub_qperator.types import SOURCES, Desk, FieldAnswer, FieldDef, Profile

ANSWER_PROPERTIES = ("value", "source", "quote", "past_orders", "note")
MAX_LISTED_CODES = 500  # a bigger directory stays a string the checks hold to it

Codes = dict[str, list[str]]


def value_form(field: FieldDef) -> str:
    return TYPES[field.type].form.format(table=field.table)


def listed_codes(profile: Profile, desk: Desk) -> Codes:
    """The codes of every directory small enough to list in the schema, so a code field takes no other."""
    return {name: sorted(c for c in keys.values() if c) for name, keys in directory_keys(profile, desk).items() if len(keys) <= MAX_LISTED_CODES}


def field_schema(field: FieldDef, codes: list[str] | None = None) -> dict[str, Any]:
    value: dict[str, Any] = {"type": "string", "description": f"{value_form(field)} Empty string when none."}
    allowed = field.values if field.type == "enum" else codes if field.type == "code" else None
    if allowed is not None:
        value["enum"] = [*allowed, ""]
    return {
        "type": "object",
        "description": f"{field.label}. {field.hint}".strip(),
        "additionalProperties": False,
        "required": list(ANSWER_PROPERTIES),
        "properties": {
            "value": value,
            "source": {"type": "string", "enum": list(SOURCES)},
            "quote": {"type": "string", "description": "The shortest exact span of the mail that gives the value."},
            "past_orders": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Order numbers of the past orders this value follows, most similar first.",
            },
            "note": {"type": "string", "description": "At most 20 words, only when something is uncertain."},
        },
    }


def order_schema(profile: Profile, codes: Codes | None = None) -> dict[str, Any]:
    properties = {f.key: field_schema(f, (codes or {}).get(f.table or "")) for f in profile.fields}
    properties["label"] = {"type": "string", "description": "A few words that tell this load apart: route and day."}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [*profile.keys, "label"],
        "properties": properties,
    }


def answer_schema(profile: Profile, codes: Codes | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["summary", "loads", "orders"],
        "properties": {
            "summary": {"type": "string", "description": "One sentence: what the mail asks for."},
            "loads": {"type": "integer", "description": "How many loads the mail asks you to book, counted before the orders are written."},
            "orders": {
                "type": "array",
                "description": "One order per load the mail asks for, in the mail's order.",
                "items": order_schema(profile, codes),
            },
        },
    }


def response_format(profile: Profile, codes: Codes | None = None) -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {"name": "orders", "strict": True, "schema": answer_schema(profile, codes)},
    }


_MODELS: dict[str, type[BaseModel]] = {}


def answer_model(profile: Profile) -> type[BaseModel]:
    """The Pydantic model that parses Savant's answer for this profile."""
    signature = ",".join(profile.keys)
    model = _MODELS.get(signature)
    if model is None:
        fields: dict[str, Any] = {key: (FieldAnswer, ...) for key in profile.keys}
        fields["label"] = (str, ...)
        order = create_model("OrderAnswer", __config__=ConfigDict(extra="forbid"), **fields)  # type: ignore[call-overload]
        model = create_model(
            "Answer", __config__=ConfigDict(extra="forbid"), summary=(str, ...), loads=(int | None, None),
            orders=(list[order], ...),  # type: ignore[valid-type]
        )
        _MODELS[signature] = model
    return model


DOCUMENTED_TYPES = {"string", "number", "integer", "boolean", "array", "object"}


def documented_subset_problems(schema: dict[str, Any], path: str = "$") -> list[str]:
    """Every place a schema leaves the subset SubQ documents. Empty means it stays inside."""
    problems: list[str] = []
    for banned in ("$ref", "$defs", "anyOf", "oneOf", "allOf", "not", "const"):
        if banned in schema:
            problems.append(f"{path}: {banned}")
    kind = schema.get("type")
    if kind is not None and (not isinstance(kind, str) or kind not in DOCUMENTED_TYPES):
        problems.append(f"{path}: type {kind!r}")
    if kind == "object":
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is not False:
            problems.append(f"{path}: additionalProperties is not false")
        if sorted(schema.get("required", [])) != sorted(props):
            problems.append(f"{path}: required does not list every property")
        for name, sub in props.items():
            problems += documented_subset_problems(sub, f"{path}.{name}")
    if kind == "array":
        problems += documented_subset_problems(schema.get("items", {}), f"{path}[]")
    return problems
