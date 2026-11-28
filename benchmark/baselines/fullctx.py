"""Baseline que entrega todos los episodios en el orden de ingesta."""

from collections.abc import Mapping

from recall.llm import LLMGateway, LLMResult
from recall.llm.schemas import AnswerResult

from ._context import BaselineCase, answer_from_episodes


def answer(gateway: LLMGateway, case: Mapping[str, object]) -> LLMResult[AnswerResult]:
    """Responde con el historial completo del caso."""
    parsed = BaselineCase.model_validate(case)
    return answer_from_episodes(gateway, parsed, range(len(parsed.episodes)))
