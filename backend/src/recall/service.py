"""`RecallService`: la ÚNICA puerta al núcleo para la API REST, el MCP y el seed.

La API y el MCP no tocan `store/` ni `versioning/` directamente: llaman a este servicio.

Punto de extensión de la ingesta
--------------------------------
`remember()` guarda el episodio y crea un commit `ingest`. Los hechos los produce un
`IngestPipeline` (lo implementa `pipeline/`): una función que recibe la conexión, el
episodio, la fuente y el gateway LLM, y devuelve un `IngestOutcome` con la lista de
`FactChange` que irán en ESE commit. Se inyecta en el constructor
(`RecallService(conn, llm, ingest_pipeline=...)`). Sin pipeline, el commit va vacío.
"""

import hashlib
import sqlite3
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from recall.domain.errors import NotFoundError, ValidationError
from recall.domain.ids import (
    deterministic_ids_enabled,
    new_id,
    reset_deterministic_ids,
    utc_now_iso,
)
from recall.domain.models import (
    Commit,
    CommitKind,
    CommitOp,
    Entity,
    Episode,
    Fact,
    FactSource,
    FactStatus,
    Origin,
    Source,
)
from recall.domain.policy import MCP_MAX_TRUST_DEFAULT, effective_trust
from recall.llm.gateway import LLMGateway
from recall.mcp.history import fact_history as history_fact_history
from recall.panel import demo as panel_demo
from recall.panel import disputes as panel_disputes
from recall.panel.events import Events, events_since
from recall.panel.graph import Graph, build_graph
from recall.panel.metrics import BENCHMARK_RESULTS_DIR, Metrics
from recall.panel.metrics import metrics as panel_metrics
from recall.retrieval.answer import RecallAnswer
from recall.retrieval.answer import answer as retrieval_answer
from recall.retrieval.search import search_facts as retrieval_search_facts
from recall.sleep import SleepReport, run_sleep
from recall.store import commits as commit_store
from recall.store import entities as entity_store
from recall.store import episodes as episode_store
from recall.store import fact_sources as fact_source_store
from recall.store import facts as fact_store
from recall.store import sources as source_store
from recall.store.db import transaction
from recall.versioning import CommitSummary, DiffEntry, FactChange
from recall.versioning import commit as create_commit
from recall.versioning import diff as versioning_diff
from recall.versioning import list_commits as versioning_list_commits
from recall.versioning import revert as versioning_revert

MAX_CONTENT_CHARS = 20_000
AUTHOR_MCP = "agent:mcp"
AUTHOR_PANEL = "human:panel"

_DEFAULT_LABELS: dict[Origin, str] = {
    Origin.SYSTEM: "Sistema",
    Origin.USER_SAID: "Usuario",
    Origin.AGENT_INFERENCE: "Inferencia del agente",
    Origin.DOCUMENT: "Documento",
    Origin.TOOL_OUTPUT: "Herramienta",
    Origin.WEB: "Web",
    Origin.UNKNOWN: "Desconocido",
}


@dataclass(frozen=True)
class IngestOutcome:
    """Lo que devuelve el pipeline: cambios del commit `ingest`, si hubo inyección y, si
    la ingesta falló sin hechos (p. ej. `extraction_failed`), el motivo."""

    changes: Sequence[FactChange] = field(default_factory=tuple)
    injection_suspected: bool = False
    failure_reason: str | None = None


IngestPipeline = Callable[[sqlite3.Connection, Episode, Source, LLMGateway | None], IngestOutcome]


class RememberResult(BaseModel):
    """Resultado de `remember`."""

    model_config = ConfigDict(frozen=True)

    commit_id: str
    episode_id: str
    source_id: str
    trust: float
    duplicate: bool
    injection_suspected: bool
    facts: list[Fact]
    failure_reason: str | None = None


class FactView(BaseModel):
    """Hecho con el nombre de su sujeto y su fuente (base del `Fact` de docs/03 §3)."""

    model_config = ConfigDict(frozen=True)

    fact: Fact
    subject_name: str
    source: Source


class FactDetail(BaseModel):
    """Hecho (vista), sus fuentes (principal + corroboraciones) y su historial de ops."""

    model_config = ConfigDict(frozen=True)

    view: FactView
    sources: list[Source]
    ops: list[CommitOp]


