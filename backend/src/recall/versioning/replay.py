"""Lógica pura del versionado sobre listas de `CommitOp` (sin I/O)."""

from collections.abc import Iterable, Sequence
from typing import Any

from recall.domain.models import CommitOp, FactStatus, OpKind


def group_by_fact(ops: Iterable[CommitOp]) -> dict[str, list[CommitOp]]:
    """Agrupa ops por hecho, conservando el orden de primera aparición y el orden de cada op."""
    groups: dict[str, list[CommitOp]] = {}
    for op in ops:
        groups.setdefault(op.fact_id, []).append(op)
    return groups


def net_before(ops: Sequence[CommitOp]) -> dict[str, Any] | None:
    """Estado previo neto: None si el hecho se creó en estas ops; si no, el valor más
    antiguo de cada campo tocado."""
    before: dict[str, Any] = {}
    for op in ops:
        if op.op is OpKind.CREATE:
            return None
        for key, value in (op.before_json or {}).items():
            before.setdefault(key, value)
    return before


def net_after(ops: Sequence[CommitOp]) -> dict[str, Any]:
    """Estado posterior neto: los `after` aplicados en orden (el último gana)."""
    after: dict[str, Any] = {}
    for op in ops:
        after.update(op.after_json or {})
    return after


def replay_state(ops: Iterable[CommitOp]) -> dict[str, dict[str, Any]]:
    """Estado de ciclo de vida de cada hecho tras aplicar las ops en orden."""
    state: dict[str, dict[str, Any]] = {}
    for op in ops:
        state[op.fact_id] = {**state.get(op.fact_id, {}), **(op.after_json or {})}
    return state


def blocking_commits(target_ops: Iterable[CommitOp], later_ops: Iterable[CommitOp]) -> list[str]:
    """Commits posteriores que tocan alguno de los hechos de `target_ops` (orden de aparición)."""
    touched = {op.fact_id for op in target_ops}
    blocking: list[str] = []
    for op in later_ops:
        if op.fact_id in touched and op.commit_id not in blocking:
            blocking.append(op.commit_id)
    return blocking


def revert_plan(
    commit_id: str, ops: Sequence[CommitOp]
) -> list[tuple[str, OpKind, dict[str, Any]]]:
    """Cambios que deshacen `ops` del commit `commit_id`: (fact_id, op, updates).

    Si el commit creó el hecho → `reject` con `reverted:<commit_id>`; si no → `restore`
    con el `before` neto.
    """
    plan: list[tuple[str, OpKind, dict[str, Any]]] = []
    for fact_id, fact_ops in group_by_fact(ops).items():
        before = net_before(fact_ops)
        if before is None:
            updates = {
                "status": FactStatus.REJECTED.value,
                "status_reason": f"reverted:{commit_id}",
            }
            plan.append((fact_id, OpKind.REJECT, updates))
        elif before:
            plan.append((fact_id, OpKind.RESTORE, before))
    return plan
