"""Self-checks of the synthetic desks in data/: every tag, surface and cell is recomputed from the files."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date
from email import policy
from email.parser import BytesParser
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

from bench.desk.catalog import LEGAL_FORMS
from bench.desk.config import HISTORY_END
from bench.desk.entities import SHAPE_FIELDS
from bench.desk.text import blocked, fold, name_key, site_abbrev
from bench.gen.bayes import mode_of
from bench.gen.setups import HARD, SETUPS, Setup
from bench.gen.tables import BIG_TOKENS
from bench.gen.tags import differs
from bench.generate import build, install
from bench.mailgen.lexicon import load_lexicons
from bench.mailgen.lists import XLSX, pdf_strings
from bench.truth import TruthRecord, load_truth
from sub_qperator.engine.limits import CHARS_PER_TOKEN
from sub_qperator.fieldtypes import canonical, parse, read_surface
from sub_qperator.mail import xlsx_to_text
from sub_qperator.profile import load_profile

ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("BENCH_DATA", ROOT / "data"))  # another folder of desks, e.g. a scratch build
PROFILE = load_profile(ROOT / "profiles" / "road-freight.yaml")
FIELDS = {f.key: f for f in PROFILE.fields}
TYPED = ("date", "time", "weight", "integer", "decimal")
CUSTOMER_CODES = ("customer_code", "invoice_party_code")
SITE_CODES = ("load_site_code", "unload_site_code")
# Frozen flaw of desk-v1: three renamed group companies invoice to their old code, absent from customers.csv.
ORPHAN_INVOICE = {"BRENNFOODUI01": "NIDDKFOODUI01", "VERNASTEWAA01": "VERBRSTEWAA01", "RIJVLPAPBRU01": "SCHELPAPBRU01"}
DESKS = {"desk-v1": (SETUPS["v1"], ORPHAN_INVOICE), "desk-v2": (SETUPS["v2"], {})}
MAX_PRINCIPAL_MAILS = 5


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read_mail(raw: bytes) -> tuple[str, str, bool]:
    """The mail as a reader gets it (headers, body, attachments as text), its body alone, and whether a PDF came with it."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    head = "\n".join(f"{h}: {msg[h]}" for h in ("From", "To", "Cc", "Subject") if msg[h])
    body = msg.get_body(("plain",)).get_content()
    files, pdf = [], False
    for part in msg.iter_attachments():
        data = part.get_content()
        if part.get_content_type() == XLSX:
            files.append(xlsx_to_text(data))
        elif part.get_content_type() == "application/pdf":
            files.append("\n".join(pdf_strings(data)))
            pdf = True
    return "\n".join([head + "\n\n" + body, *files]), body, pdf


@pytest.fixture(scope="module", params=sorted(DESKS))
def desk(request: pytest.FixtureRequest) -> dict[str, Any]:
    data = DATA_ROOT / request.param
    if not (data / "manifest.json").exists():
        pytest.skip(f"run bench.generate for {request.param} first")
    setup, orphans = DESKS[request.param]
    latent = json.loads((data / "latent" / "habits.json").read_text(encoding="utf-8"))
    canon = {e["old"]: e["new"] for e in latent["drift"] if e["kind"] == "site_migration"}
    orders = read_csv(data / "tables" / "orders.csv")
    lanes: dict[tuple[str, str, str], list[dict[str, str]]] = defaultdict(list)
    used: dict[str, set[str]] = defaultdict(set)
    for row in orders:
        lanes[(row["customer_code"], canon.get(row["load_site_code"], row["load_site_code"]),
               canon.get(row["unload_site_code"], row["unload_site_code"]))].append(row)
        used[row["customer_code"]].update(row[k] for k in SITE_CODES)
    mails = {}
    for split in ("dev", "test"):
        for path in sorted((data / "truth" / split).glob("*.json")):
            text, body, pdf = read_mail((data / "mails" / split / f"{path.stem}.eml").read_bytes())
            mails[path.stem] = {"truths": load_truth(path), "text": text, "body": body, "pdf": pdf}
    return {
        "name": request.param, "data": data, "setup": setup, "orphans": orphans, "mails": mails,
        "orders": orders, "lanes": lanes, "used": used, "canon": canon, "latent": latent,
        "manifest": json.loads((data / "manifest.json").read_text(encoding="utf-8")),
        "customers": {r["code"]: r for r in read_csv(data / "tables" / "customers.csv")},
        "sites": {r["code"]: r for r in read_csv(data / "tables" / "sites.csv")},
        "modes": json.loads((data / "latent" / "test_modes.json").read_text(encoding="utf-8")),
    }


