"""`run_sleep`: una pasada del ciclo de sueño (ARCHITECTURE.md §8) en UN commit `sleep`.

Orden: duplicados → promoción de disputas → olvido gradual → resúmenes. Cada hecho recibe
como mucho una op por pasada. Si no cambia nada, no se crea commit (`commit_id = None`).

Al fusionar, las fuentes del absorbido (la suya y sus corroboraciones) se copian a
`fact_sources` del superviviente. Esa tabla no está versionada: revertir el commit de sueño
restaura los hechos, pero las corroboraciones copiadas se quedan (son evidencia real).
"""

import sqlite3
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from recall.domain.ids import utc_now_iso
from recall.domain.models import Cardinality, CommitKind, Fact, FactSource, FactStatus, OpKind
from recall.llm.gateway import LLMGateway
from recall.sleep.config import get_sleep_settings
from recall.sleep.decay import (
    DECAY_EPSILON,
    days_between,
    decay_score,
    parse_utc,
    should_forget,
)
from recall.sleep.dedup import find_merges
from recall.sleep.promote import Promotion, plan_promotions
from recall.sleep.summaries import request_summaries, store_summaries
from recall.store import fact_sources as fact_source_store
from recall.store import facts as fact_store
from recall.store import predicates as predicate_store
from recall.store.db import transaction
from recall.versioning import FactChange
from recall.versioning import commit as create_commit

AUTHOR_SLEEP = "system:sleep"
REASON_MERGED = "merged"
REASON_DECAYED = "decayed"
REASON_PROMOTED = "promoted_by_sleep"


@dataclass(frozen=True)
class SleepReport:
    """Resultado de una pasada (forma de `POST /api/sleep/run`, docs/03)."""

    commit_id: str | None
    merged: int
    archived: int
    promoted: int
    summaries: int
    duration_ms: int


@dataclass(frozen=True)
class _Plan:
    changes: list[FactChange]
    links: list[FactSource]
    merged: int
    archived: int
    promoted: int


def run_sleep(
    conn: sqlite3.Connection,
    gateway: LLMGateway | None,
    *,
    now: str | None = None,
    half_life_days: float | None = None,
) -> SleepReport:
    """Ejecuta una pasada. `gateway=None` → sin resúmenes. `now` (ISO 8601) fija el reloj
    del olvido; `half_life_days` por defecto sale de `RECALL_DECAY_HALF_LIFE_DAYS`."""
    started = time.perf_counter()
    moment = parse_utc(now) if now else datetime.now(UTC)
    half_life = half_life_days or get_sleep_settings().decay_half_life_days
    commit_id: str | None = None
    with transaction(conn):
        plan = _plan(conn, moment, half_life)
        if plan.changes:
            commit_id = _commit(conn, plan.changes, _message(plan))
            for link in plan.links:
                fact_source_store.add(conn, link)
    written = 0
    if gateway is not None:
        items = request_summaries(conn, gateway)  # fuera de la transacción: latencia LLM
        if items:
            with transaction(conn):
                if commit_id is None:
                    commit_id = _commit(conn, [], f"sueño: {len(items)} resúmenes")
                written = store_summaries(conn, items, commit_id)
    return SleepReport(
        commit_id=commit_id,
        merged=plan.merged,
        archived=plan.archived,
        promoted=plan.promoted,
        summaries=written,
        duration_ms=int((time.perf_counter() - started) * 1000),
    )


