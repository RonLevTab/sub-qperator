"""Self-checks of the synthetic desk in data/desk-v1: every tag, surface and cell is recomputed from the files."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from email import policy
from email.parser import BytesParser
from pathlib import Path
from typing import Any

import pytest

from bench import deskmodel as dm
from bench.generate import HARD, SPLITS, build, differs, install
from bench.mailgen.lexicon import load_lexicons
from bench.truth import TruthRecord, load_truths
from contextdesk.fieldtypes import canonical, parse, read_surface
from contextdesk.profile import load_profile

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "desk-v1"
PROFILE = load_profile(ROOT / "profiles" / "road-freight.yaml")
FIELDS = {f.key: f for f in PROFILE.fields}
TYPED = ("date", "time", "weight", "integer", "decimal")
CUSTOMER_CODES = ("customer_code", "invoice_party_code")
SITE_CODES = ("load_site_code", "unload_site_code")
# Frozen flaw of desk-v1: three renamed group companies invoice to their old code, absent from customers.csv.
ORPHAN_INVOICE = {"BRENNFOODUI01": "NIDDKFOODUI01", "VERNASTEWAA01": "VERBRSTEWAA01", "RIJVLPAPBRU01": "SCHELPAPBRU01"}

pytestmark = pytest.mark.skipif(not (DATA / "manifest.json").exists(), reason="run bench.generate first")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def desk() -> dict[str, Any]:
    latent = json.loads((DATA / "latent" / "habits.json").read_text(encoding="utf-8"))
    canon = {e["old"]: e["new"] for e in latent["drift"] if e["kind"] == "site_migration"}
    orders = read_csv(DATA / "tables" / "orders.csv")
    lanes: dict[tuple[str, str, str], list[dict[str, str]]] = defaultdict(list)
    for row in orders:
        lanes[(row["customer_code"], canon.get(row["load_site_code"], row["load_site_code"]),
               canon.get(row["unload_site_code"], row["unload_site_code"]))].append(row)
    return {
        "orders": orders, "lanes": lanes, "canon": canon, "latent": latent,
        "customers": {r["code"]: r for r in read_csv(DATA / "tables" / "customers.csv")},
        "sites": {r["code"]: r for r in read_csv(DATA / "tables" / "sites.csv")},
        "modes": json.loads((DATA / "latent" / "test_modes.json").read_text(encoding="utf-8")),
    }


@pytest.fixture(scope="module")
def mails() -> dict[str, tuple[TruthRecord, str]]:
    out = {}
    for split in ("dev", "test"):
        for truth in load_truths(DATA / "truth" / split):
            raw = (DATA / "mails" / split / f"{truth.mail_id}.eml").read_bytes()
            msg = BytesParser(policy=policy.default).parsebytes(raw)
            head = "\n".join(f"{h}: {msg[h]}" for h in ("From", "To", "Cc", "Subject") if msg[h])
            out[truth.mail_id] = (truth, head + "\n\n" + msg.get_body(("plain",)).get_content())
    return out


def short_name(name: str) -> str:
    forms = sorted({f for fs in dm.LEGAL_FORMS.values() for f in fs}, key=len, reverse=True)
    return next((name[: -len(f) - 1] for f in forms if name.endswith(f" {f}")), name)


# --- files -----------------------------------------------------------------------------------------


def test_eml_files_are_well_formed() -> None:
    for split, plan in (("dev", SPLITS[0]), ("test", SPLITS[1])):
        files = sorted((DATA / "mails" / split).glob("*.eml"))
        assert len(files) == plan.natural + plan.boosters
        for path in files:
            raw = path.read_bytes()
            assert b"\r" not in raw and max(len(line) for line in raw.split(b"\n")) <= 998
            msg = BytesParser(policy=policy.default).parsebytes(raw)
            assert all(msg[h] for h in ("From", "To", "Date", "Subject", "Message-ID"))
            assert msg.get_body(("plain",)) is not None


def test_truths_validate_with_every_field(desk: dict[str, Any], mails: dict[str, tuple[TruthRecord, str]]) -> None:
    for truth, _ in mails.values():
        assert list(truth.fields) == list(PROFILE.keys)
        assert truth.customer_code in desk["customers"]
        for key, ft in truth.fields.items():
            if ft.expected:
                assert not parse(FIELDS[key], ft.expected).reformatted, (truth.mail_id, key, ft.expected)
            if key in CUSTOMER_CODES and ft.expected:
                assert ft.expected in desk["customers"]
            if key in SITE_CODES:
                assert ft.expected in desk["sites"] and desk["sites"][ft.expected]["active"] == "Y"
            assert ft.basis != "mail" or ft.stated


def test_splits_lie_after_the_history(desk: dict[str, Any], mails: dict[str, tuple[TruthRecord, str]]) -> None:
    refs = {r[k] for r in desk["orders"] for k in ("customer_reference", "load_reference", "unload_reference")}
    plans = {p.name: p for p in SPLITS}
    for truth, _ in mails.values():
        plan = plans[truth.split]
        assert plan.first <= truth.received_at.date() <= plan.last
        for key in ("load_date", "unload_date"):
            if truth.fields[key].expected:
                assert date.fromisoformat(truth.fields[key].expected) > dm.HISTORY_END
        for key in ("customer_reference", "load_reference", "unload_reference"):
            assert not truth.fields[key].expected or truth.fields[key].expected not in refs


# --- what the mail says ------------------------------------------------------------------------------


def test_stated_surfaces_appear_and_read_back(mails: dict[str, tuple[TruthRecord, str]]) -> None:
    for truth, text in mails.values():
        for key, ft in truth.fields.items():
            if not ft.stated:
                continue
            assert ft.surface and ft.surface in text, (truth.mail_id, key, ft.surface)
            field = FIELDS[key]
            relative = key == "load_date" and truth.challenge_detail["load_date_kind"] == "relative"
            if field.type in TYPED and not relative:
                value = read_surface(field, ft.surface, truth.received_at.date())
                assert canonical(value) == ft.expected, (truth.mail_id, key, ft.surface)


def written_weights(kg: int) -> set[str]:
    grouped = f"{kg:,}"
    return {str(kg), grouped, grouped.replace(",", "."), grouped.replace(",", " "), grouped.replace(",", " ")}


def test_unstated_distinctive_values_stay_out(desk: dict[str, Any], mails: dict[str, tuple[TruthRecord, str]]) -> None:
    for truth, text in mails.values():
        f = truth.fields
        stated_ref = f["customer_reference"].expected if f["customer_reference"].stated else None
        for key in ("load_reference", "unload_reference"):
            if f[key].expected and not f[key].stated and f[key].expected != stated_ref:
                assert f[key].expected not in text, (truth.mail_id, key)
        weight = f["gross_weight_kg"]
        habit = desk["modes"][truth.mail_id]["fields"]["gross_weight_kg"]["habit_mode"]
        if not weight.stated and weight.expected != habit and int(weight.expected) >= 1000:
            for form in written_weights(int(weight.expected)):
                assert not re.search(rf"(?<![\d.,]){re.escape(form)}(?!\d)", text), (truth.mail_id, form)


# --- tables ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("folder", ["tables", "distractors"])
def test_order_cells_are_valid(folder: str, desk: dict[str, Any]) -> None:
    customers = set(desk["customers"]) | {r["code"] for r in read_csv(DATA / "distractors" / "customers.csv")}
    sites = set(desk["sites"]) | {r["code"] for r in read_csv(DATA / "distractors" / "sites.csv")}
    with (DATA / folder / "orders.csv").open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == ["order_no", "order_date", *PROFILE.keys]
        for row in reader:
            assert dm.HISTORY_START.isoformat() <= row["order_date"] <= dm.HISTORY_END.isoformat()
            for key in PROFILE.keys:
                if row[key]:
                    assert not parse(FIELDS[key], row[key]).reformatted, (row["order_no"], key, row[key])
            assert row["customer_code"] in customers
            assert row["invoice_party_code"] in customers or ORPHAN_INVOICE.get(row["customer_code"]) == row[
                "invoice_party_code"], row["order_no"]
            assert row["load_site_code"] in sites and row["unload_site_code"] in sites


def test_codes_and_names_are_unique() -> None:
    customers = read_csv(DATA / "tables" / "customers.csv") + read_csv(DATA / "distractors" / "customers.csv")
    sites = read_csv(DATA / "tables" / "sites.csv") + read_csv(DATA / "distractors" / "sites.csv")
    assert len({c["code"] for c in customers}) == len(customers)
    assert len({c["name"] for c in customers}) == len(customers)
    assert len({s["code"] for s in sites}) == len(sites)
    orders = read_csv(DATA / "tables" / "orders.csv") + read_csv(DATA / "distractors" / "orders.csv")
    assert len({o["order_no"] for o in orders}) == len(orders)


def test_no_real_company_names(mails: dict[str, tuple[TruthRecord, str]]) -> None:
    texts = [r["name"] for f in ("tables", "distractors") for r in read_csv(DATA / f / "customers.csv")]
    texts += [r["name"] for f in ("tables", "distractors") for r in read_csv(DATA / f / "sites.csv")]
    texts += [text for _, text in mails.values()]
    hits = [(word, t[:60]) for t in texts if (word := dm.blocked(t))]
    assert not hits
    domains = [r["email_domain"] for f in ("tables", "distractors") for r in read_csv(DATA / f / "customers.csv")]
    assert all(d.endswith(".example") for d in domains)


# --- challenge tags, recomputed from the files --------------------------------------------------------


def candidates(desk: dict[str, Any], truth: TruthRecord, key: str, kind: str, surface: str) -> list[str]:
    target = desk["sites"][truth.fields[key].expected]
    latent = desk["latent"]["sites"]
    used = {r[k] for r in desk["orders"] if r["customer_code"] == truth.customer_code for k in SITE_CODES}

    def place(s: dict[str, str]) -> tuple[str, str, str]:
        return dm.fold(s["street"]).lower(), s["postcode"], s["city"]

    out = []
    for code, s in desk["sites"].items():
        same_city = s["city"] == target["city"] and s["country"] == target["country"]
        owned = latent[code]["owner"] == truth.customer_code
        fits = {
            "full": place(s) == place(target) and dm.name_key(s["name"]) == dm.name_key(target["name"]),
            "name_city": dm.name_key(s["name"]) == dm.name_key(target["name"]) and same_city,
            "address": place(s) == place(target),
            "abbrev": dm.site_abbrev(s["name"]) == surface and (code in used or owned or same_city),
            "city": code in used and same_city,
            "alias_label": owned and latent[code]["alias"] == surface,
            "alias_city": owned and same_city,
        }[kind]
        if fits and s["active"] == "Y":
            out.append(code)
    return sorted(out)


def history_mode(desk: dict[str, Any], truth: TruthRecord, key: str) -> str:
    rows = desk["lanes"].get((truth.customer_code, *truth.lane)) or [
        r for r in desk["orders"] if r["customer_code"] == truth.customer_code]
    return dm.mode_of([r[key] for r in rows])[0]


def recompute_tags(desk: dict[str, Any], truth: TruthRecord, text: str) -> set[str]:
    f, detail, tags = truth.fields, truth.challenge_detail, set()
    customer = desk["customers"][truth.customer_code]
    sender = re.search(r"From: .*<[^@>]+@([^>]+)>", text)[1]
    if sender != customer["email_domain"]:
        tags.add("sender_not_customer")
        names = (customer["name"], short_name(customer["name"]), customer["email_domain"])
        if not any(n.casefold() in text.casefold() for n in names):
            tags.add("principal_unnamed")
    lane = desk["lanes"].get((truth.customer_code, *truth.lane))
    if not lane:
        tags.add("new_lane")
    elif (truth.received_at.date() - date.fromisoformat(lane[-1]["order_date"])).days > 60:
        tags.add("old_lane")
    sites = detail["sites"]
    for key, site in sites.items():
        assert candidates(desk, truth, key, site["kind"], f[key].surface) == site["candidates"], (truth.mail_id, key)
    if any(len(s["candidates"]) >= 2 for s in sites.values()):
        tags.add("ambiguous_site")
    modes = desk["modes"][truth.mail_id]["fields"]
    if any(f[k].stated and differs(k, f[k].expected, modes[k]["habit_mode"]) for k in dm.PROFILE_FIELDS):
        tags.add("mail_overrides_habit")
    for e in desk["latent"]["drift"]:
        if e["customer"] != truth.customer_code or date.fromisoformat(e["day"]) > truth.received_at.date():
            continue
        keys = [e["field"]] if e["field"] != "site" else [k for k in SITE_CODES if f[k].expected == e["new"]]
        for key in keys:
            by_history = not f[key].stated or len(sites.get(key, {}).get("candidates", [])) >= 2
            if by_history and f[key].expected == e["new"] and history_mode(desk, truth, key) != e["new"]:
                tags.add("drifted_habit")
    decoys = [d for d in detail.get("decoys", []) if d in text]
    if f["customer_reference"].stated and decoys:
        tags.add("reference_shape")
    if truth.style.startswith("quoted"):
        stale = detail["stale_order"]
        assert "\n>" in text and stale["customer_reference"] in text
        assert any(r["order_no"] == stale["order_no"] and r["customer_reference"] == stale["customer_reference"]
                   for r in desk["orders"])
        tags.add("quoted_stale_order")
    load = f["load_date"]
    if load.stated and read_surface(FIELDS["load_date"], load.surface, truth.received_at.date()) is None:
        tags.add("relative_date")
    if not load.stated and load.surface:
        tags.add("date_is_week")
    test_only = {i for lex in load_lexicons().values() for i in lex.test_only}
    if set(truth.template_ids) & test_only:
        tags.add("unseen_template")
    return tags


def test_challenge_tags_match_the_files(desk: dict[str, Any], mails: dict[str, tuple[TruthRecord, str]]) -> None:
    for truth, text in mails.values():
        assert recompute_tags(desk, truth, text) == set(truth.challenges), truth.mail_id


def test_hard_tags_reach_their_minimum(mails: dict[str, tuple[TruthRecord, str]]) -> None:
    for plan in SPLITS:
        truths = [t for t, _ in mails.values() if t.split == plan.name]
        counts = Counter(c for t in truths for c in t.challenges)
        assert {t: counts[t] for t in HARD if counts[t] < plan.minimum} == {}
        assert sum(t.booster for t in truths) == plan.boosters
        if plan.name == "dev":
            assert "unseen_template" not in counts


# --- the generator -----------------------------------------------------------------------------------


def test_install_never_rewrites_frozen_files(tmp_path: Path) -> None:
    stage, out = tmp_path / "stage", tmp_path / "out"
    for folder in (stage, out):
        (folder / "tables").mkdir(parents=True)
    (stage / "tables" / "orders.csv").write_text("a\n", encoding="utf-8")
    (out / "tables" / "orders.csv").write_text("b\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        install(stage, out)
    assert (out / "tables" / "orders.csv").read_text(encoding="utf-8") == "b\n"


def test_same_seed_gives_the_same_bytes(tmp_path: Path) -> None:
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    build(tmp_path, manifest["seed"], DATA.name)
    assert (tmp_path / "manifest.json").read_bytes() == (DATA / "manifest.json").read_bytes()
    for name, entry in manifest["files"].items():
        assert entry["sha256"] == hashlib.sha256((DATA / name).read_bytes()).hexdigest(), name