def records(desk: dict[str, Any]) -> list[tuple[TruthRecord, str]]:
    return [(t, m["text"]) for m in desk["mails"].values() for t in m["truths"]]


def modes_of(desk: dict[str, Any], truth: TruthRecord) -> dict[str, Any]:
    entry = desk["modes"][truth.mail_id]
    return entry["fields"] if "fields" in entry else entry["orders"][truth.order_index]["fields"]


def short_name(name: str) -> str:
    forms = sorted({f for fs in LEGAL_FORMS.values() for f in fs}, key=len, reverse=True)
    return next((name[: -len(f) - 1] for f in forms if name.endswith(f" {f}")), name)


def extra_folders(desk: dict[str, Any]) -> list[str]:
    return ["distractors"] if desk["setup"].distractors else []


# --- files -----------------------------------------------------------------------------------------


def test_eml_files_are_well_formed(desk: dict[str, Any]) -> None:
    for plan in desk["setup"].splits:
        files = sorted((desk["data"] / "mails" / plan.name).glob("*.eml"))
        assert len(files) == plan.natural + plan.boosters
        for path in files:
            raw = path.read_bytes()
            assert b"\r" not in raw and max(len(line) for line in raw.split(b"\n")) <= 998
            msg = BytesParser(policy=policy.default).parsebytes(raw)
            assert all(msg[h] for h in ("From", "To", "Date", "Subject", "Message-ID"))
            assert msg.get_body(("plain",)) is not None


def test_truths_validate_with_every_field(desk: dict[str, Any]) -> None:
    for mail_id, mail in desk["mails"].items():
        truths = mail["truths"]
        assert [t.order_index for t in truths] == list(range(len(truths)))
        assert {t.order_count for t in truths} == {len(truths)} and {t.mail_id for t in truths} == {mail_id}
        assert len({(t.sender, t.style, t.received_at, t.booster) for t in truths}) == 1
    for truth, _ in records(desk):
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


def test_splits_lie_after_the_history(desk: dict[str, Any]) -> None:
    refs = {r[k] for r in desk["orders"] for k in ("customer_reference", "load_reference", "unload_reference")}
    plans = {p.name: p for p in desk["setup"].splits}
    seen: set[str] = set()
    for truth, _ in records(desk):
        plan = plans[truth.split]
        assert plan.first <= truth.received_at.date() <= plan.last
        for key in ("load_date", "unload_date"):
            if truth.fields[key].expected:
                assert date.fromisoformat(truth.fields[key].expected) > HISTORY_END
        for key in ("customer_reference", "load_reference", "unload_reference"):
            assert not truth.fields[key].expected or truth.fields[key].expected not in refs
        ref = truth.fields["customer_reference"].expected
        assert not ref or ref not in seen, (truth.mail_id, ref)
        seen.add(ref)


# --- what the mail says ------------------------------------------------------------------------------


def test_stated_surfaces_appear_and_read_back(desk: dict[str, Any]) -> None:
    for truth, text in records(desk):
        for key, ft in truth.fields.items():
            if not ft.stated:
                continue
            assert ft.surface and ft.surface in text, (truth.mail_id, truth.order_index, key, ft.surface)
            field = FIELDS[key]
            relative = key == "load_date" and truth.challenge_detail["load_date_kind"] == "relative"
            if field.type in TYPED and not relative:
                value = read_surface(field, ft.surface, truth.received_at.date())
                assert canonical(value) == ft.expected, (truth.mail_id, truth.order_index, key, ft.surface)


def test_each_load_of_a_list_has_its_own_row(desk: dict[str, Any]) -> None:
    for mail in desk["mails"].values():
        truths = mail["truths"]
        if len(truths) < 2:
            continue
        rows = {(t.customer_code, t.lane, t.fields["load_date"].expected) for t in truths}
        assert len(rows) == len(truths), truths[0].mail_id
        assert len({t.lane for t in truths}) >= 2 or len({t.customer_code for t in truths}) >= 2
        assert len({t.fields["load_date"].expected for t in truths}) >= 2


def written_weights(kg: int) -> set[str]:
    grouped = f"{kg:,}"
    return {str(kg), grouped, grouped.replace(",", "."), grouped.replace(",", " "), grouped.replace(",", " ")}


