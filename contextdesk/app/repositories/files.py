"""Files under the data folder: each mail's raw bytes and attachments, and the client's setup files."""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

from contextdesk.app.models import StoredMail
from contextdesk.profile import load_profile, to_yaml
from contextdesk.render.custom import BUILTIN_TEMPLATES
from contextdesk.types import ConnectorDef, Profile

_PLAIN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.part")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def plain_name(name: str) -> bool:
    """A file name with no folder in it, safe to join to a folder."""
    return bool(_PLAIN_NAME.match(name)) and ".." not in name


class MailFiles:
    """``mails/<mail_id>/raw.eml`` (or ``raw.txt``) and each attachment's bytes under its sha256."""

    def __init__(self, data: Path) -> None:
        self.data = data

    def save(self, mail_id: str, raw: bytes, name: str, parts: dict[str, bytes]) -> str:
        folder = self.data / "mails" / mail_id
        for digest, content in parts.items():
            write_atomic(folder / digest, content)
        write_atomic(folder / name, raw)
        return (folder / name).relative_to(self.data).as_posix()

    def raw(self, mail: StoredMail) -> bytes:
        return (self.data / mail.raw_path).read_bytes()

    def part(self, mail_id: str, sha256: str) -> bytes | None:
        path = self.data / "mails" / mail_id / sha256
        return path.read_bytes() if plain_name(sha256) and path.exists() else None


class SetupFiles:
    """The client's setup: ``profile.yaml``, ``connectors.yaml``, ``tables/``, ``templates/`` and ``outputs/``."""

    def __init__(self, data: Path, builtin: Path = BUILTIN_TEMPLATES) -> None:
        self.data = data
        self.tables = data / "tables"
        self.templates = data / "templates"
        self.outputs = data / "outputs"
        self.builtin = builtin
        self._profile: tuple[tuple[int, int], Profile] | None = None

    def profile(self) -> Profile:
        path = self.data / "profile.yaml"
        stat = path.stat()
        version = (stat.st_mtime_ns, stat.st_size)
        if self._profile is None or self._profile[0] != version:
            self._profile = (version, load_profile(path))
        return self._profile[1]

    def save_profile(self, profile: Profile) -> None:
        write_atomic(self.data / "profile.yaml", to_yaml(profile).encode("utf-8"))

    def profile_yaml(self) -> str:
        return (self.data / "profile.yaml").read_text(encoding="utf-8")

    def connectors(self) -> list[ConnectorDef]:
        path = self.data / "connectors.yaml"
        items = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
        return [ConnectorDef.model_validate(item) for item in items or []]

    def save_connectors(self, connectors: list[ConnectorDef]) -> None:
        items = [c.model_dump(mode="json", exclude_defaults=True) for c in connectors]
        write_atomic(self.data / "connectors.yaml", yaml.safe_dump(items, sort_keys=False).encode("utf-8"))

    def template_names(self) -> list[str]:
        """The client's templates and the shipped ones, by file name."""
        folders = [f for f in (self.templates, self.builtin) if f.is_dir()]
        return sorted({p.name for f in folders for p in f.iterdir() if p.is_file() and plain_name(p.name)})

    def template(self, name: str) -> str | None:
        """A template by file name: the client's own, else the shipped one, as the renderer looks it up."""
        found = next((f / name for f in (self.templates, self.builtin) if (f / name).is_file()), None)
        return found.read_text(encoding="utf-8") if found is not None and plain_name(name) else None

    def save_template(self, name: str, text: str) -> None:
        write_atomic(self.templates / name, text.encode("utf-8"))

    def table_path(self, file: str) -> Path:
        return self.tables / file

    def save_table(self, file: str, data: bytes) -> None:
        write_atomic(self.tables / file, data)

    def output(self, order_no: str, filename: str) -> Path:
        return self.outputs / order_no / filename
