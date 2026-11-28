"""Respuesta con citas validadas (`recall`): recuperación → prompt (c) → validación.

El LLM solo redacta: las citas se validan aquí. Una cita a un id que no se entregó en
`<hechos>` se descarta, se quita del texto y se cuenta en `query_log.invalid_citations`.
"""

from __future__ import annotations

import re
import sqlite3
import time
from collections.abc import Iterable, Sequence
from contextlib import AbstractContextManager, nullcontext
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict

from recall.domain.errors import LLMUnavailableError, ValidationError
from recall.domain.ids import utc_now_iso
from recall.domain.models import Fact, Source
from recall.llm.gateway import LLMResult
from recall.llm.schemas import AnswerResult, Citation
from recall.retrieval.search import RetrievalResult, retrieve
from recall.store import episodes as episode_store
from recall.store import facts as fact_store
from recall.store import query_log
from recall.store import sources as source_store
from recall.store.db import transaction

PROMPT_NAME = "answer_with_citations"
NO_EVIDENCE_ANSWER = "No tengo ese dato en memoria."
EMPTY_BLOCK = "(ninguno)"
_CITATION_RE = re.compile(r"\s?\[(fct_[A-Za-z0-9_]+)\]")


class AnswerGateway(Protocol):
    """Lo que `answer` necesita del gateway LLM (permite fakes en tests)."""

    def complete_json[T: BaseModel](
        self,
        prompt_name: str,
        variables: dict[str, Any],
        schema: type[T],
        model: str | None = None,
    ) -> LLMResult[T]: ...


class RecallMetrics(BaseModel):
    """Métricas de una consulta (docs/03 `recall.metrics`)."""

    model_config = ConfigDict(frozen=True)

    retrieval_ms: int
    total_ms: int
    input_tokens: int
    output_tokens: int


class RecallAnswer(BaseModel):
    """Salida de `recall` (docs/03 §1) más datos de auditoría internos."""

    model_config = ConfigDict(frozen=True)

    answer: str
    citations: list[Citation]
    disputed_mentioned: list[str]
    insufficient_evidence: bool
    metrics: RecallMetrics
    confidence: str | None = None
    fact_ids: list[str]
    disputed_ids: list[str]
    invalid_citations: int = 0


def answer(
    conn: sqlite3.Connection,
    gateway: AnswerGateway | None,
    question: str,
    *,
    valid_at: str | None = None,
    as_of_commit: str | None = None,
    max_facts: int = 20,
    write_lock: AbstractContextManager[Any] | None = None,
) -> RecallAnswer:
    """Responde `question` usando solo la memoria, con citas validadas.

    Sin hechos utilizables no se llama al LLM (`insufficient_evidence=true`). Registra la
    consulta en `query_log` y marca como accedidos los hechos citados.
    """
    if not question or not question.strip():
        raise ValidationError("la pregunta está vacía", {"field": "question"})
    started = time.perf_counter()
    retrieval = retrieve(
        conn, question, valid_at=valid_at, as_of_commit=as_of_commit, max_facts=max_facts
    )
    if not retrieval.facts:
        draft = _no_evidence(retrieval)
    else:
        if gateway is None:
            raise LLMUnavailableError("No hay gateway LLM configurado para responder")
        draft = _ask_llm(conn, gateway, question, valid_at, retrieval)

    total_ms = int((time.perf_counter() - started) * 1000)
    result = draft.model_copy(
        update={
            "metrics": draft.metrics.model_copy(
                update={"retrieval_ms": retrieval.retrieval_ms, "total_ms": total_ms}
            )
        }
    )
    _log(conn, result, question, valid_at, as_of_commit, write_lock)
    return result


# --- render ---


def fact_line(fact: Fact, source: Source | None) -> str:
    """`[fct_…] statement | desde … | hasta … | conf … | fuente: …` (prompt c)."""
    return (
        f"[{fact.id}] {fact.statement} | desde {fact.valid_from or '—'}"
        f" | hasta {fact.valid_to or '—'} | conf {fact.confidence:.2f}"
        f" | fuente: {_source_text(source)}"
    )


def disputed_line(fact: Fact, source: Source | None) -> str:
    """`[fct_…] statement | fuente: … | compite con fct_…` (bloque `<en_disputa>`)."""
    line = f"[{fact.id}] {fact.statement} | fuente: {_source_text(source)}"
    if fact.conflicts_with:
        line += f" | compite con {fact.conflicts_with}"
    elif fact.status_reason:
        line += f" | motivo: {fact.status_reason}"
    return line


