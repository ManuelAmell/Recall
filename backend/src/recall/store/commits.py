"""Repositorio de `commits` y `commit_ops` (nunca se borran).

El orden de los commits es (created_at, rowid): el rowid desempata commits creados
en el mismo instante respetando el orden de inserción.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from recall.domain.errors import NotFoundError
from recall.domain.models import Commit, CommitOp
from recall.store._sql import insert_model, row_to_model, rows_to_models

_COLUMNS = (
    "id",
    "parent_id",
    "branch",
    "kind",
    "message",
    "author",
    "episode_id",
    "reverts_commit_id",
    "created_at",
)
_OPS_SELECT = "SELECT o.* FROM commit_ops o JOIN commits c ON c.id = o.commit_id"
_OPS_ORDER = " ORDER BY c.created_at, c.rowid, o.seq"


def insert(conn: sqlite3.Connection, commit: Commit) -> Commit:
    """Inserta un commit."""
    insert_model(conn, "commits", _COLUMNS, commit)
    return commit


def insert_op(conn: sqlite3.Connection, op: CommitOp) -> CommitOp:
    """Inserta una op (before/after se guardan como JSON). Devuelve la op con su id."""
    cur = conn.execute(
        "INSERT INTO commit_ops (commit_id, seq, op, fact_id, before_json, after_json)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (
            op.commit_id,
            op.seq,
            op.op.value,
            op.fact_id,
            _dumps(op.before_json),
            json.dumps(op.after_json or {}, ensure_ascii=False, sort_keys=True),
        ),
    )
    return op.model_copy(update={"id": cur.lastrowid})


def get(conn: sqlite3.Connection, commit_id: str) -> Commit | None:
    """Devuelve el commit por id, o None."""
    row = conn.execute("SELECT * FROM commits WHERE id = ?", (commit_id,)).fetchone()
    return row_to_model(Commit, row) if row else None


def get_by_episode(conn: sqlite3.Connection, episode_id: str) -> Commit | None:
    """Commit que ingirió el episodio (el primero si hubiera varios), o None."""
    row = conn.execute(
        "SELECT * FROM commits WHERE episode_id = ? ORDER BY created_at, rowid LIMIT 1",
        (episode_id,),
    ).fetchone()
    return row_to_model(Commit, row) if row else None


def head(conn: sqlite3.Connection, branch: str = "main") -> Commit | None:
    """Último commit de la rama, o None si está vacía."""
    row = conn.execute(
        "SELECT * FROM commits WHERE branch = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (branch,),
    ).fetchone()
    return row_to_model(Commit, row) if row else None


def list(
    conn: sqlite3.Connection,
    limit: int = 50,
    before: str | None = None,
    branch: str = "main",
) -> list[Commit]:
    """Commits de la rama del más reciente al más antiguo; `before` pagina por commit id."""
    sql = "SELECT * FROM commits WHERE branch = ?"
    params: list[Any] = [branch]
    if before is not None:
        created_at, rowid = _position(conn, before)
        sql += " AND (created_at, rowid) < (?, ?)"
        params.extend([created_at, rowid])
    sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
    params.append(limit)
    return rows_to_models(Commit, conn.execute(sql, params).fetchall())


def list_since(
    conn: sqlite3.Connection, commit_id: str | None = None, branch: str = "main"
) -> list[Commit]:
    """Commits posteriores a `commit_id` (None = todos), del más antiguo al más reciente."""
    sql = "SELECT * FROM commits WHERE branch = ?"
    params: list[Any] = [branch]
    if commit_id is not None:
        created_at, rowid = _position(conn, commit_id)
        sql += " AND (created_at, rowid) > (?, ?)"
        params.extend([created_at, rowid])
    sql += " ORDER BY created_at, rowid"
    return rows_to_models(Commit, conn.execute(sql, params).fetchall())


def ops_for_commit(conn: sqlite3.Connection, commit_id: str) -> list[CommitOp]:
    """Ops de un commit en orden de `seq`."""
    rows = conn.execute(
        "SELECT * FROM commit_ops WHERE commit_id = ? ORDER BY seq", (commit_id,)
    ).fetchall()
    return [_row_to_op(row) for row in rows]


def ops_for_fact(conn: sqlite3.Connection, fact_id: str) -> list[CommitOp]:
    """Historial de ops de un hecho en orden cronológico."""
    rows = conn.execute(f"{_OPS_SELECT} WHERE o.fact_id = ?{_OPS_ORDER}", (fact_id,)).fetchall()
    return [_row_to_op(row) for row in rows]


def ops_after_commit(conn: sqlite3.Connection, commit_id: str) -> list[CommitOp]:
    """Ops de los commits posteriores a `commit_id` en su misma rama (orden cronológico)."""
    commit = get(conn, commit_id)
    if commit is None:
        raise NotFoundError(f"commit no encontrado: {commit_id}", {"commit_id": commit_id})
    created_at, rowid = _position(conn, commit_id)
    rows = conn.execute(
        f"{_OPS_SELECT} WHERE c.branch = ? AND (c.created_at, c.rowid) > (?, ?){_OPS_ORDER}",
        (commit.branch, created_at, rowid),
    ).fetchall()
    return [_row_to_op(row) for row in rows]


def ops_until_commit(conn: sqlite3.Connection, commit_id: str) -> list[CommitOp]:
    """Ops desde el inicio hasta `commit_id` incluido (base de `state_as_of`)."""
    commit = get(conn, commit_id)
    if commit is None:
        raise NotFoundError(f"commit no encontrado: {commit_id}", {"commit_id": commit_id})
    created_at, rowid = _position(conn, commit_id)
    rows = conn.execute(
        f"{_OPS_SELECT} WHERE c.branch = ? AND (c.created_at, c.rowid) <= (?, ?){_OPS_ORDER}",
        (commit.branch, created_at, rowid),
    ).fetchall()
    return [_row_to_op(row) for row in rows]


def _position(conn: sqlite3.Connection, commit_id: str) -> tuple[str, int]:
    row = conn.execute(
        "SELECT created_at, rowid FROM commits WHERE id = ?", (commit_id,)
    ).fetchone()
    if row is None:
        raise NotFoundError(f"commit no encontrado: {commit_id}", {"commit_id": commit_id})
    return str(row[0]), int(row[1])


def _row_to_op(row: sqlite3.Row) -> CommitOp:
    data = dict(row)
    data["before_json"] = _loads(data.get("before_json"))
    data["after_json"] = _loads(data.get("after_json"))
    return row_to_model(CommitOp, data)


def _dumps(value: dict[str, Any] | None) -> str | None:
    return None if value is None else json.dumps(value, ensure_ascii=False, sort_keys=True)


def _loads(value: str | None) -> dict[str, Any] | None:
    return None if value is None else json.loads(value)


def list_by_episode(conn: sqlite3.Connection, episode_id: str) -> list[Commit]:
    """Commits de un episodio, del más antiguo al más reciente (reingest crea otro)."""
    rows = conn.execute(
        "SELECT * FROM commits WHERE episode_id = ? ORDER BY created_at, rowid", (episode_id,)
    ).fetchall()
    return rows_to_models(Commit, rows)
