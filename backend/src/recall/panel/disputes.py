"""Disputas: listado (lectura, también usable por MCP) y resolución (solo humano).

Resolver crea UN commit `kind='resolve'` (autor `human:panel`) vía `versioning.commit`:

- `keep_current`: el disputado pasa a `rejected` (`resolved:keep_current`).
- `accept_new`: el disputado pasa a `active` y el actual (si sigue activo) a `superseded`
  con `valid_to` y `superseded_by`.
- `reject_both`: ambos pasan a `rejected` (`resolved:reject_both`).
"""

import sqlite3
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict

from recall.domain.errors import NotFoundError, ValidationError
from recall.domain.ids import utc_now_iso
from recall.domain.models import Commit, CommitKind, Fact, FactStatus, OpKind
from recall.store import fact_sources as fact_source_store
from recall.store import facts as fact_store
from recall.store.db import transaction
from recall.versioning import FactChange
from recall.versioning import commit as create_commit

AUTHOR_PANEL = "human:panel"
REASON_CONFLICT = "conflicts_with_trusted"
REASON_LOW_CONFIDENCE = "low_confidence"
DisputeReason = Literal["conflicts_with_trusted", "low_confidence"]


class ResolveAction(StrEnum):
    """Decisión humana sobre una disputa."""

    KEEP_CURRENT = "keep_current"
    ACCEPT_NEW = "accept_new"
    REJECT_BOTH = "reject_both"


class DisputeFacts(BaseModel):
    """Disputa con hechos de dominio (el servicio los convierte en vistas)."""

    model_config = ConfigDict(frozen=True)

    disputed: Fact
    current: Fact | None
    reason: DisputeReason
    corroborations: int


def list_disputes(conn: sqlite3.Connection) -> list[DisputeFacts]:
    """Hechos `disputed`, con el hecho confiable con el que compiten (vía `conflicts_with`)."""
    disputed = fact_store.list_by_status(conn, [FactStatus.DISPUTED])
    current_ids = [f.conflicts_with for f in disputed if f.conflicts_with]
    current = {f.id: f for f in fact_store.get_many(conn, current_ids)}
    return [
        DisputeFacts(
            disputed=fact,
            current=current.get(fact.conflicts_with) if fact.conflicts_with else None,
            reason=_reason(fact),
            corroborations=count_corroborations(conn, fact),
        )
        for fact in disputed
    ]


def count_corroborations(conn: sqlite3.Connection, fact: Fact) -> int:
    """Fuentes distintas que respaldan el hecho, sin contar su fuente principal."""
    links = fact_source_store.list_for_fact(conn, fact.id)
    return len({link.source_id for link in links} - {fact.source_id})


def resolve_dispute(
    conn: sqlite3.Connection,
    fact_id: str,
    action: ResolveAction,
    note: str | None = None,
    author: str = AUTHOR_PANEL,
) -> Commit:
    """Resuelve la disputa de `fact_id` con un commit `resolve`.

    Lanza `NotFoundError` si el hecho no existe y `ValidationError` si no está `disputed`.
    """
    with transaction(conn):
        disputed = fact_store.get(conn, fact_id)
        if disputed is None:
            raise NotFoundError(f"hecho no encontrado: {fact_id}", {"fact_id": fact_id})
        if disputed.status is not FactStatus.DISPUTED:
            raise ValidationError(
                "el hecho no está en disputa",
                {"fact_id": fact_id, "status": disputed.status.value},
            )
        current = fact_store.get(conn, disputed.conflicts_with) if disputed.conflicts_with else None
        changes = plan_resolution(disputed, current, action)
        message = f"resolve {fact_id}: {action.value}" + (f" — {note}" if note else "")
        return create_commit(
            conn, kind=CommitKind.RESOLVE, message=message, author=author, changes=changes
        )


def plan_resolution(
    disputed: Fact, current: Fact | None, action: ResolveAction
) -> list[FactChange]:
    """Cambios de ciclo de vida de una resolución (puro, sin I/O)."""
    reason = f"resolved:{action.value}"
    rejected = {"status": FactStatus.REJECTED.value, "status_reason": reason}
    if action is ResolveAction.KEEP_CURRENT:
        return [FactChange.update(disputed.id, OpKind.RESOLVE, rejected)]
    if action is ResolveAction.REJECT_BOTH:
        changes = [FactChange.update(disputed.id, OpKind.RESOLVE, rejected)]
        if current is not None and current.status is not FactStatus.REJECTED:
            changes.append(FactChange.update(current.id, OpKind.REJECT, rejected))
        return changes
    accepted = {
        "status": FactStatus.ACTIVE.value,
        "status_reason": reason,
        "conflicts_with": None,
    }
    changes = [FactChange.update(disputed.id, OpKind.RESOLVE, accepted)]
    if current is not None and current.status is FactStatus.ACTIVE:
        superseded = {
            "status": FactStatus.SUPERSEDED.value,
            "valid_to": disputed.valid_from or utc_now_iso(),
            "superseded_by": disputed.id,
        }
        changes.append(FactChange.update(current.id, OpKind.SUPERSEDE, superseded))
    return changes


def _reason(fact: Fact) -> DisputeReason:
    """Con un hecho confiable enfrente es conflicto; si no, baja confianza."""
    return REASON_CONFLICT if fact.conflicts_with else REASON_LOW_CONFIDENCE
