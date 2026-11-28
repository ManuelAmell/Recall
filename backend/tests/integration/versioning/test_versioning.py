"""Tests de commit, diff, revert y state_as_of (ARCHITECTURE.md §7)."""

import sqlite3

import pytest

from recall.domain.errors import NotFoundError, RevertConflictError
from recall.domain.models import CommitKind, FactStatus, OpKind
from recall.store import commits as commit_store
from recall.store import facts as fact_store
from recall.versioning import (
    FactChange,
    commit,
    diff,
    list_commits,
    revert,
    state_as_of,
)

from .conftest import FactFactory


def _seed(db: sqlite3.Connection, make_fact: FactFactory, city: str = "Medellín"):
    fact = make_fact(city, valid_from="2026-01-10")
    c = commit(
        db,
        kind=CommitKind.SEED,
        message="seed",
        author="system:seed",
        changes=[FactChange.create(fact)],
    )
    return c, fact


def _move_to_bogota(db: sqlite3.Connection, make_fact: FactFactory, medellin_id: str):
    bogota = make_fact("Bogotá", valid_from="2026-06-02")
    c = commit(
        db,
        kind=CommitKind.INGEST,
        message="El usuario se muda a Bogotá",
        author="agent:mcp",
        changes=[
            FactChange.create(bogota),
            FactChange.update(
                medellin_id,
                OpKind.SUPERSEDE,
                {
                    "status": FactStatus.SUPERSEDED,
                    "valid_to": "2026-06-02",
                    "superseded_by": bogota.id,
                },
            ),
        ],
    )
    return c, bogota


class TestCommit:
    def test_create_sets_commit_id_and_ops(self, db, make_fact) -> None:
        c, fact = _seed(db, make_fact)
        stored = fact_store.get(db, fact.id)
        assert stored is not None and stored.created_commit_id == c.id
        assert c.parent_id is None
        ops = commit_store.ops_for_commit(db, c.id)
        assert [(o.seq, o.op, o.before_json) for o in ops] == [(1, OpKind.CREATE, None)]
        assert ops[0].after_json == stored.lifecycle()

    def test_update_records_before_and_after_and_parent(self, db, make_fact) -> None:
        seed, medellin = _seed(db, make_fact)
        c, bogota = _move_to_bogota(db, make_fact, medellin.id)
        assert c.parent_id == seed.id
        ops = commit_store.ops_for_commit(db, c.id)
        assert [(o.seq, o.op, o.fact_id) for o in ops] == [
            (1, OpKind.CREATE, bogota.id),
            (2, OpKind.SUPERSEDE, medellin.id),
        ]
        assert ops[1].before_json == {"status": "active", "valid_to": None, "superseded_by": None}
        assert ops[1].after_json == {
            "status": "superseded",
            "valid_to": "2026-06-02",
            "superseded_by": bogota.id,
        }
        stored = fact_store.get(db, medellin.id)
        assert stored is not None and stored.status is FactStatus.SUPERSEDED

    def test_failure_midway_rolls_back_everything(self, db, make_fact) -> None:
        _seed(db, make_fact)
        before_commits = len(commit_store.list(db))
        new_fact = make_fact("Cali")
        with pytest.raises(NotFoundError):
            commit(
                db,
                kind=CommitKind.INGEST,
                message="falla",
                author="agent:mcp",
                changes=[
                    FactChange.create(new_fact),
                    FactChange.update("fct_no_existe", OpKind.ARCHIVE, {"status": "archived"}),
                ],
            )
        assert fact_store.get(db, new_fact.id) is None
        assert len(commit_store.list(db)) == before_commits
        assert not db.in_transaction


class TestFactChange:
    def test_rejects_content_fields(self) -> None:
        with pytest.raises(ValueError):
            FactChange.update("fct_1", OpKind.SUPERSEDE, {"object_value": "otro"})

    def test_rejects_empty_updates(self) -> None:
        with pytest.raises(ValueError):
            FactChange.update("fct_1", OpKind.SUPERSEDE, {})

    def test_update_cannot_use_create(self) -> None:
        with pytest.raises(ValueError):
            FactChange.update("fct_1", OpKind.CREATE, {"status": "active"})

    def test_create_needs_fact(self) -> None:
        with pytest.raises(ValueError):
            FactChange(op=OpKind.CREATE, fact_id="fct_1")


