"""A table copied from the desk's database: the query is one read, the URL is named by an environment variable."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from sub_qperator.profile import load_profile, to_yaml
from sub_qperator.types import Profile, TableDef, TableSource, read_only_query

PROFILE: dict[str, Any] = {
    "name": "t",
    "tables": [
        {"name": "orders", "role": "history", "file": "orders.csv", "key": "order_no", "customer": "customer_code",
         "date": "order_date", "source": {"url_env": "DESK_DB_URL", "query": "SELECT * FROM orders"}},
        {"name": "customers", "role": "directory", "file": "customers.csv", "key": "code"},
    ],
    "fields": [{"key": "customer_code", "label": "Customer", "type": "code", "table": "customers"}],
}


@pytest.mark.parametrize("query", [
    "SELECT * FROM orders",
    "select order_no from orders;",
    "  WITH recent AS (SELECT * FROM orders) SELECT * FROM recent ;  ",
    "SELECT update_date, replace(name, 'a', 'b') AS created_by FROM orders",
    "SELECT * FROM orders WHERE note = 'please DELETE this; DROP TABLE x'",
    "SELECT 'it''s; INSERT' AS x",
    "SELECT * FROM orders -- then DROP TABLE orders; please",
    "SELECT /* INSERT INTO x; */ order_no FROM orders",
])
def test_a_single_read_passes(query: str) -> None:
    assert read_only_query(query) == query


@pytest.mark.parametrize("query", [
    "", "  ;  ", "-- only a comment",
    "DELETE FROM orders",
    "UPDATE orders SET x = 1",
    "INSERT INTO orders VALUES (1)",
    "SELECT 1; SELECT 2",
    "SELECT 1; DROP TABLE orders",
    "SELECT * INTO backup FROM orders",
    "WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone",
    "SELECT * FROM orders FOR UPDATE",
    "with x as (select 1) select * from x; truncate orders",
    "PRAGMA table_info(orders)",
    "EXPLAIN SELECT 1",
])
def test_anything_but_one_read_is_refused(query: str) -> None:
    with pytest.raises(ValueError):
        read_only_query(query)


@pytest.mark.parametrize("word", ["MERGE", "Create", "alter", "grant", "revoke", "copy", "call", "exec", "lock",
                                  "attach", "execute", "upsert"])
def test_every_writing_keyword_is_refused_as_a_whole_word(word: str) -> None:
    with pytest.raises(ValueError, match=word.upper()):
        read_only_query(f"SELECT * FROM orders WHERE {word} = 1")


def test_a_source_needs_an_environment_variable_name_and_a_read() -> None:
    source = TableSource(url_env="DESK_DB_URL", query="SELECT 1")
    assert source.kind == "sql"
    for name in ("desk_db_url", "1DB", "DESK-DB", "postgresql://u:p@h/db", "A" * 65, ""):
        with pytest.raises(ValidationError):
            TableSource(url_env=name, query="SELECT 1")
    TableSource(url_env="A" * 64, query="SELECT 1")
    with pytest.raises(ValidationError, match="only reads"):
        TableSource(url_env="DESK_DB_URL", query="SELECT 1 INTO x")
    with pytest.raises(ValidationError):
        TableSource(kind="rest", url_env="DESK_DB_URL", query="SELECT 1")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        TableSource(url_env="DESK_DB_URL", query="SELECT 1", url="sqlite://")  # type: ignore[call-arg]


def test_a_table_holds_its_source_or_none() -> None:
    plain = TableDef(name="c", role="directory", file="c.csv", key="code")
    assert plain.source is None
    profile = Profile.model_validate(PROFILE)
    assert profile.tables[0].source == TableSource(url_env="DESK_DB_URL", query="SELECT * FROM orders")


def test_a_profile_with_a_source_round_trips_through_yaml() -> None:
    profile = Profile.model_validate(PROFILE)
    text = to_yaml(profile)
    assert load_profile(text) == profile
    assert text.count("source:") == 1 and "DESK_DB_URL" in text


def test_a_bad_source_in_a_profile_is_refused_with_its_path() -> None:
    data = copy.deepcopy(PROFILE)
    data["tables"][0]["source"]["query"] = "DROP TABLE orders"
    with pytest.raises(ValidationError) as caught:
        Profile.model_validate(data)
    assert caught.value.errors()[0]["loc"][:4] == ("tables", 0, "source", "query")
