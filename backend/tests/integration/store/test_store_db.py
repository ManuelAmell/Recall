"""Migración, conexión y transacciones."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from recall.store import db as store_db

EXPECTED_TABLES = {
    "sources",
    "episodes",
    "entities",
    "predicates",
    "commits",
    "facts",
    "fact_sources",
    "commit_ops",
    "summaries",
    "query_log",
    "facts_fts",
    "summaries_fts",
    "schema_version",
}


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row["name"] for row in rows}


def test_migrate_creates_all_tables(db: sqlite3.Connection) -> None:
    assert _tables(db) >= EXPECTED_TABLES
    triggers = {
        row["name"] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
    }
    assert {"trg_facts_fts_ai", "trg_summaries_fts_ai"} <= triggers


def test_migrate_is_idempotent(db: sqlite3.Connection) -> None:
    assert store_db.migrate(db) == []
    assert store_db.migrate(db) == []
    versions = db.execute("SELECT version FROM schema_version").fetchall()
    assert [row["version"] for row in versions] == [1]
    assert db.execute("SELECT COUNT(*) FROM predicates").fetchone()[0] == 10


def test_seed_predicates(db: sqlite3.Connection) -> None:
    row = db.execute("SELECT cardinality FROM predicates WHERE name = 'lives_in'").fetchone()
    assert row["cardinality"] == "one"
    row = db.execute("SELECT cardinality FROM predicates WHERE name = 'likes'").fetchone()
    assert row["cardinality"] == "many"


def test_foreign_keys_enforced(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT INTO episodes (id, source_id, content, content_hash, received_at)"
            " VALUES ('epi_x', 'src_missing', 'x', 'h', '2026-01-01T00:00:00Z')"
        )


def test_file_db_uses_wal_and_creates_dir(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "recall.db"
    conn = store_db.connect(path)
    try:
        assert store_db.migrate(conn) == [1]
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        conn.close()
    assert path.exists()


def test_default_path_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("RECALL_DB_PATH", str(tmp_path / "x.db"))
    assert store_db.default_db_path() == tmp_path / "x.db"


def test_transaction_rolls_back_on_error(db: sqlite3.Connection) -> None:
    with pytest.raises(RuntimeError), store_db.transaction(db):
        db.execute(
            "INSERT INTO predicates (name, cardinality, description) VALUES ('p1', 'one', 'd')"
        )
        raise RuntimeError("boom")
    assert db.execute("SELECT 1 FROM predicates WHERE name = 'p1'").fetchone() is None
    assert not db.in_transaction


def test_transaction_commits_and_is_reentrant(db: sqlite3.Connection) -> None:
    with store_db.transaction(db), store_db.transaction(db):
        db.execute(
            "INSERT INTO predicates (name, cardinality, description) VALUES ('p2', 'one', 'd')"
        )
    assert not db.in_transaction
    assert db.execute("SELECT 1 FROM predicates WHERE name = 'p2'").fetchone() is not None
