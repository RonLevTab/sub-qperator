"""Small readers that turn a webhook's loosely typed JSON values into text, lists, dicts and bytes."""

from __future__ import annotations

import base64
import binascii
import json
import re
from typing import Any

from contextdesk.connectors.base import WebhookError


def text(value: object) -> str | None:
    """The value as text, or None when it is empty, a dict or a list."""
    if value is None or isinstance(value, (dict, list)):
        return None
    found = str(value)
    return found if found.strip() else None


def first(value: object) -> str | None:
    if isinstance(value, list):
        return next((t for t in (text(v) for v in value) if t), None)
    return text(value)


def joined(value: object, separator: str = ", ") -> str | None:
    if isinstance(value, list):
        texts = [t for t in (text(v) for v in value) if t]
        return separator.join(texts) or None
    return text(value)


def as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def dicts(value: object) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def json_value(found: str | None) -> Any:
    if not found:
        return None
    try:
        return json.loads(found)
    except ValueError:
        return None


def b64(content: object, name: str | None) -> bytes:
    """An attachment's base64 content, standard or URL-safe, whitespace and missing padding allowed."""
    if not isinstance(content, str):
        raise WebhookError(f"attachment {name!r}: content is not base64 text")
    compact = re.sub(r"\s+", "", content)
    compact += "=" * (-len(compact) % 4)
    try:
        return base64.b64decode(compact, validate=True)
    except (binascii.Error, ValueError):
        try:
            return base64.urlsafe_b64decode(compact)
        except (binascii.Error, ValueError):
            raise WebhookError(f"attachment {name!r}: content is not valid base64") from None