def validate_citations(
    raw: AnswerResult, delivered: Sequence[str], disputed: Sequence[str]
) -> tuple[AnswerResult, int]:
    """Quita citas a ids no entregados (las cuenta) y los `[fct_…]` inválidos del texto.

    En el texto se conservan los ids de `<hechos>` y los disputados que el modelo declara
    en `disputed_mentioned`. Un disputado nunca vale como cita.
    """
    delivered_set = set(delivered)
    disputed_set = set(disputed)
    citations = [c for c in raw.citations if c.fact_id in delivered_set]
    bad_cited = {c.fact_id for c in raw.citations if c.fact_id not in delivered_set}
    mentioned = _unique(m for m in raw.disputed_mentioned if m in disputed_set)
    bad_mentions = [m for m in raw.disputed_mentioned if m not in disputed_set]

    allowed_in_text = delivered_set | set(mentioned)
    stray = {m for m in _CITATION_RE.findall(raw.answer) if m not in allowed_in_text}
    text = _CITATION_RE.sub(
        lambda match: match.group(0) if match.group(1) in allowed_in_text else "", raw.answer
    ).strip()
    invalid = len(raw.citations) - len(citations) + len(bad_mentions) + len(stray - bad_cited)
    cleaned = raw.model_copy(
        update={"answer": text, "citations": citations, "disputed_mentioned": mentioned}
    )
    return cleaned, invalid


# --- internos ---


def _ask_llm(
    conn: sqlite3.Connection,
    gateway: AnswerGateway,
    question: str,
    valid_at: str | None,
    retrieval: RetrievalResult,
) -> RecallAnswer:
    sources = _load_sources(conn, [*retrieval.facts, *retrieval.disputed])
    variables = {
        # Solo la fecha: con hora y segundos la clave de replay cambiaría en cada consulta.
        "now": utc_now_iso()[:10],
        "valid_at_or_null": valid_at or "null",
        "facts_as_lines": _block(fact_line(f, sources.get(f.source_id)) for f in retrieval.facts),
        "disputed_as_lines": _block(
            disputed_line(f, sources.get(f.source_id)) for f in retrieval.disputed
        ),
        "question": question,
    }
    llm = gateway.complete_json(PROMPT_NAME, variables, AnswerResult)
    fact_ids = [f.id for f in retrieval.facts]
    disputed_ids = [f.id for f in retrieval.disputed]
    cleaned, invalid = validate_citations(llm.data, fact_ids, disputed_ids)
    return RecallAnswer(
        answer=cleaned.answer,
        citations=cleaned.citations,
        disputed_mentioned=cleaned.disputed_mentioned,
        insufficient_evidence=cleaned.insufficient_evidence,
        confidence=cleaned.confidence,
        metrics=RecallMetrics(
            retrieval_ms=0,
            total_ms=0,
            input_tokens=llm.input_tokens,
            output_tokens=llm.output_tokens,
        ),
        fact_ids=fact_ids,
        disputed_ids=disputed_ids,
        invalid_citations=invalid,
    )


def _no_evidence(retrieval: RetrievalResult) -> RecallAnswer:
    disputed_ids = [f.id for f in retrieval.disputed]
    text = NO_EVIDENCE_ANSWER
    if disputed_ids:
        text += (
            f" Hay {len(disputed_ids)} afirmación(es) en disputa relacionadas;"
            " no las doy por ciertas."
        )
    return RecallAnswer(
        answer=text,
        citations=[],
        disputed_mentioned=disputed_ids,
        insufficient_evidence=True,
        confidence="low",
        metrics=RecallMetrics(retrieval_ms=0, total_ms=0, input_tokens=0, output_tokens=0),
        fact_ids=[],
        disputed_ids=disputed_ids,
    )


def _log(
    conn: sqlite3.Connection,
    result: RecallAnswer,
    question: str,
    valid_at: str | None,
    as_of_commit: str | None,
    write_lock: AbstractContextManager[Any] | None,
) -> None:
    with write_lock or nullcontext(), transaction(conn):
        query_log.insert(
            conn,
            question=question,
            retrieval_ms=result.metrics.retrieval_ms,
            total_ms=result.metrics.total_ms,
            input_tokens=result.metrics.input_tokens,
            output_tokens=result.metrics.output_tokens,
            fact_ids=result.fact_ids,
            system="recall",
            valid_at=valid_at,
            as_of_commit=as_of_commit,
            fullctx_tokens=episode_store.total_content_chars(conn) // 4,
            invalid_citations=result.invalid_citations,
        )
        fact_store.touch(conn, _unique(c.fact_id for c in result.citations))


def _load_sources(conn: sqlite3.Connection, facts: Iterable[Fact]) -> dict[str, Source]:
    found = (source_store.get(conn, sid) for sid in _unique(f.source_id for f in facts))
    return {s.id: s for s in found if s is not None}


def _source_text(source: Source | None) -> str:
    if source is None:
        return "desconocida"
    return f"{source.label} ({source.origin.value})"


def _block(lines: Iterable[str]) -> str:
    text = "\n".join(lines)
    return text or EMPTY_BLOCK


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))
