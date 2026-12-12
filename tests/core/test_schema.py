from __future__ import annotations

from typing import Any

import jsonschema
import pytest
from _support import answer_dict, field_answer
from pydantic import ValidationError

from contextdesk.engine.schema import (
    ANSWER_PROPERTIES,
    answer_model,
    answer_schema,
    documented_subset_problems,
    response_format,
)

ALLOWED_TYPES = {"string", "number", "integer", "boolean", "array", "object"}
BANNED = {"$ref", "$defs", "anyOf", "oneOf", "allOf", "not", "const"}


def _walk(node: dict[str, Any], path: str = "$") -> list[str]:
    problems = [f"{path}: {k}" for k in BANNED if k in node]
    kind = node.get("type")
    if kind not in ALLOWED_TYPES:
        problems.append(f"{path}: type {kind!r}")
    if "null" in str(kind):
        problems.append(f"{path}: null")
    if kind == "object":
        if node.get("additionalProperties") is not False:
            problems.append(f"{path}: additionalProperties")
        if set(node.get("required", [])) != set(node["properties"]) or len(node["required"]) != len(node["properties"]):
            problems.append(f"{path}: required")
        for name, sub in node["properties"].items():
            problems += _walk(sub, f"{path}.{name}")
    if kind == "array":
        problems += _walk(node["items"], f"{path}[]")
    return problems


def test_schema_inside_documented_subset(profile) -> None:
    schema = answer_schema(profile)
    assert schema["type"] == "object"
    assert documented_subset_problems(schema) == []
    assert _walk(schema) == []


def test_schema_has_every_field_and_summary(profile) -> None:
    schema = answer_schema(profile)
    assert schema["required"] == [*profile.keys, "summary"]
    for key in profile.keys:
        assert schema["properties"][key]["required"] == list(ANSWER_PROPERTIES)


def test_documented_subset_problems_catches_violations() -> None:
    bad = {"type": "object", "properties": {"a": {"anyOf": [{"type": "string"}, {"type": "null"}]}}, "required": []}
    problems = documented_subset_problems(bad)
    assert any("additionalProperties" in p for p in problems)
    assert any("required" in p for p in problems)
    assert any("anyOf" in p for p in problems)


def test_enum_value_lists_allowed_values_plus_empty(profile) -> None:
    schema = answer_schema(profile)
    assert schema["properties"]["load_indicator"]["properties"]["value"]["enum"] == ["FTL", "LTL", ""]
    assert "enum" not in schema["properties"]["load_date"]["properties"]["value"]
    assert schema["properties"]["load_date"]["properties"]["source"]["enum"] == ["mail", "history", "directory", "empty"]


def test_response_format_is_strict(profile) -> None:
    fmt = response_format(profile)
    assert fmt["type"] == "json_schema"
    assert fmt["json_schema"]["strict"] is True
    assert fmt["json_schema"]["schema"] == answer_schema(profile)


def _sample(profile) -> dict[str, Any]:
    return answer_dict(
        profile,
        load_indicator=field_answer("FTL", "history", past_orders=["O-100"]),
        load_date=field_answer("2026-12-08", "mail", "08.12.2026"),
    )


def test_valid_answer_passes_both(profile) -> None:
    sample = _sample(profile)
    jsonschema.Draft202012Validator(answer_schema(profile)).validate(sample)
    answer_model(profile).model_validate(sample)


@pytest.mark.parametrize(
    "spoil",
    [
        lambda a: a.pop("load_date"),
        lambda a: a.pop("summary"),
        lambda a: a.update(colour="red"),
        lambda a: a["load_date"].update(confidence=0.9),
        lambda a: a["load_date"].pop("quote"),
    ],
    ids=["missing-field", "missing-summary", "extra-key", "extra-inner-key", "missing-inner-key"],
)
def test_broken_answer_fails_both(profile, spoil) -> None:
    sample = _sample(profile)
    spoil(sample)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(answer_schema(profile)).validate(sample)
    with pytest.raises(ValidationError):
        answer_model(profile).model_validate(sample)


def test_enum_outside_list_fails_jsonschema(profile) -> None:
    sample = _sample(profile)
    sample["load_indicator"]["value"] = "PARTIAL"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(answer_schema(profile)).validate(sample)
