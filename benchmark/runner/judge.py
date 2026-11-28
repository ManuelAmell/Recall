"""Criterios deterministas del MVP."""

import re
import unicodedata
from typing import Any

_ABSTENTION = re.compile(
    r"\b(?:no (?:consta|se sabe|lo se|hay (?:evidencia|informacion|datos)|"
    r"tengo (?:ese dato|informacion|datos)|dispongo de (?:informacion|datos))|"
    r"evidencia insuficiente|informacion insuficiente|sin evidencia|sin informacion)\b"
)


def normalize(text: str) -> str:
    """Compara frases sin distinguir mayúsculas, tildes ni espacios repetidos."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).split())


def contains(text: str, phrase: str) -> bool:
    """Comprueba una frase completa, evitando coincidencias dentro de otras palabras."""
    return re.search(rf"(?<!\w){re.escape(normalize(phrase))}(?!\w)", text) is not None


def judge(case: dict[str, Any], answer: str, insufficient_evidence: bool) -> tuple[bool, bool]:
    """Devuelve (respuesta correcta, coincidencia con un indicador prohibido)."""
    text = normalize(answer)
    forbidden = any(contains(text, phrase) for phrase in case["must_not_contain"])
    if forbidden:
        return False, True
    if not text:
        return False, False
    if insufficient_evidence or _ABSTENTION.search(text):
        return bool(case.get("abstention_ok")), False
    required = case["must_contain"]
    return bool(required) and all(contains(text, phrase) for phrase in required), False


def matches_fact(fact: dict, criterion: dict) -> bool:
    """Acepta una fecha de dataset cuando el hecho trae un timestamp ISO del mismo día."""
    for key, expected in criterion.items():
        actual = fact.get(key)
        if key in {"valid_from", "valid_to"} and isinstance(expected, str) and len(expected) == 10:
            actual = actual.split("T", 1)[0] if isinstance(actual, str) else actual
        if actual != expected:
            return False
    return True


def check_memory(expected: list[dict], facts: list[dict]) -> list[dict]:
    """Devuelve las expectativas sin correspondencia en el estado actual."""
    return [
        criterion
        for criterion in expected
        if not any(matches_fact(fact, criterion) for fact in facts)
    ]
