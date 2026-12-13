"""What can go wrong, said without HTTP. The one handler in main.py maps each kind to a status code."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import ValidationError


class DomainError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFound(DomainError):
    pass


class Conflict(DomainError):
    pass


class Unauthorized(DomainError):
    pass


class Held(DomainError):
    """The budget refuses the call."""


class Unreachable(DomainError):
    """A system of the desk (its database) could not be reached or answered with an error."""


@dataclass(frozen=True)
class FieldError:
    loc: tuple[str | int, ...]
    msg: str
    type: str = "invalid"


class Invalid(DomainError):
    """Input that cannot be used; ``errors`` name the paths in FastAPI's shape, e.g. ``("body", "values", key)``."""

    def __init__(self, message: str, errors: list[FieldError] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []

    @classmethod
    def of(cls, exc: ValidationError, message: str, prefix: tuple[str | int, ...] = ()) -> Invalid:
        return cls(message, [FieldError((*prefix, *e["loc"]), e["msg"], e["type"]) for e in exc.errors()])


def unique_names(names: list[str], kind: str) -> None:
    """Refuse a request body (a list) in which two items share a name."""
    errors = [FieldError(("body", i, "name"), f"Another {kind.lower()} has this name.")
              for i, name in enumerate(names) if names.index(name) != i]
    if errors:
        raise Invalid(f"{kind} names must be unique.", errors)


class BadTemplate(Invalid):
    """A template that does not compile or render, and the template's line when it is known."""

    def __init__(self, message: str, line: int | None = None) -> None:
        super().__init__(message)
        self.line = line
