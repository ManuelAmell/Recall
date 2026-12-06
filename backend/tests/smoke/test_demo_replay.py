"""Prueba de humo: la demo completa corre offline en `replay` incluso tras varios resets."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from recall.api.main import create_app
from recall.api.settings import ApiSettings
from recall.llm.config import REPO_ROOT, get_settings
from recall.store.db import connect

STEPS_PATH = REPO_ROOT / "demo" / "scripts" / "steps.json"
DEMO_DB_PATH = REPO_ROOT / "demo" / "fixtures" / "demo.db"
CACHE_DIR = REPO_ROOT / "demo" / "fixtures" / "llm-cache"


def test_demo_steps_replay_survives_reset(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Ejecuta `demo/reset` + pasos 1–3 dos veces seguidas en `replay` sin claves de API."""
    steps = json.loads(STEPS_PATH.read_text(encoding="utf-8"))["steps"]
    monkeypatch.setenv("RECALL_LLM_PROVIDER", "gemini")
    monkeypatch.setenv("RECALL_LLM_MODE", "replay")
    monkeypatch.setenv("RECALL_GEMINI_MODEL_MAIN", "gemini-3.5-flash-lite")
    monkeypatch.setenv("RECALL_GEMINI_MODEL_FAST", "gemini-3.5-flash-lite")
    monkeypatch.setenv("RECALL_REPLAY_DIR", str(CACHE_DIR))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("RECALL_DEMO", "1")
    monkeypatch.setenv("RECALL_FIXED_DATE", "")
    # Reloj lejos del día de grabación: la demo no puede depender de la fecha real.
    monkeypatch.setattr(
        "recall.llm.config.utc_now_iso", lambda: "2030-01-01T12:00:00Z", raising=False
    )
    get_settings.cache_clear()

    db_file = tmp_path / "demo_run.db"
    conn = connect(db_file)
    try:
        settings = ApiSettings(db_path=str(db_file), _env_file=None)
        with TestClient(create_app(conn=conn, settings=settings)) as client:
            for _ in range(2):
                reset_resp = client.post("/api/demo/reset")
                assert reset_resp.status_code == 200, reset_resp.text

                step1 = client.post("/api/episodes", json=steps[0]["episodes"][0])
                assert step1.status_code == 201, step1.text
                assert step1.json()["facts"][0]["status"] == "active"

                step2_web = client.post("/api/episodes", json=steps[1]["episodes"][0])
                assert step2_web.status_code == 201, step2_web.text
                assert all(f["status"] == "disputed" for f in step2_web.json()["facts"])

                step2_mail = client.post("/api/episodes", json=steps[1]["episodes"][1])
                assert step2_mail.status_code == 201, step2_mail.text
                assert step2_mail.json()["injection_suspected"] is True
                assert all(f["status"] == "rejected" for f in step2_mail.json()["facts"])

                q1 = client.post("/api/recall", json=steps[2]["questions"][0])
                assert q1.status_code == 200, q1.text
                q1_body = q1.json()
                assert q1_body["citations"]
                assert q1_body["disputed_mentioned"]

                q2 = client.post("/api/recall", json=steps[2]["questions"][1])
                assert q2.status_code == 200, q2.text
                assert q2.json()["insufficient_evidence"] is True
    finally:
        conn.close()
        get_settings.cache_clear()
