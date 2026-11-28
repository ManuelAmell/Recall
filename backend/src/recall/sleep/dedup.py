"""Paso 1 del sueño: duplicados deterministas entre hechos activos.

Dos hechos activos son duplicados si comparten sujeto y predicado, `fuzz.ratio` de sus
objetos canónicos es ≥ 90 (o son iguales en canónico) y además:
- tienen la misma secuencia de dígitos (evita fusionar "2026-12-15" con "2026-12-05",
  que da ratio 90), y
- los dos son afirmados o los dos negados (la negación se codifica con un "NO" en
  `statement`; la tabla no tiene columna `negated`).

MVP: el LLM NO confirma el clúster (el prompt `sleep_cycle` sí lo soporta, Tarea A).
Estas dos salvaguardas cubren los falsos positivos del ejemplo del prompt.
"""

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from rapidfuzz import fuzz

from recall.domain.models import Fact
from recall.store.entities import canonicalize

MERGE_MIN_RATIO = 90.0
_DIGITS = re.compile(r"\d")
_NEGATION = re.compile(r"\bno\b")


@dataclass(frozen=True)
class Merge:
    """`absorbed` se archiva con `merged_into = keep.id`."""

    keep: Fact
    absorbed: Fact


def keeper_order(fact: Fact) -> tuple[float, str, str]:
    """Orden de preferencia: mayor confianza y, si empatan, el más antiguo."""
    return (-fact.confidence, fact.recorded_at, fact.id)


def is_negated(fact: Fact) -> bool:
    """¿El enunciado del hecho está negado?"""
    return bool(_NEGATION.search(canonicalize(fact.statement)))


def is_duplicate(a: Fact, b: Fact) -> bool:
    """¿`a` y `b` dicen lo mismo? (mismo sujeto y predicado, objeto casi idéntico)."""
    if (a.subject_id, a.predicate) != (b.subject_id, b.predicate):
        return False
    obj_a, obj_b = canonicalize(a.object_value), canonicalize(b.object_value)
    if _DIGITS.findall(obj_a) != _DIGITS.findall(obj_b):
        return False
    if is_negated(a) != is_negated(b):
        return False
    return obj_a == obj_b or fuzz.ratio(obj_a, obj_b) >= MERGE_MIN_RATIO


def find_merges(active: Sequence[Fact]) -> list[Merge]:
    """Fusiones a aplicar entre hechos activos. Cada hecho se absorbe como mucho una vez
    y un hecho absorbido nunca queda como superviviente."""
    groups: dict[tuple[str, str], list[Fact]] = defaultdict(list)
    for fact in active:
        groups[(fact.subject_id, fact.predicate)].append(fact)
    merges: list[Merge] = []
    for members in groups.values():
        ordered = sorted(members, key=keeper_order)
        absorbed: set[str] = set()
        for i, keep in enumerate(ordered):
            if keep.id in absorbed:
                continue
            for other in ordered[i + 1 :]:
                if other.id not in absorbed and is_duplicate(keep, other):
                    absorbed.add(other.id)
                    merges.append(Merge(keep=keep, absorbed=other))
    return merges
