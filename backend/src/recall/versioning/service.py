"""Operaciones de versionado sobre la BD: commit, diff, revert, state_as_of e historial.

Nunca se borra nada: deshacer es un commit nuevo (`revert`).
"""

import sqlite3
from collections.abc import Sequence
from typing import Any

from recall.domain.errors import NotFoundError, RevertConflictError
from recall.domain.ids import new_id, utc_now_iso
from recall.domain.models import Commit, CommitKind, CommitOp, Fact
from recall.store import commits as commit_store
from recall.store import facts as fact_store
from recall.store.db import transaction
from recall.versioning.models import CommitSummary, DiffEntry, FactChange
from recall.versioning.replay import (
    blocking_commits,
    group_by_fact,
    net_after,
    net_before,
    replay_state,
    revert_plan,
)


def commit(
    conn: sqlite3.Connection,
    *,
    kind: CommitKind,
    message: str,
    author: str,
    changes: Sequence[FactChange],
    episode_id: str | None = None,
    reverts_commit_id: str | None = None,
    branch: str = "main",
) -> Commit:
    """Crea un commit y aplica `changes` en UNA transacción (todo o nada)."""
    with transaction(conn):
        parent = commit_store.head(conn, branch)
        new_commit = commit_store.insert(
            conn,
            Commit(
                id=new_id("cmt"),
                parent_id=parent.id if parent else None,
                branch=branch,
                kind=kind,
                message=message,
                author=author,
                episode_id=episode_id,
                reverts_commit_id=reverts_commit_id,
                created_at=utc_now_iso(),
            ),
        )
        for seq, change in enumerate(changes, start=1):
            before, after = _apply(conn, new_commit.id, change)
            commit_store.insert_op(
                conn,
                CommitOp(
                    commit_id=new_commit.id,
                    seq=seq,
                    op=change.op,
                    fact_id=change.target_id,
                    before_json=before,
                    after_json=after,
                ),
            )
    return new_commit


def _apply(
    conn: sqlite3.Connection, commit_id: str, change: FactChange
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    if change.fact is not None:
        fact = change.fact.model_copy(update={"created_commit_id": commit_id})
        fact_store.insert(conn, fact)
        return None, fact.lifecycle()
    current = _get_fact(conn, change.target_id)
    keys = set(change.updates)
    before = {k: v for k, v in current.lifecycle().items() if k in keys}
    updated = fact_store.update_lifecycle(conn, change.target_id, change.updates)
    after = {k: v for k, v in updated.lifecycle().items() if k in keys}
    return before, after


def diff(
    conn: sqlite3.Connection, from_commit: str | None, to_commit: str | None = None
) -> list[DiffEntry]:
    """Cambios netos por hecho en los commits del rango (from_commit, to_commit]."""
    target = _get_commit(conn, to_commit) if to_commit else None
    branch = target.branch if target else "main"
    in_range: list[Commit] = []
    for c in commit_store.list_since(conn, from_commit, branch):
        in_range.append(c)
        if target is not None and c.id == target.id:
            break
    else:
        if target is not None:
            return []  # to_commit es anterior o igual a from_commit: rango vacío
    ops = [op for c in in_range for op in commit_store.ops_for_commit(conn, c.id)]
    groups = group_by_fact(ops)
    facts = {f.id: f for f in fact_store.get_many(conn, list(groups))}
    return [
        DiffEntry(
            fact_id=fact_id,
            op=fact_ops[-1].op,
            before=net_before(fact_ops),
            after=net_after(fact_ops),
            statement=facts[fact_id].statement if fact_id in facts else "",
            commit_ids=tuple(dict.fromkeys(op.commit_id for op in fact_ops)),
        )
        for fact_id, fact_ops in groups.items()
    ]


def revert(conn: sqlite3.Connection, commit_id: str, author: str = "human:panel") -> Commit:
    """Deshace `commit_id` con un commit `revert`. Conflicto si un commit posterior tocó
    los mismos hechos o si ya se revirtió."""
    with transaction(conn):
        target = _get_commit(conn, commit_id)
        later = commit_store.list_since(conn, commit_id, target.branch)
        previous = next((c for c in later if c.reverts_commit_id == commit_id), None)
        if previous is not None:
            raise RevertConflictError(
                f"el commit {commit_id} ya se revirtió en {previous.id}",
                [previous.id],
                {"commit_id": commit_id, "already_reverted_by": previous.id},
            )
        target_ops = commit_store.ops_for_commit(conn, commit_id)
        blocking = blocking_commits(target_ops, commit_store.ops_after_commit(conn, commit_id))
        if blocking:
            raise RevertConflictError(
                f"commits posteriores tocan los mismos hechos que {commit_id}",
                blocking,
                {"commit_id": commit_id},
            )
        changes = [
            FactChange.update(fact_id, op, updates)
            for fact_id, op, updates in revert_plan(commit_id, target_ops)
        ]
        return commit(
            conn,
            kind=CommitKind.REVERT,
            message=f"Revert {commit_id}: {target.message}",
            author=author,
            changes=changes,
            reverts_commit_id=commit_id,
            branch=target.branch,
        )


def state_as_of(conn: sqlite3.Connection, commit_id: str) -> dict[str, dict[str, Any]]:
    """Ciclo de vida de cada hecho tal como estaba justo después de `commit_id`."""
    return replay_state(commit_store.ops_until_commit(conn, commit_id))


def list_commits(
    conn: sqlite3.Connection,
    limit: int = 50,
    before: str | None = None,
    branch: str = "main",
) -> list[CommitSummary]:
    """Historial (del más reciente al más antiguo) con el número de ops de cada commit."""
    return [
        CommitSummary(**c.model_dump(), ops_count=len(commit_store.ops_for_commit(conn, c.id)))
        for c in commit_store.list(conn, limit=limit, before=before, branch=branch)
    ]


def _get_commit(conn: sqlite3.Connection, commit_id: str) -> Commit:
    found = commit_store.get(conn, commit_id)
    if found is None:
        raise NotFoundError(f"commit no encontrado: {commit_id}", {"commit_id": commit_id})
    return found


def _get_fact(conn: sqlite3.Connection, fact_id: str) -> Fact:
    found = fact_store.get(conn, fact_id)
    if found is None:
        raise NotFoundError(f"hecho no encontrado: {fact_id}", {"fact_id": fact_id})
    return found
