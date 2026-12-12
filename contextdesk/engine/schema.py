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

from contextdesk.types import SOURCES, FieldAnswer, FieldDef, Profile

ANSWER_PROPERTIES = ("value", "source", "quote", "past_orders", "note")

FORMS: dict[str, str] = {
    "text": "Text in the desk's own words.",
    "reference": "A reference made of this mail's own numbers, as printed or in the shape the desk writes this customer's references; never a past order's.",
    "code": "A code from the {table} table.",
    "enum": "One of the allowed values.",
    "date": "One day, as an ISO 8601 date YYYY-MM-DD; a day named in words counts from the mail's date, and a week or a span is no single day.",
    "time": "A 24-hour time, HH:MM.",
    "integer": "A whole number, digits only.",
    "weight": "Whole kilograms, digits only.",
    "decimal": "A number with a dot for decimals.",
}


def value_form(field: FieldDef) -> str:
    return FORMS[field.type].format(table=field.table)


def field_schema(field: FieldDef) -> dict[str, Any]:
    value: dict[str, Any] = {"type": "string", "description": f"{value_form(field)} Empty string when none."}
    if field.type == "enum":
        value["enum"] = [*field.values, ""]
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


def order_schema(profile: Profile) -> dict[str, Any]:
    properties = {f.key: field_schema(f) for f in profile.fields}
    properties["label"] = {"type": "string", "description": "A few words that tell this load apart: route and day."}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [*profile.keys, "label"],
        "properties": properties,
    }


def answer_schema(profile: Profile) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["summary", "orders"],
        "properties": {
            "summary": {"type": "string", "description": "One sentence: what the mail asks for."},
            "orders": {
                "type": "array",
                "description": "One order per load the mail asks for, in the mail's order.",
                "items": order_schema(profile),
            },
        },
    }


def response_format(profile: Profile) -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {"name": "orders", "strict": True, "schema": answer_schema(profile)},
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
            "Answer", __config__=ConfigDict(extra="forbid"), summary=(str, ...), orders=(list[order], ...)  # type: ignore[valid-type]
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
