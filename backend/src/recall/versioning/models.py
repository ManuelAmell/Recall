"""Modelos del versionado: cambios a aplicar en un commit, entradas de diff y resúmenes."""

from typing import Any, Self

from pydantic import BaseModel, ConfigDict, model_validator

from recall.domain.models import LIFECYCLE_FIELDS, Commit, Fact, OpKind


class FactChange(BaseModel):
    """Un cambio dentro de un commit: crear un hecho o mutar su ciclo de vida.

    - Crear: `FactChange.create(fact)` (op `create`, `fact` obligatorio).
    - Mutar: `FactChange.update(fact_id, op, updates)` con solo campos de `LIFECYCLE_FIELDS`.
    """

    model_config = ConfigDict(frozen=True)

    op: OpKind
    fact: Fact | None = None
    fact_id: str | None = None
    updates: dict[str, Any] = {}

    @model_validator(mode="after")
    def _check_shape(self) -> Self:
        if self.op is OpKind.CREATE:
            if self.fact is None:
                raise ValueError("un cambio 'create' necesita `fact`")
            if self.updates:
                raise ValueError("un cambio 'create' no lleva `updates`")
            return self
        if self.fact is not None:
            raise ValueError("solo los cambios 'create' llevan `fact`")
        if not self.fact_id:
            raise ValueError("un cambio que no es 'create' necesita `fact_id`")
        if not self.updates:
            raise ValueError("un cambio que no es 'create' necesita `updates`")
        forbidden = sorted(set(self.updates) - LIFECYCLE_FIELDS)
        if forbidden:
            raise ValueError(f"campos no modificables (contenido inmutable): {forbidden}")
        return self

    @classmethod
    def create(cls, fact: Fact) -> Self:
        """Cambio que crea `fact` (su `created_commit_id` lo fija el commit)."""
        return cls(op=OpKind.CREATE, fact=fact)

    @classmethod
    def update(cls, fact_id: str, op: OpKind, updates: dict[str, Any]) -> Self:
        """Cambio que aplica `updates` (campos de ciclo de vida) a un hecho existente."""
        return cls(op=op, fact_id=fact_id, updates=updates)

    @property
    def target_id(self) -> str:
        """Id del hecho afectado."""
        if self.fact is not None:
            return self.fact.id
        if self.fact_id is None:
            raise ValueError("cambio sin hecho")
        return self.fact_id


class DiffEntry(BaseModel):
    """Cambio neto de un hecho en un rango de commits."""

    model_config = ConfigDict(frozen=True)

    fact_id: str
    op: OpKind
    before: dict[str, Any] | None
    after: dict[str, Any]
    statement: str
    commit_ids: tuple[str, ...]


class CommitSummary(Commit):
    """Commit con el número de ops (para el historial del panel)."""

    ops_count: int