class TestDemoFlow:
    """El flujo de la demo: Medellín → Bogotá → diff → revert → viaje en el tiempo."""

    def test_full_flow(self, db, make_fact) -> None:
        seed, medellin = _seed(db, make_fact)
        ingest, bogota = _move_to_bogota(db, make_fact, medellin.id)

        entries = diff(db, seed.id, ingest.id)
        assert len(entries) == 2
        by_fact = {e.fact_id: e for e in entries}
        assert by_fact[bogota.id].op is OpKind.CREATE
        assert by_fact[bogota.id].before is None
        assert by_fact[bogota.id].statement == "El usuario vive en Bogotá"
        assert by_fact[medellin.id].op is OpKind.SUPERSEDE
        assert by_fact[medellin.id].after["status"] == "superseded"

        rv = revert(db, ingest.id)
        assert rv.kind is CommitKind.REVERT
        assert rv.reverts_commit_id == ingest.id
        assert rv.parent_id == ingest.id

        med = fact_store.get(db, medellin.id)
        bog = fact_store.get(db, bogota.id)
        assert med is not None and bog is not None
        assert med.status is FactStatus.ACTIVE
        assert med.valid_to is None and med.superseded_by is None
        assert bog.status is FactStatus.REJECTED
        assert bog.status_reason == f"reverted:{ingest.id}"

        rv_ops = {o.fact_id: o.op for o in commit_store.ops_for_commit(db, rv.id)}
        assert rv_ops == {bogota.id: OpKind.REJECT, medellin.id: OpKind.RESTORE}

        assert state_as_of(db, seed.id)[medellin.id] == med.lifecycle()
        assert bogota.id not in state_as_of(db, seed.id)
        assert state_as_of(db, ingest.id)[medellin.id]["status"] == "superseded"
        assert state_as_of(db, rv.id)[bogota.id]["status"] == "rejected"

    def test_never_deletes(self, db, make_fact) -> None:
        statements: list[str] = []
        db.set_trace_callback(statements.append)
        seed, medellin = _seed(db, make_fact)
        ingest, _ = _move_to_bogota(db, make_fact, medellin.id)
        diff(db, None)
        revert(db, ingest.id)
        state_as_of(db, seed.id)
        db.set_trace_callback(None)
        assert statements
        assert not [s for s in statements if "DELETE" in s.upper()]


class TestRevertConflicts:
    def test_later_commit_on_same_fact_blocks_revert(self, db, make_fact) -> None:
        _, medellin = _seed(db, make_fact)
        ingest, bogota = _move_to_bogota(db, make_fact, medellin.id)
        later = commit(
            db,
            kind=CommitKind.SLEEP,
            message="decay",
            author="system:sleep",
            changes=[FactChange.update(bogota.id, OpKind.ARCHIVE, {"decay_score": 0.5})],
        )
        with pytest.raises(RevertConflictError) as exc:
            revert(db, ingest.id)
        assert exc.value.blocking_commits == [later.id]
        bog = fact_store.get(db, bogota.id)
        assert bog is not None and bog.status is FactStatus.ACTIVE

    def test_unrelated_later_commit_does_not_block(self, db, make_fact) -> None:
        _, medellin = _seed(db, make_fact)
        ingest, _ = _move_to_bogota(db, make_fact, medellin.id)
        commit(
            db,
            kind=CommitKind.INGEST,
            message="otro hecho",
            author="agent:mcp",
            changes=[FactChange.create(make_fact("Lima", predicate="works_at"))],
        )
        rv = revert(db, ingest.id)
        assert rv.kind is CommitKind.REVERT

    def test_revert_twice_fails(self, db, make_fact) -> None:
        _, medellin = _seed(db, make_fact)
        ingest, _ = _move_to_bogota(db, make_fact, medellin.id)
        first = revert(db, ingest.id)
        with pytest.raises(RevertConflictError) as exc:
            revert(db, ingest.id)
        assert exc.value.blocking_commits == [first.id]
        assert exc.value.details["already_reverted_by"] == first.id

    def test_revert_unknown_commit(self, db) -> None:
        with pytest.raises(NotFoundError):
            revert(db, "cmt_no_existe")

    def test_revert_of_revert_restores_change(self, db, make_fact) -> None:
        _, medellin = _seed(db, make_fact)
        ingest, _ = _move_to_bogota(db, make_fact, medellin.id)
        rv = revert(db, ingest.id)
        revert(db, rv.id)
        med = fact_store.get(db, medellin.id)
        assert med is not None and med.status is FactStatus.SUPERSEDED


class TestDiffAndList:
    def test_diff_from_beginning_groups_by_fact(self, db, make_fact) -> None:
        seed, medellin = _seed(db, make_fact)
        _move_to_bogota(db, make_fact, medellin.id)
        entries = diff(db, None)
        med = next(e for e in entries if e.fact_id == medellin.id)
        assert med.before is None  # creado dentro del rango
        assert med.op is OpKind.SUPERSEDE
        assert med.after["status"] == "superseded"
        assert med.commit_ids[0] == seed.id and len(med.commit_ids) == 2
        assert len(entries) == 2

    def test_diff_empty_or_reversed_range(self, db, make_fact) -> None:
        seed, medellin = _seed(db, make_fact)
        ingest, _ = _move_to_bogota(db, make_fact, medellin.id)
        assert diff(db, ingest.id, ingest.id) == []
        assert diff(db, ingest.id, seed.id) == []
        assert diff(db, ingest.id) == []

    def test_diff_unknown_commit(self, db, make_fact) -> None:
        _seed(db, make_fact)
        with pytest.raises(NotFoundError):
            diff(db, None, "cmt_no_existe")

    def test_list_commits_with_ops_count(self, db, make_fact) -> None:
        seed, medellin = _seed(db, make_fact)
        ingest, _ = _move_to_bogota(db, make_fact, medellin.id)
        listed = list_commits(db)
        assert [(c.id, c.ops_count) for c in listed] == [(ingest.id, 2), (seed.id, 1)]
        older = list_commits(db, limit=10, before=ingest.id)
        assert [c.id for c in older] == [seed.id]

    def test_state_as_of_unknown(self, db) -> None:
        with pytest.raises(NotFoundError):
            state_as_of(db, "cmt_no_existe")