def test_unstated_distinctive_values_stay_out(desk: dict[str, Any]) -> None:
    for truth, text in records(desk):
        f = truth.fields
        stated_ref = f["customer_reference"].expected if f["customer_reference"].stated else None
        for key in ("load_reference", "unload_reference"):
            if f[key].expected and not f[key].stated and f[key].expected != stated_ref:
                assert f[key].expected not in text, (truth.mail_id, key)
        weight = f["gross_weight_kg"]
        habit = modes_of(desk, truth)["gross_weight_kg"]["habit_mode"]
        if not weight.stated and weight.expected != habit and int(weight.expected) >= 1000:
            for form in written_weights(int(weight.expected)):
                assert not re.search(rf"(?<![\d.,]){re.escape(form)}(?!\d)", text), (truth.mail_id, form)


# --- tables ------------------------------------------------------------------------------------------


def test_order_cells_are_valid(desk: dict[str, Any]) -> None:
    folders = ["tables", *extra_folders(desk)]
    customers = {r["code"] for f in folders for r in read_csv(desk["data"] / f / "customers.csv")}
    sites = {r["code"] for f in folders for r in read_csv(desk["data"] / f / "sites.csv")}
    start = desk["manifest"]["history"]["start"]
    for folder in folders:
        with (desk["data"] / folder / "orders.csv").open(encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            assert reader.fieldnames == ["order_no", "order_date", *PROFILE.keys]
            for row in reader:
                assert start <= row["order_date"] <= HISTORY_END.isoformat()
                for key in PROFILE.keys:
                    if row[key]:
                        assert not parse(FIELDS[key], row[key]).reformatted, (row["order_no"], key, row[key])
                assert row["customer_code"] in customers
                assert row["invoice_party_code"] in customers or desk["orphans"].get(row["customer_code"]) == row[
                    "invoice_party_code"], row["order_no"]
                assert row["load_site_code"] in sites and row["unload_site_code"] in sites


def test_codes_and_names_are_unique(desk: dict[str, Any]) -> None:
    folders = ["tables", *extra_folders(desk)]
    customers = [r for f in folders for r in read_csv(desk["data"] / f / "customers.csv")]
    sites = [r for f in folders for r in read_csv(desk["data"] / f / "sites.csv")]
    assert len({c["code"] for c in customers}) == len(customers)
    assert len({c["name"] for c in customers}) == len(customers)
    assert len({s["code"] for s in sites}) == len(sites)
    orders = [r for f in folders for r in read_csv(desk["data"] / f / "orders.csv")]
    assert len({o["order_no"] for o in orders}) == len(orders)


def test_no_real_company_names(desk: dict[str, Any]) -> None:
    folders = ["tables", *extra_folders(desk)]
    texts = [r["name"] for f in folders for r in read_csv(desk["data"] / f / "customers.csv")]
    texts += [r["name"] for f in folders for r in read_csv(desk["data"] / f / "sites.csv")]
    texts += [m["text"] for m in desk["mails"].values()]
    hits = [(word, t[:60]) for t in texts if (word := blocked(t))]
    assert not hits
    domains = [r["email_domain"] for f in folders for r in read_csv(desk["data"] / f / "customers.csv")]
    assert all(d.endswith(".example") for d in domains)


# --- challenge tags, recomputed from the files --------------------------------------------------------


def candidates(desk: dict[str, Any], truth: TruthRecord, key: str, kind: str, surface: str) -> list[str]:
    target = desk["sites"][truth.fields[key].expected]
    latent = desk["latent"]["sites"]
    used = desk["used"][truth.customer_code]

    def place(s: dict[str, str]) -> tuple[str, str, str]:
        return fold(s["street"]).lower(), s["postcode"], s["city"]

    out = []
    for code, s in desk["sites"].items():
        same_city = s["city"] == target["city"] and s["country"] == target["country"]
        owned = latent[code]["owner"] == truth.customer_code
        fits = {
            "full": place(s) == place(target) and name_key(s["name"]) == name_key(target["name"]),
            "name_city": name_key(s["name"]) == name_key(target["name"]) and same_city,
            "address": place(s) == place(target),
            "abbrev": site_abbrev(s["name"]) == surface and (code in used or owned or same_city),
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
    return mode_of([r[key] for r in rows])[0]


def customer_tokens(desk: dict[str, Any]) -> Counter:
    if "tokens" not in desk:
        lines = (desk["data"] / "tables" / "orders.csv").read_text(encoding="utf-8").splitlines(keepends=True)
        chars: Counter = Counter()
        for line, row in zip(lines[1:], desk["orders"], strict=True):
            chars[row["customer_code"]] += len(line)
        desk["tokens"] = Counter({c: round(n / CHARS_PER_TOKEN) for c, n in chars.items()})
    return desk["tokens"]


def recompute_tags(desk: dict[str, Any], truth: TruthRecord, mail: dict[str, Any]) -> set[str]:
    f, detail, tags, text = truth.fields, truth.challenge_detail, set(), mail["text"]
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
    modes = modes_of(desk, truth)
    if any(f[k].stated and differs(k, f[k].expected, modes[k]["habit_mode"]) for k in SHAPE_FIELDS):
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
    stated = [ft.surface for k, ft in f.items() if ft.stated and k != "customer_code"]
    if mail["pdf"] and any(s not in mail["body"] for s in stated):
        tags.add("pdf_only")
    test_only = {i for lex in load_lexicons().values() for i in lex.test_only}
    if set(truth.template_ids) & test_only:
        tags.add("unseen_template")
    if desk["setup"].config.name != "v1":
        truths = mail["truths"]
        if len(truths) > 1:
            tags.add("multi_load")
        if len({t.customer_code for t in truths}) > 1:
            tags.add("multi_principal")
        if customer_tokens(desk)[truth.customer_code] > BIG_TOKENS:
            tags.add("big_customer")
    return tags


def test_challenge_tags_match_the_files(desk: dict[str, Any]) -> None:
    for mail in desk["mails"].values():
        for truth in mail["truths"]:
            assert recompute_tags(desk, truth, mail) == set(truth.challenges), (truth.mail_id, truth.order_index)


def test_hard_tags_reach_their_minimum(desk: dict[str, Any]) -> None:
    setup: Setup = desk["setup"]
    for plan in setup.splits:
        mails = [m["truths"] for m in desk["mails"].values() if m["truths"][0].split == plan.name]
        counts = Counter(c for truths in mails for c in {c for t in truths for c in t.challenges})
        assert {t: counts[t] for t in HARD if counts[t] < plan.minimum} == {}
        assert sum(truths[0].booster for truths in mails) == plan.boosters
        if plan.name == "dev":
            assert "unseen_template" not in counts
        if plan.principals:
            assert plan.principals <= counts["multi_principal"] <= MAX_PRINCIPAL_MAILS
            share = sum(len(truths) > 1 for truths in mails) / len(mails)
            assert abs(share - plan.lists) < 0.05, share


def test_big_customers_need_more_than_a_window(desk: dict[str, Any]) -> None:
    if desk["setup"].config.name == "v1":
        pytest.skip("desk v1 has no big customers")
    tokens = customer_tokens(desk)
    assert desk["manifest"]["counts"]["big_customers"] == sum(n > BIG_TOKENS for n in tokens.values()) >= 3
    assert 1_950_000 <= desk["manifest"]["tokens"]["core_history"] <= 2_250_000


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


def same_content(name: str, a: bytes, b: bytes) -> bool:
    """The same file but for line endings and, in a mail, how its spreadsheets were deflated."""
    a, b = a.replace(b"\r\n", b"\n"), b.replace(b"\r\n", b"\n")
    return a == b or (name.endswith(".eml") and mail_parts(a) == mail_parts(b))


def mail_parts(raw: bytes) -> list[Any]:
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    out: list[Any] = [sorted(msg.items())]
    for part in msg.walk():
        if part.is_multipart():
            continue
        data = part.get_payload(decode=True)
        if part.get_content_type() == XLSX:
            book = zipfile.ZipFile(BytesIO(data))
            data = [(i.filename, i.date_time, book.read(i)) for i in book.infolist()]
        out.append((sorted(part.items()), data))
    return out


def test_same_seed_gives_the_same_bytes(desk: dict[str, Any], tmp_path: Path) -> None:
    manifest = desk["manifest"]
    for name, entry in manifest["files"].items():
        assert entry["sha256"] == hashlib.sha256((desk["data"] / name).read_bytes()).hexdigest(), name
    build(tmp_path, manifest["seed"], desk["name"], desk["setup"])
    if sys.platform == "win32":
        assert (tmp_path / "manifest.json").read_bytes() == (desk["data"] / "manifest.json").read_bytes()
        return
    # The committed desks were built on Windows: elsewhere line endings and zlib's deflated bytes may differ,
    # so each file is held to the same content and the manifest to the same entries but those files' sizes and hashes.
    rebuilt = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    committed = json.loads((desk["data"] / "manifest.json").read_text(encoding="utf-8"))
    assert rebuilt["files"].keys() == committed["files"].keys()
    for name in list(committed["files"]):
        new, old = (tmp_path / name).read_bytes(), (desk["data"] / name).read_bytes()
        assert same_content(name, new, old), name
        if new != old:
            for entry in (rebuilt["files"][name], committed["files"][name]):
                for key in ("sha256", "chars", "est_tokens"):
                    entry.pop(key, None)
    assert rebuilt == committed
