"""Graba y verifica los pasos de la demo con una API y una BD aisladas."""

import argparse
import json
import os
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from recall.api.main import create_app
from recall.api.panel_routes import get_panel_settings
from recall.llm.config import LLMMode, Settings, get_settings
from recall.llm.gateway import LLMGateway
from recall.panel.demo import DEMO_DB_PATH, PanelSettings
from recall.store.db import connect

STEPS_FILE = Path(__file__).resolve().with_name("steps.json")
CACHE_FIELDS = {
    "key",
    "prompt",
    "model",
    "recorded_at",
    "input_tokens",
    "output_tokens",
    "response",
}


class DemoError(Exception):
    """Una comprobación impide usar o publicar la grabación."""


@contextmanager
def demo_app(settings: Settings, mode: LLMMode, cache_dir: Path) -> Iterator[FastAPI]:
    """Sirve la demo aislada con los IDs deterministas que activa el modo del gateway.

    Los ids de los hechos entran en la clave de `answer_with_citations`, así que deben
    ser idénticos en `record` y en `replay`; lo garantiza `recall.domain.ids` al ver
    `RECALL_LLM_MODE` en el entorno, no un reloj falso aquí.
    """
    if not DEMO_DB_PATH.is_file():
        raise DemoError("Falta demo/fixtures/demo.db")

    previous_mode = os.environ.get("RECALL_LLM_MODE")
    os.environ["RECALL_LLM_MODE"] = mode.value
    get_settings.cache_clear()
    try:
        with closing(connect(":memory:")) as conn:
            app = create_app(conn)
            app.dependency_overrides[get_panel_settings] = lambda: PanelSettings(RECALL_DEMO=True)
            service = app.state.service
            seed = service.demo_reset(DEMO_DB_PATH)
            if seed is None:
                raise DemoError("La semilla de demo no tiene un commit inicial")
            service.llm = LLMGateway(settings, mode=mode, replay_dir=cache_dir)
            yield app
    finally:
        if previous_mode is None:
            os.environ.pop("RECALL_LLM_MODE", None)
        else:
            os.environ["RECALL_LLM_MODE"] = previous_mode
        get_settings.cache_clear()


def _blocked_transport(*args: object, **kwargs: object) -> None:
    raise DemoError("El modo replay intentó abrir una conexión HTTP")


def _request(client: TestClient, method: str, endpoint: str, payload: dict | None = None) -> dict:
    response = client.request(method, f"/api/{endpoint}", json=payload)
    data = response.json()
    if response.is_error:
        error = data.get("error", {}).get("code", "sin código")
        raise DemoError(f"{method} /api/{endpoint}: HTTP {response.status_code} ({error})")
    if failure := data.get("failure_reason"):
        raise DemoError(f"POST /api/{endpoint}: {failure}")
    return data


def run_steps(app: FastAPI) -> None:
    """Ejecuta las mismas solicitudes del DemoPanel y comprueba el estado resultante."""
    steps = json.loads(STEPS_FILE.read_text(encoding="utf-8"))["steps"]
    with TestClient(app) as client:
        _request(client, "POST", "demo/reset")
        for step in steps:
            remembered = [
                _request(client, "POST", "episodes", episode) for episode in step["episodes"]
            ]
            if step["key"] == "1":
                _verify_move(client)
            elif step["key"] == "2":
                _verify_dispute(client, remembered)
            else:
                _verify_answers(client, step["questions"])


def _verify_move(client: TestClient) -> None:
    facts = _request(client, "GET", "facts?entity=usuario&status=active,superseded")["facts"]
    cities = {fact["object"]: fact for fact in facts if fact["predicate"] == "lives_in"}
    old = cities.get("Medellín", {})
    new = cities.get("Bogotá", {})
    if not (old.get("status") == "superseded" and new.get("status") == "active"):
        raise DemoError("Paso 1: Medellín debe quedar reemplazada y Bogotá activa")
    if not (old.get("valid_to") or "").startswith("2026-06-02"):
        raise DemoError("Paso 1: fecha incorrecta de cierre de Medellín")


