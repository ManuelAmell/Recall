"""Gateway LLM falso para los tests del pipeline (sin internet).

Lee un fixture por caso de `tests/fixtures/pipeline/<CASO>.json`:
- `episodes[].extraction`: `ExtractionResult` que devuelve `extract_facts` para ese contenido.
- `contradictions`: por objeto canónico del hecho nuevo, la relación que devuelve
  `detect_contradiction` para TODOS los existentes enviados (por defecto `compatible`).
"""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from recall.llm.gateway import LLMResult
from recall.store.entities import canonicalize

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "pipeline"


def load_case(case_id: str) -> dict[str, Any]:
    """Carga el fixture del caso."""
    return json.loads((FIXTURES / f"{case_id}.json").read_text(encoding="utf-8"))


class FakeGateway:
    """Imita `LLMGateway.complete_json` con respuestas fijas."""

    def __init__(
        self,
        extractions: dict[str, dict[str, Any]] | None = None,
        contradictions: dict[str, dict[str, Any]] | None = None,
        errors: dict[str, Exception] | None = None,
    ) -> None:
        self.extractions = extractions or {}
        self.contradictions = contradictions or {}
        self.errors = errors or {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    @classmethod
    def for_case(cls, case: dict[str, Any]) -> "FakeGateway":
        """Gateway con las extracciones y contradicciones de un fixture."""
        return cls(
            extractions={ep["content"]: ep["extraction"] for ep in case["episodes"]},
            contradictions=case.get("contradictions", {}),
        )

    def complete_json[T: BaseModel](
        self,
        prompt_name: str,
        variables: dict[str, Any],
        schema: type[T],
        model: str | None = None,
    ) -> LLMResult[T]:
        self.calls.append((prompt_name, variables))
        if prompt_name in self.errors:
            raise self.errors[prompt_name]
        if prompt_name == "extract_facts":
            payload = self.extractions.get(variables["content"], {"facts": []})
        elif prompt_name == "detect_contradiction":
            payload = self._contradiction(variables)
        else:
            raise AssertionError(f"prompt inesperado: {prompt_name}")
        return LLMResult[schema](  # type: ignore[valid-type]
            data=schema.model_validate(payload),
            input_tokens=0,
            output_tokens=0,
            model="fake",
            cached=True,
        )

    def _contradiction(self, variables: dict[str, Any]) -> dict[str, Any]:
        new = json.loads(variables["new_fact_json"])
        existing = json.loads(variables["existing_facts_json"])
        rule = self.contradictions.get(
            canonicalize(new["object"]), {"relation": "compatible", "explanation": "fake"}
        )
        return {"comparisons": [{"existing_fact_id": e["id"], **rule} for e in existing]}

    def prompts_called(self) -> list[str]:
        """Nombres de los prompts llamados, en orden."""
        return [name for name, _ in self.calls]
