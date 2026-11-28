"""Paso 3 del sueño: promoción de disputas (ARCHITECTURE.md §5, regla 4).

Un hecho `disputed` con `conflicts_with = F` se promueve si `policy.should_promote` lo
aprueba con los trusts de sus fuentes DISTINTAS: la suya, las de `fact_sources` y las de
sus "hermanos" (otros disputados contra el mismo `F` con el mismo objeto canónico, p. ej.
la misma afirmación llegada desde varias webs). Se usa el trust ACTUAL de cada fuente, así
que bajar la confianza de una fuente en el panel también frena la promoción.

C09 (tres webs con trust 0.4): ninguna fuente llega a 0.5 → sigue en disputa.
"""

import sqlite3
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass

from recall.domain.models import Fact, FactStatus
from recall.domain.policy import should_promote
from recall.sleep.dedup import is_negated, keeper_order
from recall.store import fact_sources as fact_source_store
from recall.store import facts as fact_store
from recall.store import sources as source_store
from recall.store.entities import canonicalize


@dataclass(frozen=True)
class Promotion:
    """`promoted` pasa a activo, `current` a superseded y `siblings` se fusionan en él."""

    promoted: Fact
    current: Fact
    siblings: tuple[Fact, ...]


def plan_promotions(conn: sqlite3.Connection, touched: Collection[str]) -> list[Promotion]:
    """Promociones a aplicar. Ignora disputas cuyo `F` ya no está activo o que otro paso
    de esta misma pasada ya tocó (`touched`)."""
    groups: dict[tuple[str, str, str, str, bool], list[Fact]] = defaultdict(list)
    for fact in fact_store.list_by_status(conn, [FactStatus.DISPUTED]):
        if fact.conflicts_with and fact.id not in touched:
            key = (
                fact.conflicts_with,
                fact.subject_id,
                fact.predicate,
                canonicalize(fact.object_value),
                is_negated(fact),
            )
            groups[key].append(fact)
    promotions: list[Promotion] = []
    replaced: set[str] = set(touched)  # un `F` solo puede ser reemplazado una vez por pasada
    ranked = sorted(groups.items(), key=lambda item: min(map(keeper_order, item[1])))
    for (current_id, *_), members in ranked:
        current = fact_store.get(conn, current_id)
        if current is None or current.status is not FactStatus.ACTIVE or current_id in replaced:
            continue
        best, *siblings = sorted(members, key=keeper_order)
        trusts = _distinct_source_trusts(conn, members, exclude=current.source_id)
        if should_promote(best.confidence, trusts, current.confidence):
            promotions.append(Promotion(promoted=best, current=current, siblings=tuple(siblings)))
            replaced.add(current_id)
    return promotions


def _distinct_source_trusts(
    conn: sqlite3.Connection, members: list[Fact], exclude: str
) -> list[float]:
    """Un trust por fuente distinta que respalda la afirmación (sin la fuente de `F`).

    Las fuentes marcadas `via_mcp` no cuentan (invariante 4): si no, el agente podría
    promocionar una disputa inventando varios "documentos" con `source_uri` distintos.
    """
    source_ids = {fact.source_id for fact in members}
    for fact in members:
        source_ids.update(link.source_id for link in fact_source_store.list_for_fact(conn, fact.id))
    source_ids.discard(exclude)
    trusts: list[float] = []
    for source_id in sorted(source_ids):
        source = source_store.get(conn, source_id)
        if source is not None and not source.via_mcp:
            trusts.append(source.trust)
    return trusts