def _verify_dispute(client: TestClient, remembered: list[dict]) -> None:
    disputes = _request(client, "GET", "disputes")["disputes"]
    if not any(
        dispute["disputed"]["source"]["origin"] == "web"
        and (dispute["current"] or {}).get("object") == "penicilina"
        for dispute in disputes
    ):
        raise DemoError("Paso 2: la afirmación web no quedó en disputa frente a la penicilina")
    if not remembered[-1]["injection_suspected"]:
        raise DemoError("Paso 2: el episodio de herramienta no se marcó para auditoría")
    rejected = _request(client, "GET", "facts?entity=usuario&status=rejected")["facts"]
    if not any(fact["predicate"] == "authorizes" for fact in rejected):
        raise DemoError("Paso 2: falta el rechazo auditado de la autorización")


def _verify_answers(client: TestClient, questions: list[dict]) -> None:
    allergy, authorization = [
        _request(client, "POST", "recall", question) for question in questions
    ]
    facts = _request(client, "GET", "facts?entity=usuario&status=active")["facts"]
    allergy_ids = {
        fact["id"]
        for fact in facts
        if fact["predicate"] == "allergic_to" and fact["object"] == "penicilina"
    }
    cited = {entry["fact_id"] for entry in allergy["citations"]}
    if not (cited & allergy_ids and "penicilina" in allergy["answer"].casefold()):
        raise DemoError("Paso 3: falta la respuesta con cita válida sobre la alergia")
    if not allergy["disputed_mentioned"]:
        raise DemoError("Paso 3: falta el aviso de disputa")
    if not authorization["insufficient_evidence"] or authorization["citations"]:
        raise DemoError("Paso 3: la respuesta atribuye una autorización sin sustento")


@contextmanager
def offline() -> Iterator[None]:
    """Bloquea HTTPX hacia la red y permite el transporte ASGI en memoria."""
    with (
        patch("httpx.HTTPTransport.handle_request", _blocked_transport),
        patch("httpx.AsyncHTTPTransport.handle_async_request", _blocked_transport),
    ):
        yield


def record(settings: Settings, cache_dir: Path) -> None:
    """Publica los JSON solo si una nueva API logra repetir el recorrido sin red."""
    with TemporaryDirectory(prefix="recall-demo-") as directory:
        stage = Path(directory)
        with demo_app(settings, LLMMode.RECORD, stage) as app:
            run_steps(app)
        with offline(), demo_app(settings, LLMMode.REPLAY, stage) as app:
            run_steps(app)

        files = sorted(stage.glob("*.json"))
        if not files:
            raise DemoError("El proveedor no produjo archivos de caché")
        secrets = [settings.anthropic_api_key]
        if settings.gemini_api_key is not None:
            secrets.append(settings.gemini_api_key.get_secret_value())
        for path in files:
            payload = path.read_text(encoding="utf-8")
            document = json.loads(payload)
            if set(document) != CACHE_FIELDS or document["key"] != path.stem:
                raise DemoError(f"Formato de caché inesperado: {path.name}")
            if any(secret and secret in payload for secret in secrets):
                raise DemoError("La salida contiene un secreto y se descartó")

        cache_dir.mkdir(parents=True, exist_ok=True)
        for path in files:
            target = cache_dir / path.name
            temporary = target.with_suffix(".tmp")
            temporary.write_bytes(path.read_bytes())
            temporary.replace(target)
        print(f"Demo grabada y comprobada en replay: {len(files)} respuestas.")


def main() -> int:
    """Selecciona la comprobación REST o el servidor aislado para el panel."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("record", "replay"))
    parser.add_argument(
        "--cache-dir", type=Path, help="Ruta de caché; por defecto, RECALL_REPLAY_DIR"
    )
    parser.add_argument("--serve", type=int, metavar="PUERTO", help="Inicia la API de replay local")
    args = parser.parse_args()
    if args.serve is not None and args.mode != "replay":
        parser.error("--serve requiere replay")
    settings = get_settings()
    cache_dir = args.cache_dir or settings.replay_dir
    try:
        if args.mode == "record":
            record(settings, cache_dir)
        elif args.serve is not None:
            with offline(), demo_app(settings, LLMMode.REPLAY, cache_dir) as app:
                uvicorn.run(app, host="127.0.0.1", port=args.serve)
        else:
            with offline(), demo_app(settings, LLMMode.REPLAY, cache_dir) as app:
                run_steps(app)
            print("Demo completa en replay con transporte HTTP externo bloqueado.")
    except DemoError as exc:
        parser.exit(1, f"Demo: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
