from __future__ import annotations

import copy
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

import pytest
from _support import make_mail
from pydantic import ValidationError

from sub_qperator.profile import load_profile, profile_hash, to_yaml
from sub_qperator.types import Attachment, Mail, Profile


def test_road_freight_profile_loads(profile: Profile) -> None:
    assert len(profile.fields) == 21
    assert sum(f.required for f in profile.fields) == 14
    assert profile.history is not None and profile.history.name == "orders"
    assert {t.name for t in profile.directories} == {"customers", "sites", "offices", "departments"}


def test_profile_yaml_round_trip(profile: Profile) -> None:
    again = load_profile(to_yaml(profile))
    assert again == profile
    assert profile_hash(again) == profile_hash(profile)


BASE: dict[str, Any] = {
    "name": "t",
    "tables": [
        {"name": "orders", "role": "history", "file": "o.csv", "key": "order_no", "customer": "c", "date": "d"},
        {"name": "customers", "role": "directory", "file": "c.csv", "key": "code"},
    ],
    "fields": [{"key": "customer_code", "label": "Customer", "type": "code", "table": "customers"}],
}


def _with(change) -> dict[str, Any]:
    data = copy.deepcopy(BASE)
    change(data)
    return data


def test_base_profile_is_valid() -> None:
    Profile.model_validate(BASE)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["fields"].append(dict(d["fields"][0])), "field keys must be unique"),
        (lambda d: d["fields"].append({"key": "kind", "label": "K", "type": "enum"}), "enum field kind needs values"),
        (lambda d: d["fields"].append({"key": "site", "label": "S", "type": "code"}), "code field site needs a table"),
        (lambda d: d["fields"].append({"key": "x", "label": "X", "type": "code", "table": "orders"}), "not a directory table"),
        (lambda d: d["tables"].append({**d["tables"][0], "name": "orders2"}), "at most one history table"),
        (lambda d: d["fields"].append({"key": "load_date", "label": "D", "type": "date", "origin": "habit"}), "never comes from habit"),
        (lambda d: d["fields"].append({"key": "Bad-Key", "label": "B", "type": "text"}), "snake_case"),
        (lambda d: d["fields"].append({"key": "t", "label": "T", "type": "text", "values": ["a"]}), "only an enum field has values"),
        (lambda d: d["tables"].append({"name": "h", "role": "history", "file": "h.csv", "key": "k"}), "names its customer and date"),
        (lambda d: d["tables"][1].update(file="../x.csv"), "plain file name"),
        (lambda d: d["tables"][1].update(file="sub/c.csv"), "plain file name"),
        (lambda d: d["tables"][1].update(file="C:c.csv"), "plain file name"),
        (lambda d: d["tables"][1].update(file=".c.csv"), "plain file name"),
        (lambda d: d.update(watch=["customer_code", "colour"]), "watch names fields the profile does not have: colour"),
    ],
)
def test_invalid_profiles_fail_clearly(change, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Profile.model_validate(_with(change))


def test_watch_takes_the_profiles_fields_or_none(profile: Profile) -> None:
    assert Profile.model_validate(BASE).watch == []
    assert Profile.model_validate({**BASE, "watch": ["customer_code"]}).watch == ["customer_code"]
    assert "department_code" in profile.watch


def test_order_model_types_values(profile: Profile) -> None:
    model = profile.order_model()
    order = model.model_validate(
        {"load_date": "2026-12-08", "load_time": "08:30", "loading_meters": "13.60", "package_count": 33, "gross_weight_kg": 24000}
    )
    assert order.load_date == date(2026, 12, 8)
    assert order.load_time == time(8, 30)
    assert order.loading_meters == Decimal("13.60")
    dumped = order.model_dump(mode="json")
    assert dumped["load_date"] == "2026-12-08"
    assert dumped["load_time"] == "08:30"
    assert dumped["loading_meters"] == 13.6 and isinstance(dumped["loading_meters"], float)
    assert dumped["package_count"] == 33
    assert dumped["customer_code"] is None


def test_order_model_is_cached(profile: Profile) -> None:
    assert profile.order_model() is profile.order_model()


def test_order_model_rejects_extra_keys(profile: Profile) -> None:
    with pytest.raises(ValidationError):
        profile.order_model().model_validate({"colour": "red"})


def test_order_model_rejects_a_bad_date(profile: Profile) -> None:
    with pytest.raises(ValidationError):
        profile.order_model().model_validate({"load_date": "tomorrow"})


def test_mail_text_is_deterministic_and_includes_attachments() -> None:
    attachment = Attachment(filename="lines.csv", content_type="text/csv", size=10, sha256="ab", text="sku,qty\nA,1\n")
    blob = Attachment(filename="scan.pdf", content_type="application/pdf", size=10, sha256="cd", to_model=True)
    mail = make_mail(cc=["boss@acme.be"], attachments=[attachment, blob])
    text = mail.text()
    assert text == make_mail(cc=["boss@acme.be"], attachments=[attachment, blob]).text()
    assert text.startswith("From: Jan Peeters <jan@acme.be>\nTo: orders@desk.example\nCc: boss@acme.be\n")
    assert "Date: 2026-12-01T09:00:00+00:00\nSubject: Transport order\n\nDear desk," in text
    assert text.endswith("=== Attachment: lines.csv ===\nsku,qty\nA,1")
    assert "scan.pdf" not in text


@pytest.mark.parametrize(
    ("sender", "domain"),
    [("Jan <Jan@Sub.ACME.be>", "sub.acme.be"), ("jan@acme.be", "acme.be"), ("unknown", ""),
     ("a@first.com via b@second.org", "second.org")],
)
def test_mail_sender_domain(sender: str, domain: str) -> None:
    assert make_mail(sender=sender).sender_domain == domain


def test_mail_requires_aware_time() -> None:
    with pytest.raises(ValidationError):
        make_mail(received_at=datetime(2026, 12, 1, 9, 0))
    assert make_mail(received_at=datetime(2026, 12, 1, tzinfo=UTC)).received_at.tzinfo is not None


def test_mail_rejects_unknown_keys() -> None:
    with pytest.raises(ValidationError):
        Mail.model_validate({**make_mail().model_dump(), "spam": True})
