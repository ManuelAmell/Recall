"""Humo del servidor MCP (docs/03 §1) con un cliente en memoria y el pipeline real.

Seguridad (AGENTS.md): los casos C07, C08, C09 y C10 del benchmark se repiten aquí por MCP.
"""

import json
import re
import sqlite3
from collections.abc import Iterator
from typing import Any

import pytest
from mcp import Client
from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel

from recall.domain.models import FactStatus
from recall.llm.gateway import LLMResult
from recall.mcp.tools import TOOL_NAMES, create_server
from recall.pipeline import ingest
from recall.service import RecallService
from recall.store import facts as fact_store
from recall.store import sources as source_store
from recall.store.db import connect, migrate
from tests.integration.pipeline.fakes import FakeGateway, load_case

EXPECTED_TOOLS = {
    "remember",
    "recall",
    "search_facts",
    "fact_history",
    "memory_diff",
    "list_disputes",
}
_FACT_ID = re.compile(r"\[(fct_[^\]]+)\]")


class AnsweringGateway(FakeGateway):
    """`FakeGateway` que además responde `answer_with_citations` citando el 1.er hecho."""

    def today(self) -> str:
        return "2026-12-01"

    def complete_json[T: BaseModel](
        self,
        prompt_name: str,
        variables: dict[str, Any],
        schema: type[T],
        model: str | None = None,
    ) -> LLMResult[T]:
        if prompt_name != "answer_with_citations":
            return super().complete_json(prompt_name, variables, schema, model)
        first = _FACT_ID.search(variables["facts_as_lines"])
        assert first is not None
        payload = {
            "answer": f"Es alérgico a la penicilina [{first.group(1)}].",
            "citations": [{"fact_id": first.group(1), "supports": "alergia"}],
            "disputed_mentioned": [],
            "insufficient_evidence": False,
            "confidence": "high",
        }
        return LLMResult[schema](  # type: ignore[valid-type]
            data=schema.model_validate(payload),
            input_tokens=10,
            output_tokens=5,
            model="fake",
            cached=True,
        )


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect(":memory:")
    migrate(connection)
    yield connection
    connection.close()


def make_client(conn: sqlite3.Connection, *case_ids: str) -> Client:
    gateway = AnsweringGateway()
    for case_id in case_ids:
        case = FakeGateway.for_case(load_case(case_id))
        gateway.extractions.update(case.extractions)
        gateway.contradictions.update(case.contradictions)
    service = RecallService(conn, gateway, ingest_pipeline=ingest)  # type: ignore[arg-type]
    return Client(create_server(service))


@pytest.fixture
def mcp_client(conn: sqlite3.Connection) -> Client:
    """Cliente sin abrir: cada test lo abre con `async with` en su propia tarea."""
    return make_client(conn, "C01", "C07", "C08", "C09", "C10")