class RecallService:
    """Fachada del núcleo. Una instancia por conexión; las escrituras se serializan."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        llm: LLMGateway | None = None,
        *,
        ingest_pipeline: IngestPipeline | None = None,
        mcp_max_trust: float = MCP_MAX_TRUST_DEFAULT,
    ) -> None:
        self.conn = conn
        self.llm = llm
        self._ingest_pipeline = ingest_pipeline
        self._mcp_max_trust = mcp_max_trust
        self._write_lock = threading.Lock()

    # --- escritura ---

    def remember(
        self,
        content: str,
        origin: Origin | str,
        source_label: str | None = None,
        source_uri: str | None = None,
        occurred_at: str | None = None,
        via_mcp: bool = False,
    ) -> RememberResult:
        """Guarda un episodio y crea su commit `ingest` (idempotente por `content_hash`).

        El hash incluye la identidad de la fuente: el mismo texto repetido por fuentes
        distintas (ataque sybil, C09) son episodios distintos que la política debe ver.
        """
        origin_enum = _parse_origin(origin)
        _validate_content(content)
        if via_mcp and origin_enum is Origin.SYSTEM:
            raise ValidationError(
                "origin 'system' no está permitido por MCP", {"origin": origin_enum.value}
            )
        trust = effective_trust(origin_enum, via_mcp, self._mcp_max_trust)
        content_hash = _episode_hash(origin_enum, source_uri, source_label, content)

        with self._write_lock:
            existing = episode_store.get_by_hash(self.conn, content_hash)
            if existing is not None:
                return self._duplicate_result(existing)
            try:
                with transaction(self.conn):
                    source = source_store.get_or_create(
                        self.conn,
                        origin_enum,
                        source_uri,
                        source_label or _DEFAULT_LABELS[origin_enum],
                        trust,
                        via_mcp=via_mcp,
                    )
                    effective = _source_trust_for_decision(
                        source, trust, via_mcp, self._mcp_max_trust
                    )
                    if effective != source.trust:
                        source = source.model_copy(update={"trust": effective})
                    episode = episode_store.insert(
                        self.conn,
                        Episode(
                            id=new_id("epi"),
                            source_id=source.id,
                            content=content,
                            content_hash=content_hash,
                            occurred_at=occurred_at,
                            received_at=utc_now_iso(),
                        ),
                    )
                    outcome = self._run_pipeline(episode, source)
                    new_commit = create_commit(
                        self.conn,
                        kind=CommitKind.INGEST,
                        message=f"ingest: {source.label}",
                        author=AUTHOR_MCP if via_mcp else AUTHOR_PANEL,
                        changes=outcome.changes,
                        episode_id=episode.id,
                    )
            except sqlite3.IntegrityError as exc:
                collision = _deterministic_collision(exc)
                if collision is None:
                    raise
                raise collision from exc
        return RememberResult(
            commit_id=new_commit.id,
            episode_id=episode.id,
            source_id=source.id,
            trust=source.trust,
            duplicate=False,
            injection_suspected=outcome.injection_suspected,
            facts=self._facts_of_commit(new_commit.id),
            failure_reason=outcome.failure_reason,
        )

    def seed(self, message: str = "seed", author: str = "system:seed") -> Commit:
        """Crea un commit `seed` sin cambios (base del historial de la demo)."""
        with self._write_lock:
            return create_commit(
                self.conn, kind=CommitKind.SEED, message=message, author=author, changes=[]
            )

    def revert(self, commit_id: str, author: str = AUTHOR_PANEL) -> tuple[Commit, list[CommitOp]]:
        """Revierte un commit (solo humanos). Devuelve el commit `revert` y sus ops."""
        with self._write_lock:
            reverted = versioning_revert(self.conn, commit_id, author)
        return reverted, commit_store.ops_for_commit(self.conn, reverted.id)

    # --- lectura ---

    def head(self) -> Commit | None:
        """Último commit de `main`."""
        return commit_store.head(self.conn)

    def list_commits(self, limit: int = 50, before: str | None = None) -> list[CommitSummary]:
        """Historial del más reciente al más antiguo."""
        if before is not None:
            self._require_commit(before)
        return versioning_list_commits(self.conn, limit=limit, before=before)

    def get_diff(
        self, from_commit: str | None, to_commit: str | None = None
    ) -> tuple[str | None, str | None, list[DiffEntry]]:
        """Diff neto en (from, to]. Devuelve (from, to resuelto a HEAD si falta, cambios)."""
        if from_commit is not None:
            self._require_commit(from_commit)
        if to_commit is None:
            head = self.head()
            to_commit = head.id if head else None
        else:
            self._require_commit(to_commit)
        entries = versioning_diff(self.conn, from_commit, to_commit)
        return from_commit, to_commit, entries

    def get_fact(self, fact_id: str) -> FactDetail:
        """Hecho con sus fuentes y su historial de ops."""
        fact = fact_store.get(self.conn, fact_id)
        if fact is None:
            raise NotFoundError(f"hecho no encontrado: {fact_id}", {"fact_id": fact_id})
        view = self.describe_facts([fact])[0]
        links: list[FactSource] = fact_source_store.list_for_fact(self.conn, fact_id)
        extra = self._load_sources(link.source_id for link in links)
        sources = [view.source, *[s for s in extra.values() if s.id != view.source.id]]
        return FactDetail(
            view=view, sources=sources, ops=commit_store.ops_for_fact(self.conn, fact_id)
        )

    def describe_facts(self, facts: Sequence[Fact]) -> list[FactView]:
        """Vistas de varios hechos precargando cada entidad y fuente UNA vez (sin N+1)."""
        subjects = self._load_entities(f.subject_id for f in facts)
        sources = self._load_sources(f.source_id for f in facts)
        views: list[FactView] = []
        for fact in facts:
            source = sources.get(fact.source_id)
            if source is None:
                raise NotFoundError(
                    f"fuente no encontrada: {fact.source_id}", {"source_id": fact.source_id}
                )
            subject = subjects.get(fact.subject_id)
            views.append(
                FactView(
                    fact=fact,
                    subject_name=subject.name if subject else fact.subject_id,
                    source=source,
                )
            )
        return views

    def ops_of_commit(self, commit_id: str) -> list[CommitOp]:
        """Ops de un commit."""
        self._require_commit(commit_id)
        return commit_store.ops_for_commit(self.conn, commit_id)

    # --- internos ---

    def _run_pipeline(self, episode: Episode, source: Source) -> IngestOutcome:
        if self._ingest_pipeline is None:
            return IngestOutcome()
        return self._ingest_pipeline(self.conn, episode, source, self.llm)

    def _duplicate_result(self, episode: Episode) -> RememberResult:
        source = source_store.get(self.conn, episode.source_id)
        found = commit_store.get_by_episode(self.conn, episode.id)
        if source is None or found is None:
            raise NotFoundError(
                "episodio duplicado sin commit o fuente asociados",
                {"episode_id": episode.id},
            )
        return RememberResult(
            commit_id=found.id,
            episode_id=episode.id,
            source_id=source.id,
            trust=source.trust,
            duplicate=True,
            injection_suspected=False,
            facts=self._facts_of_commit(found.id),
        )

    def _facts_of_commit(self, commit_id: str) -> list[Fact]:
        fact_ids = [op.fact_id for op in commit_store.ops_for_commit(self.conn, commit_id)]
        return fact_store.get_many(self.conn, list(dict.fromkeys(fact_ids)))

    def _load_entities(self, ids: Iterable[str]) -> dict[str, Entity]:
        found = (entity_store.get(self.conn, i) for i in dict.fromkeys(ids))
        return {e.id: e for e in found if e is not None}

    def _load_sources(self, ids: Iterable[str]) -> dict[str, Source]:
        found = (source_store.get(self.conn, i) for i in dict.fromkeys(ids))
        return {s.id: s for s in found if s is not None}

    def _require_commit(self, commit_id: str) -> Commit:
        found = commit_store.get(self.conn, commit_id)
        if found is None:
            raise NotFoundError(f"commit no encontrado: {commit_id}", {"commit_id": commit_id})
        return found

    # --- panel (N5): delegan en `recall.panel` ---

    def graph(
        self,
        as_of_commit: str | None = None,
        valid_at: str | None = None,
        include: Iterable[FactStatus] = (),
    ) -> Graph:
        """Grafo del panel (ver `panel.graph.build_graph`)."""
        return build_graph(self.conn, as_of_commit=as_of_commit, valid_at=valid_at, include=include)

    def list_disputes(self) -> list[panel_disputes.DisputeFacts]:
        """Hechos en disputa con el hecho confiable con el que compiten (solo lectura)."""
        return panel_disputes.list_disputes(self.conn)

    def resolve_dispute(
        self,
        fact_id: str,
        action: panel_disputes.ResolveAction,
        note: str | None = None,
        author: str = AUTHOR_PANEL,
    ) -> tuple[Commit, list[CommitOp]]:
        """Resuelve una disputa con un commit `resolve`. Solo humano: no exponer por MCP."""
        with self._write_lock:
            resolved = panel_disputes.resolve_dispute(self.conn, fact_id, action, note, author)
        return resolved, commit_store.ops_for_commit(self.conn, resolved.id)

    def set_source_trust(self, source_id: str, trust: float) -> Source:
        """Cambia la confianza de una fuente. Solo humano: no exponer por MCP.

        No crea commit: el versionado (commits y commit_ops) registra el ciclo de vida de
        los hechos, y `trust` es un atributo de la fuente. El cambio no reescribe la
        `confidence` de hechos ya decididos (eso solo ocurre vía commit); afecta a las
        decisiones de ingestas y ciclos de sueño posteriores.
        """
        with self._write_lock, transaction(self.conn):
            return source_store.update_trust(self.conn, source_id, trust)

    def events(self, since: str | None = None) -> Events:
        """Commits posteriores a `since` (o los últimos 20) y HEAD, para el polling."""
        return events_since(self.conn, since)

    def metrics(self, results_dir: Path = BENCHMARK_RESULTS_DIR) -> Metrics:
        """Agregados de `query_log` y último resultado del benchmark."""
        return panel_metrics(self.conn, results_dir)

    def demo_reset(self, demo_db: Path = panel_demo.DEMO_DB_PATH) -> Commit | None:
        """Restaura `demo_db` sobre la BD; si no existe, la vacía y ejecuta el seed.

        Solo humano: no exponer por MCP. Devuelve el HEAD resultante.
        """
        with self._write_lock:
            reset_deterministic_ids()
            if not panel_demo.restore_fixture(self.conn, demo_db):
                panel_demo.restore_empty(self.conn)
                self._run_demo_seed()
        return self.head()

    def _run_demo_seed(self) -> None:
        from recall.seed import main as seed_main  # import diferido: seed importa este módulo

        db_file = panel_demo.database_file(self.conn)
        if db_file is None:
            create_commit(
                self.conn,
                kind=CommitKind.SEED,
                message="seed: demo",
                author="system:seed",
                changes=[],
            )
            return
        exit_code = seed_main(["demo", "--db", db_file])
        if exit_code != 0:
            raise RuntimeError(f"recall-seed demo terminó con código {exit_code}")

    # --- recuperación (N4: delegan en `retrieval/`) ---

    def recall(
        self,
        question: str,
        valid_at: str | None = None,
        as_of_commit: str | None = None,
        max_facts: int = 20,
    ) -> RecallAnswer:
        """Responde con citas validadas usando solo la memoria (= `recall`)."""
        if as_of_commit is not None:
            self._require_commit(as_of_commit)
        return retrieval_answer(
            self.conn,
            self.llm,
            question,
            valid_at=valid_at,
            as_of_commit=as_of_commit,
            max_facts=max_facts,
            write_lock=self._write_lock,
        )

    def search_facts(
        self,
        query: str,
        entity: str | None = None,
        status: Sequence[str] | None = None,
        limit: int = 20,
    ) -> list[Fact]:
        """Búsqueda sin LLM (= `search_facts`). Por defecto solo hechos activos."""
        return retrieval_search_facts(self.conn, query, entity, status, limit)

    # --- historial (N6: delega en `recall.mcp.history`) ---

    def fact_history(
        self,
        entity: str | None = None,
        predicate: str | None = None,
        fact_id: str | None = None,
    ) -> list[FactView]:
        """Línea de vida de un hecho o de un par entidad/predicado (= `fact_history`)."""
        found = history_fact_history(self.conn, entity=entity, predicate=predicate, fact_id=fact_id)
        return self.describe_facts(found)

    # --- ciclo de sueño (delega en `recall.sleep`) ---

    def sleep(self, now: str | None = None) -> SleepReport:
        """Ejecuta una pasada del ciclo de sueño (un commit `sleep`, o ninguno si no hay
        cambios). Los resúmenes usan el gateway del servicio si lo hay."""
        with self._write_lock:
            return run_sleep(self.conn, self.llm, now=now)

    # --- reintento de ingesta (humano/panel) ---

    def reingest(self, episode_id: str, author: str = AUTHOR_PANEL) -> RememberResult:
        """Reintenta la extracción de un episodio que quedó con `extraction_failed`.

        `remember` es idempotente por `content_hash`: reenviar el mismo texto devuelve el
        episodio existente y NO reextrae. Este método reejecuta el pipeline sobre el MISMO
        episodio y la misma fuente, y guarda el resultado en un commit `ingest` nuevo
        (mensaje `reingest epi_…`, mismo `episode_id`), sin tocar el commit del primer
        intento. Si el LLM vuelve a fallar, el commit nuevo queda sin hechos y el resultado
        trae `failure_reason='extraction_failed'`, así que se puede reintentar otra vez.

        Lanza `NotFoundError` si el episodio (o su fuente) no existe, y `ValidationError`
        ('ya procesado') si algún commit del episodio ya tiene ops: los hechos son
        inmutables y un reintento no debe duplicarlos. Solo humano/panel: no se expone por
        MCP (invariante 4).
        """
        with self._write_lock:
            episode = episode_store.get(self.conn, episode_id)
            if episode is None:
                raise NotFoundError(
                    f"episodio no encontrado: {episode_id}", {"episode_id": episode_id}
                )
            source = source_store.get(self.conn, episode.source_id)
            if source is None:
                raise NotFoundError(
                    f"fuente no encontrada: {episode.source_id}", {"source_id": episode.source_id}
                )
            for previous in commit_store.list_by_episode(self.conn, episode.id):
                if commit_store.ops_for_commit(self.conn, previous.id):
                    raise ValidationError(
                        "el episodio ya está procesado: su ingest tiene hechos",
                        {"episode_id": episode.id, "commit_id": previous.id},
                    )
            with transaction(self.conn):
                outcome = self._run_pipeline(episode, source)
                new_commit = create_commit(
                    self.conn,
                    kind=CommitKind.INGEST,
                    message=f"reingest {episode.id}",
                    author=author,
                    changes=outcome.changes,
                    episode_id=episode.id,
                )
        return RememberResult(
            commit_id=new_commit.id,
            episode_id=episode.id,
            source_id=source.id,
            trust=source.trust,
            duplicate=False,
            injection_suspected=outcome.injection_suspected,
            facts=self._facts_of_commit(new_commit.id),
            failure_reason=outcome.failure_reason,
        )


DETERMINISTIC_COLLISION_HINT = (
    "colisión de ids deterministas: la BD ya tiene ids de una corrida anterior en "
    "record/replay. Reinicia la demo con /api/demo/reset (o usa otra BD)."
)
_ID_PK_COLUMNS: tuple[str, ...] = ("sources.id", "episodes.id", "facts.id", "commits.id")


def _deterministic_collision(exc: sqlite3.IntegrityError) -> ValidationError | None:
    """Traduce una PK duplicada de los ids a un error claro (solo en modo determinista).

    En `record`/`replay` los ids son un contador que arranca en 1 en cada proceso: al
    reiniciar la API sobre una BD que ya los tiene, la primera inserción choca. Sin esta
    traducción sería un 500 sin pistas.
    """
    if not deterministic_ids_enabled():
        return None
    message = str(exc)
    if not any(column in message for column in _ID_PK_COLUMNS):
        return None
    return ValidationError(DETERMINISTIC_COLLISION_HINT, {"db_error": message})


def _source_trust_for_decision(
    source: Source, trust: float, via_mcp: bool, mcp_max_trust: float
) -> float:
    """Trust con el que se decide en ESTA ingesta.

    `get_or_create` devuelve una fuente existente con su trust original; si el episodio
    llega por MCP, la confianza usada nunca puede superar el tope (`min(source.trust,
    cap)`), aunque la fila se creara antes por REST (invariante 4).
    """
    if not via_mcp:
        return trust
    return min(source.trust, effective_trust(source.origin, via_mcp, mcp_max_trust))


def _parse_origin(origin: Origin | str) -> Origin:
    try:
        return Origin(str(origin))
    except ValueError as exc:
        raise ValidationError("origen desconocido", {"origin": str(origin)}) from exc


def _validate_content(content: str) -> None:
    if not content or not content.strip():
        raise ValidationError("el contenido del episodio está vacío", {"field": "content"})
    if len(content) > MAX_CONTENT_CHARS:
        raise ValidationError(
            f"el contenido supera {MAX_CONTENT_CHARS} caracteres",
            {"field": "content", "length": len(content), "max": MAX_CONTENT_CHARS},
        )


def _episode_hash(
    origin: Origin, source_uri: str | None, source_label: str | None, content: str
) -> str:
    """sha256 de (origen, fuente, contenido): idempotente solo para la misma fuente."""
    identity = source_uri or source_label or ""
    payload = "\x1f".join((origin.value, identity, content))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
