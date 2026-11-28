"""`recall-seed demo`: estado inicial de la demo sin LLM (docs/07, docs/02 §4)."""

import sqlite3
from pathlib import Path

import pytest

from recall.seed import EXIT_ALREADY_SEEDED, EXIT_OK, main
from recall.store import entities as entity_store
from recall.store.db import connect

EXPECTED_FACTS = {
    ("usuario", "lives_in", "Medellín", "2026-01-10"),
    ("usuario", "allergic_to", "penicilina", "2026-02-03"),
    ("Ana", "works_at", "Acme", None),
    ("Ana", "manager_is", "Sofía", "2026-10-05"),
    ("Ana", "leads_project", "Atlas", "2026-07-01"),
    ("Atlas", "deadline_is", "2026-12-15", "2026-07-01"),
}
EXPECTED_TYPES = {
    "usuario": "person",
    "Medellín": "place",
    "Ana": "person",
    "Acme": "org",
    "Sofía": "person",
    "Atlas": "project",
}


def _seed(db_file: Path, *extra: str) -> int:
    return main(["demo", "--db", str(db_file), *extra])


def _open(db_file: Path) -> sqlite3.Connection:
    return connect(db_file)


def test_seed_creates_one_commit_and_six_active_facts(tmp_path: Path) -> None:
    db_file = tmp_path / "demo.db"
    assert _seed(db_file) == EXIT_OK

    conn = _open(db_file)
    try:
        commits = conn.execute("SELECT kind, author, message FROM commits").fetchall()
        assert [tuple(c) for c in commits] == [("seed", "system:seed", "seed: demo")]
        rows = conn.execute(
            "SELECT e.name, f.predicate, f.object_value, f.valid_from, f.status,"
            " f.confidence, f.llm_confidence, f.evidence_quote, ep.content,"
            " s.label, s.origin, s.trust, f.created_commit_id = c.id AS in_seed"
            " FROM facts f JOIN entities e ON e.id = f.subject_id"
            " JOIN episodes ep ON ep.id = f.episode_id"
            " JOIN sources s ON s.id = f.source_id, commits c"
        ).fetchall()
    finally:
        conn.close()

    assert {(r[0], r[1], r[2], r[3]) for r in rows} == EXPECTED_FACTS
    assert len(rows) == 6
    for row in rows:
        assert row["status"] == "active"
        assert row["confidence"] == pytest.approx(0.855)  # 0.95 × 0.9
        assert row["llm_confidence"] == pytest.approx(0.95)
        assert row["evidence_quote"] in row["content"]
        assert (row["label"], row["origin"], row["trust"]) == ("Usuario (chat)", "user_said", 0.9)
        assert row["in_seed"] == 1


def test_seed_entities_have_their_types(tmp_path: Path) -> None:
    db_file = tmp_path / "demo.db"
    assert _seed(db_file) == EXIT_OK
    conn = _open(db_file)
    try:
        types = {e.name: e.type.value for e in entity_store.list_all(conn)}
        ops = conn.execute("SELECT op FROM commit_ops").fetchall()
    finally:
        conn.close()
    assert types == EXPECTED_TYPES
    assert [o["op"] for o in ops] == ["create"] * 6


def test_seed_refuses_seeded_db_without_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_file = tmp_path / "demo.db"
    assert _seed(db_file) == EXIT_OK
    capsys.readouterr()

    assert _seed(db_file) == EXIT_ALREADY_SEEDED
    err = capsys.readouterr().err
    assert "ya tiene commits" in err and "--force" in err

    conn = _open(db_file)
    try:
        assert conn.execute("SELECT COUNT(*) FROM commits").fetchone()[0] == 1
    finally:
        conn.close()


def test_seed_force_recreates_the_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db_file = tmp_path / "demo.db"
    assert _seed(db_file) == EXIT_OK
    first = capsys.readouterr().out.strip()

    assert _seed(db_file, "--force") == EXIT_OK
    second = capsys.readouterr().out.strip()

    assert first != second and second.startswith("cmt_")
    conn = _open(db_file)
    try:
        assert [r[0] for r in conn.execute("SELECT id FROM commits")] == [second]
        assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 6
    finally:
        conn.close()


def test_new_seed_file_is_self_contained(tmp_path: Path) -> None:
    db_file = tmp_path / "demo.db"
    assert _seed(db_file) == EXIT_OK

    assert not Path(f"{db_file}-wal").exists()
    assert not Path(f"{db_file}-shm").exists()
    raw = sqlite3.connect(f"{db_file.as_uri()}?mode=ro", uri=True)
    try:
        assert raw.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert raw.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 6
    finally:
        raw.close()


def test_remembering_a_seed_text_creates_a_new_episode(tmp_path: Path) -> None:
    """El hash de los episodios de la semilla no choca con el de `remember`."""
    from recall.service import RecallService

    db_file = tmp_path / "demo.db"
    assert _seed(db_file) == EXIT_OK
    conn = _open(db_file)
    try:
        result = RecallService(conn).remember(
            "Soy alérgico a la penicilina.", "user_said", source_label="Usuario (chat)"
        )
        sources = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    finally:
        conn.close()
    assert result.duplicate is False
    assert result.trust == 0.9
    assert sources == 1  # misma fuente "Usuario (chat)"


def test_refused_seed_leaves_the_file_untouched(tmp_path: Path) -> None:
    db_file = tmp_path / "demo.db"
    assert _seed(db_file) == EXIT_OK
    before = db_file.read_bytes()

    assert _seed(db_file) == EXIT_ALREADY_SEEDED

    assert db_file.read_bytes() == before
    assert not Path(f"{db_file}-wal").exists()