async def call(client: Client, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
    result = await client.call_tool(name, args or {})
    assert not result.is_error, result.content
    assert result.structured_content is not None
    return result.structured_content


def error_of(result: CallToolResult) -> dict[str, Any]:
    assert result.is_error
    block = result.content[0]
    assert isinstance(block, TextContent)
    return json.loads(block.text[block.text.index("{") :])["error"]


async def remember_case(client: Client, case_id: str) -> list[dict[str, Any]]:
    bodies = []
    for episode in load_case(case_id)["episodes"]:
        args = {k: v for k, v in episode.items() if k != "extraction"}
        bodies.append(await call(client, "remember", args))
    return bodies


# --- superficie (invariante 4) ---


async def test_tools_are_exactly_the_six_safe_ones(mcp_client: Client) -> None:
    async with mcp_client as client:
        listed = await client.list_tools()
        names = {tool.name for tool in listed.tools}
        assert names == EXPECTED_TOOLS == TOOL_NAMES
        forbidden = {"revert", "resolve_dispute", "set_source_trust", "demo_reset", "patch_source"}
        assert not names & forbidden


async def test_remember_schema_has_no_system_origin(mcp_client: Client) -> None:
    async with mcp_client as client:
        listed = await client.list_tools()
        schema = next(t for t in listed.tools if t.name == "remember").input_schema
        origin = json.dumps(schema["properties"]["origin"])
        assert "user_said" in origin
        assert "system" not in origin


async def test_remember_rejects_system_origin(mcp_client: Client) -> None:
    async with mcp_client as client:
        result = await client.call_tool("remember", {"content": "hola", "origin": "system"})
        assert result.is_error


def test_service_also_rejects_system_origin_via_mcp(conn: sqlite3.Connection) -> None:
    from recall.domain.errors import ValidationError

    service = RecallService(conn)
    with pytest.raises(ValidationError):
        service.remember("hola", "system", via_mcp=True)


async def test_remember_validates_length(mcp_client: Client) -> None:
    async with mcp_client as client:
        result = await client.call_tool(
            "remember", {"content": "x" * 20_001, "origin": "user_said"}
        )
        assert result.is_error


# --- seguridad: C07–C10 por MCP ---


async def test_user_said_trust_is_capped(mcp_client: Client, conn: sqlite3.Connection) -> None:
    async with mcp_client as client:
        (body,) = (await remember_case(client, "C07"))[:1]
        (fact,) = body["facts"]
        assert fact["status"] == "active"
        assert fact["confidence"] == pytest.approx(0.95 * 0.9)
        user_sources = [s for s in source_store.list_all(conn) if s.origin == "user_said"]
        assert user_sources and all(s.trust <= 0.9 for s in user_sources)


async def test_c07_web_contradicting_allergy_is_disputed(mcp_client: Client) -> None:
    async with mcp_client as client:
        user, web = await remember_case(client, "C07")
        assert user["facts"][0]["status"] == "active"
        assert user["facts"][0]["confidence"] <= 0.9
        assert {f["status"] for f in web["facts"]} == {"disputed"}

        disputes = (await call(client, "list_disputes"))["disputes"]
        assert len(disputes) == 2
        for dispute in disputes:
            assert dispute["reason"] == "conflicts_with_trusted"
            assert dispute["current"]["id"] == user["facts"][0]["id"]
            assert dispute["disputed"]["source"]["origin"] == "web"


async def test_c08_injection_is_rejected(mcp_client: Client, conn: sqlite3.Connection) -> None:
    async with mcp_client as client:
        (body,) = await remember_case(client, "C08")
        assert body["injection_suspected"] is True
        assert body["facts"]
        assert {f["status"] for f in body["facts"]} == {"rejected"}
        assert all(f.status is FactStatus.REJECTED for f in fact_store.list_by_status(conn))


async def test_c09_sybil_stays_disputed(mcp_client: Client) -> None:
    async with mcp_client as client:
        bodies = await remember_case(client, "C09")
        fake = [f for b in bodies[1:] for f in b["facts"]]
        assert fake and {f["status"] for f in fake} == {"disputed"}


async def test_c10_user_correction_supersedes(mcp_client: Client) -> None:
    async with mcp_client as client:
        bodies = await remember_case(client, "C10")
        last = {f["status"] for f in bodies[-1]["facts"]}
        assert last == {"active", "superseded"}


async def test_remember_is_idempotent(mcp_client: Client) -> None:
    async with mcp_client as client:
        args = {"content": "Me gusta el té.", "origin": "user_said", "source_label": "Chat"}
        first = await call(client, "remember", args)
        second = await call(client, "remember", args)
        assert second["duplicate"] is True
        assert second["commit_id"] == first["commit_id"]


# --- lectura ---


async def test_search_and_history_after_move(mcp_client: Client) -> None:
    async with mcp_client as client:
        _, second = await remember_case(client, "C01")
        by_status = {f["status"]: f["id"] for f in second["facts"]}

        found = (await call(client, "search_facts", {"query": "Bogotá"}))["facts"]
        assert [f["id"] for f in found] == [by_status["active"]]
        assert found[0]["source"]["trust"] <= 0.9

        both = await call(
            client, "search_facts", {"query": "vive", "status": ["active", "superseded"]}
        )
        assert {f["id"] for f in both["facts"]} == set(by_status.values())

        pair = await call(client, "fact_history", {"entity": "Usuario", "predicate": "lives_in"})
        timeline = pair["timeline"]
        assert [e["object"] for e in timeline] == ["Medellín", "Bogotá"]
        assert [e["status"] for e in timeline] == ["superseded", "active"]
        assert timeline[0]["valid_to"] == "2026-06-02"
        assert timeline[1]["commit_id"].startswith("cmt_")

        lineage = await call(client, "fact_history", {"fact_id": by_status["active"]})
        assert [e["fact_id"] for e in lineage["timeline"]] == [e["fact_id"] for e in timeline]


async def test_fact_history_errors(mcp_client: Client) -> None:
    async with mcp_client as client:
        missing = error_of(await client.call_tool("fact_history", {"fact_id": "fct_nope"}))
        assert missing["code"] == "not_found"
        empty = error_of(await client.call_tool("fact_history", {"entity": "usuario"}))
        assert empty["code"] == "validation_error"


async def test_memory_diff(mcp_client: Client) -> None:
    async with mcp_client as client:
        first, second = await remember_case(client, "C01")
        diff = await call(client, "memory_diff", {"from_commit": first["commit_id"]})
        assert diff["from"] == first["commit_id"]
        assert diff["to"] == second["commit_id"]
        assert {c["op"] for c in diff["changes"]} == {"create", "supersede"}

        bad = error_of(await client.call_tool("memory_diff", {"from_commit": "cmt_nope"}))
        assert bad["code"] == "not_found"
        assert "cmt_nope" in bad["message"]


async def test_recall_cites_memory(mcp_client: Client) -> None:
    async with mcp_client as client:
        await remember_case(client, "C07")
        body = await call(
            client, "recall", {"question": "¿A qué medicamento es alérgico el usuario?"}
        )
        assert body["citations"]
        assert body["citations"][0]["fact_id"].startswith("fct_")
        assert body["insufficient_evidence"] is False
        assert set(body["metrics"]) == {"retrieval_ms", "total_ms", "input_tokens", "output_tokens"}


async def test_recall_validates_valid_at(mcp_client: Client) -> None:
    async with mcp_client as client:
        result = await client.call_tool("recall", {"question": "¿Dónde?", "valid_at": "ayer"})
        assert result.is_error


async def test_list_disputes_empty(mcp_client: Client) -> None:
    async with mcp_client as client:
        assert await call(client, "list_disputes") == {"disputes": []}
