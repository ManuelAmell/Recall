"""Repositorio de commits y commit_ops."""

from __future__ import annotations

import sqlite3

import pytest

from recall.domain.errors import NotFoundError
from recall.domain.models import CommitOp, OpKind
from recall.store import commits

from .helpers import make_commit, make_episode, make_fact, make_source


def test_commit_ops_roundtrip_and_ordering(db: sqlite3.Connection) -> None:
    fact, _, first = make_fact(db)
    create = commits.insert_op(
        db,
        CommitOp(
            commit_id=first.id,
            seq=1,
            op=OpKind.CREATE,
            fact_id=fact.id,
            after={"status": "active", "valid_to": None, "confidence": 0.855},
        ),
    )
    assert create.id is not None
    second = make_commit(db, parent_id=first.id)
    supersede = commits.insert_op(
        db,
        CommitOp(
            commit_id=second.id,
            seq=1,
            op=OpKind.SUPERSEDE,
            fact_id=fact.id,
            before={"status": "active"},
            after={"status": "superseded", "valid_to": "2026-06-02"},
        ),
    )

    assert commits.get(db, first.id) == first
    assert commits.head(db) == second
    assert commits.head(db, "other") is None
    assert [c.id for c in commits.list(db)] == [second.id, first.id]
    assert [c.id for c in commits.list(db, before=second.id)] == [first.id]
    assert [c.id for c in commits.list_since(db, first.id)] == [second.id]
    assert [c.id for c in commits.list_since(db)] == [first.id, second.id]

    ops = commits.ops_for_commit(db, first.id)
    assert ops[0].before is None and ops[0].after == {
        "status": "active",
        "valid_to": None,
        "confidence": 0.855,
    }
    assert [o.op for o in commits.ops_for_fact(db, fact.id)] == [OpKind.CREATE, OpKind.SUPERSEDE]
    after = commits.ops_after_commit(db, first.id)
    assert [o.id for o in after] == [supersede.id]
    assert after[0].before == {"status": "active"}
    assert commits.ops_after_commit(db, second.id) == []
    assert [o.id for o in commits.ops_until_commit(db, first.id)] == [create.id]


def test_duplicate_seq_rejected(db: sqlite3.Connection) -> None:
    fact, _, commit = make_fact(db)
    op = CommitOp(commit_id=commit.id, seq=1, op=OpKind.CREATE, fact_id=fact.id, after={})
    commits.insert_op(db, op)
    with pytest.raises(sqlite3.IntegrityError):
        commits.insert_op(db, op)


def test_unknown_commit_raises(db: sqlite3.Connection) -> None:
    with pytest.raises(NotFoundError):
        commits.ops_after_commit(db, "cmt_missing")
    with pytest.raises(NotFoundError):
        commits.list(db, before="cmt_missing")


def test_get_by_episode(db: sqlite3.Connection) -> None:
    episode = make_episode(db, make_source(db), "Ya me mudé a Bogotá.")
    assert commits.get_by_episode(db, episode.id) is None
    other = make_commit(db)
    ingest = make_commit(db, parent_id=other.id, episode_id=episode.id)
    found = commits.get_by_episode(db, episode.id)
    assert found is not None
    assert found.id == ingest.id
    assert commits.get_by_episode(db, "epi_NOEXISTE") is None
