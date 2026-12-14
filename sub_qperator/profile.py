"""Load and save the profile: the fields, tables and outputs a client defines."""

from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

from sub_qperator.types import Profile


def load_profile(source: str | Path) -> Profile:
    """A profile from a YAML file path or YAML text."""
    text = Path(source).read_text(encoding="utf-8") if _is_path(source) else str(source)
    return Profile.model_validate(yaml.safe_load(text))


def _is_path(source: str | Path) -> bool:
    if isinstance(source, Path):
        return True
    return "\n" not in source and source.endswith((".yaml", ".yml"))


def to_yaml(profile: Profile) -> str:
    data = profile.model_dump(mode="json", exclude_defaults=True)
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120)


def profile_hash(profile: Profile) -> str:
    return hashlib.sha256(profile.model_dump_json().encode("utf-8")).hexdigest()[:16]