def _plan(conn: sqlite3.Connection, moment: datetime, half_life: float) -> _Plan:
    changes: list[FactChange] = []
    links: list[FactSource] = []
    touched: set[str] = set()
    active = fact_store.list_by_status(conn, [FactStatus.ACTIVE])

    merges = find_merges(active)
    for merge in merges:
        changes.append(_merge_change(merge.absorbed, merge.keep.id))
        links.extend(_moved_sources(conn, merge.absorbed, merge.keep.id))
        touched.add(merge.absorbed.id)

    promotions = plan_promotions(conn, touched)
    for promotion in promotions:
        changes.extend(_promotion_changes(promotion, moment))
        touched.update({promotion.promoted.id, promotion.current.id})
        for sibling in promotion.siblings:
            changes.append(_merge_change(sibling, promotion.promoted.id))
            links.extend(_moved_sources(conn, sibling, promotion.promoted.id))
            touched.add(sibling.id)

    archived = 0
    for change in _decay_changes(conn, active, touched, moment, half_life):
        archived += change.updates.get("status") == FactStatus.ARCHIVED.value
        changes.append(change)

    return _Plan(
        changes=changes,
        links=links,
        merged=len(merges),
        archived=archived,
        promoted=len(promotions),
    )


def _merge_change(absorbed: Fact, keep_id: str) -> FactChange:
    return FactChange.update(
        absorbed.id,
        OpKind.MERGE,
        {
            "status": FactStatus.ARCHIVED.value,
            "status_reason": REASON_MERGED,
            "merged_into": keep_id,
        },
    )


def _moved_sources(conn: sqlite3.Connection, absorbed: Fact, keep_id: str) -> list[FactSource]:
    now = utc_now_iso()
    own = FactSource(
        fact_id=keep_id, source_id=absorbed.source_id, episode_id=absorbed.episode_id, added_at=now
    )
    copied = [
        link.model_copy(update={"fact_id": keep_id, "added_at": now})
        for link in fact_source_store.list_for_fact(conn, absorbed.id)
    ]
    return [own, *copied]


def _promotion_changes(promotion: Promotion, moment: datetime) -> list[FactChange]:
    promoted, current = promotion.promoted, promotion.current
    end = promoted.valid_from or moment.isoformat().replace("+00:00", "Z")
    if current.valid_from and end < current.valid_from:
        end = current.valid_from  # CHECK valid_to >= valid_from
    return [
        FactChange.update(
            promoted.id,
            OpKind.PROMOTE,
            {
                "status": FactStatus.ACTIVE.value,
                "status_reason": REASON_PROMOTED,
                "conflicts_with": None,
            },
        ),
        FactChange.update(
            current.id,
            OpKind.SUPERSEDE,
            {
                "status": FactStatus.SUPERSEDED.value,
                "valid_to": end,
                "superseded_by": promoted.id,
            },
        ),
    ]


def _decay_changes(
    conn: sqlite3.Connection,
    active: Iterable[Fact],
    touched: set[str],
    moment: datetime,
    half_life: float,
) -> list[FactChange]:
    """Olvido: archiva lo débil y viejo; si no, solo actualiza `decay_score` cuando cambia
    más de `DECAY_EPSILON`. Ambas cosas se registran con op `archive` (no hay op `decay`;
    si `after` no trae `status`, solo bajó el score)."""
    one = {p.name for p in predicate_store.list_all(conn) if p.cardinality is Cardinality.ONE}
    changes: list[FactChange] = []
    for fact in active:
        if fact.id in touched:
            continue
        score = decay_score(
            days_between(fact.last_accessed_at or fact.recorded_at, moment), half_life
        )
        if should_forget(score, fact.confidence, protected=fact.predicate in one):
            updates = {
                "status": FactStatus.ARCHIVED.value,
                "status_reason": REASON_DECAYED,
                "decay_score": round(score, 4),
            }
            changes.append(FactChange.update(fact.id, OpKind.ARCHIVE, updates))
        elif abs(score - fact.decay_score) > DECAY_EPSILON:
            changes.append(
                FactChange.update(fact.id, OpKind.ARCHIVE, {"decay_score": round(score, 4)})
            )
    return changes


def _commit(conn: sqlite3.Connection, changes: list[FactChange], message: str) -> str:
    return create_commit(
        conn, kind=CommitKind.SLEEP, message=message, author=AUTHOR_SLEEP, changes=changes
    ).id


def _message(plan: _Plan) -> str:
    return (
        f"sueño: {plan.merged} fusionados, {plan.archived} archivados, {plan.promoted} promovidos"
    )
