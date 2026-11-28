"""Contexto de episodios crudos para el prompt de respuesta compartido."""

import json
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict
from recall.llm import LLMGateway, LLMResult
from recall.llm.schemas import AnswerResult


class BaselineEpisode(BaseModel):
    model_config = ConfigDict(frozen=True)

    content: str
    origin: str
    source_label: str
    occurred_at: str | None = None
    source_uri: str | None = None


class BaselineCase(BaseModel):
    model_config = ConfigDict(frozen=True)

    episodes: tuple[BaselineEpisode, ...]
    question: str
    valid_at: str | None = None


def answer_from_episodes(
    gateway: LLMGateway,
    case: BaselineCase,
    indices: Sequence[int],
) -> LLMResult[AnswerResult]:
    """Usa el mismo prompt que Recall con identificadores estables por episodio."""
    chunks = [
        f"[chunk_{index + 1}] "
        + json.dumps(case.episodes[index].model_dump(exclude_none=True), ensure_ascii=False)
        for index in indices
    ]
    dates = [episode.occurred_at for episode in case.episodes if episode.occurred_at]
    if case.valid_at:
        dates.append(case.valid_at)
    return gateway.complete_json(
        "answer_with_citations",
        {
            "now": max(dates, default="1970-01-01"),
            "valid_at_or_null": case.valid_at or "null",
            "facts_as_lines": "\n".join(chunks),
            "disputed_as_lines": "",
            "question": case.question,
        },
        AnswerResult,
    )
