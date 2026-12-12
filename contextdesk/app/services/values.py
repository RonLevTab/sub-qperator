"""An order's values in three forms: typed in code, JSON on the wire and in storage, canonical text to compare."""

from __future__ import annotations

from datetime import date, time
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError

from contextdesk.app.shared.errors import FieldError, Invalid
from contextdesk.fieldtypes import canonical
from contextdesk.types import FieldDef, Flag, Profile

STRING_TYPES = ("text", "reference", "code", "enum")


def customer_key(profile: Profile) -> str | None:
    history = profile.history
    if history is not None and history.customer in profile.keys:
        return history.customer
    return next((f.key for f in profile.fields if f.role == "customer"), None)


def typed(profile: Profile, data: dict[str, Any] | None) -> dict[str, Any]:
    """Each field's typed value; None where it is missing or no longer reads as the field's type."""
    model = profile.order_model()
    out: dict[str, Any] = {}
    for key in profile.keys:
        try:
            out[key] = getattr(model.model_validate({key: (data or {}).get(key)}), key)
        except ValidationError:
            out[key] = None
    return out


def as_json(profile: Profile, values: dict[str, Any]) -> dict[str, Any]:
    return profile.order_model().model_validate(values).model_dump(mode="json")


def jsonable(value: Any) -> Any:
    if isinstance(value, date | time):
        return canonical(value)
    return float(value) if isinstance(value, Decimal) else value


def first_set(*candidates: dict[str, Any] | None) -> dict[str, Any]:
    """The values the review shows: the draft, else the approved order, else Savant's reading."""
    return next((c for c in candidates if c is not None), {})


def check(field: FieldDef, value: Any, codes: dict[str, dict[str, str]]) -> tuple[Any, Flag | None]:
    """The checks an approved value must pass; a code comes back in its directory's spelling."""
    if value is None:
        return None, Flag(code="required_empty", message="A mandatory field is empty.") if field.required else None
    if field.type == "code" and field.table:
        known = codes.get(field.table, {}).get(str(value).casefold())
        if known is None:
            return value, Flag(code="unknown_code", message=f"{value} is not a code in {field.table}.")
        value = known
    numeric = isinstance(value, int | Decimal) and not isinstance(value, bool)
    if numeric and ((field.min is not None and value < field.min) or (field.max is not None and value > field.max)):
        return value, Flag(code="out_of_range", message=f"{canonical(value)} is outside the allowed range.")
    if isinstance(value, str) and field.max_length and len(value) > field.max_length:
        return value, Flag(code="too_long", message=f"Longer than {field.max_length} characters.")
    return value, None


def _read(field: FieldDef, model: type[BaseModel], raw: Any) -> tuple[Any, str | None]:
    """A typed value from what a person typed, or why it cannot be read."""
    if isinstance(raw, str):
        raw = raw.strip()
    if raw is None or raw == "":
        return None, None
    if field.type in STRING_TYPES and isinstance(raw, int | float) and not isinstance(raw, bool):
        raw = str(raw)
    if field.type == "enum":
        match = next((v for v in field.values if v.casefold() == str(raw).casefold()), None)
        return (match, None) if match else (None, "Not one of the allowed values.")
    try:
        return getattr(model.model_validate({field.key: raw}), field.key), None
    except ValidationError as exc:
        return None, exc.errors()[0]["msg"]


def validate(profile: Profile, data: dict[str, Any], codes: dict[str, dict[str, str]] | None = None) -> dict[str, Any]:
    """Typed values from the review form. With ``codes`` (to approve) every check must pass too."""
    model = profile.order_model()
    errors = [FieldError(("body", "values", k), "Not a field of this profile.", "unknown_field")
              for k in data if k not in profile.keys]
    values: dict[str, Any] = {}
    for field in profile.fields:
        value, problem = _read(field, model, data.get(field.key))
        if problem is not None:
            errors.append(FieldError(("body", "values", field.key), problem, "type"))
        elif codes is not None:
            value, flag = check(field, value, codes)
            if flag is not None:
                errors.append(FieldError(("body", "values", field.key), flag.message, flag.code))
        values[field.key] = value
    if errors:
        raise Invalid("Some values cannot be saved.", errors)
    return values
