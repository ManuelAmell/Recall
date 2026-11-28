"""Baseline léxico BM25 Okapi con un fragmento por episodio."""

import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from math import log1p

from recall.llm import LLMGateway, LLMResult
from recall.llm.schemas import AnswerResult

from ._context import BaselineCase, answer_from_episodes

TOP_K = 5
K1 = 1.5
B = 0.75
_WORD = re.compile(r"[^\W_]+")


def _tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(char for char in normalized if not unicodedata.combining(char))
    return _WORD.findall(folded)


def rank_documents(question: str, documents: Sequence[str]) -> list[int]:
    """Ordena los índices por relevancia y conserva el orden de ingesta en empates."""
    if not documents:
        return []

    frequencies = [Counter(_tokens(document)) for document in documents]
    lengths = [frequency.total() for frequency in frequencies]
    document_count = len(documents)
    average_length = sum(lengths) / document_count
    if not average_length:
        return list(range(document_count))

    document_frequency = Counter(term for frequency in frequencies for term in frequency)
    weights = {
        term: log1p(
            (document_count - document_frequency[term] + 0.5) / (document_frequency[term] + 0.5)
        )
        for term in _tokens(question)
        if term in document_frequency
    }
    scores = []
    for frequency, length in zip(frequencies, lengths, strict=True):
        normalization = K1 * (1 - B + B * length / average_length)
        score = sum(
            weight * frequency[term] * (K1 + 1) / (frequency[term] + normalization)
            for term, weight in weights.items()
        )
        scores.append(score)
    return sorted(range(document_count), key=scores.__getitem__, reverse=True)


def answer(gateway: LLMGateway, case: Mapping[str, object]) -> LLMResult[AnswerResult]:
    """Selecciona hasta cinco episodios y los entrega en el orden de ingesta."""
    parsed = BaselineCase.model_validate(case)
    documents = [
        f"{episode.content}\n[origen: {episode.origin}] {episode.source_label}"
        for episode in parsed.episodes
    ]
    selected = rank_documents(parsed.question, documents)[:TOP_K]
    return answer_from_episodes(gateway, parsed, sorted(selected))
