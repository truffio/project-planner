"""Catalogue conformance of the M6 tools (M14, #336): ``tools/list`` equals the catalogue.

The server of :func:`project_planner.mcp.server.build_server` is reached in-process through the
SDK's own client (no service: a stand-in access with no plan open). Checked: the default tool
list is the full catalogue, in its order (M5 then M6); names, titles, descriptions, input
schemas and annotations equal the JSON; the M6 examples are valid input; with no plan open the
change tools answer ``NO_PROJECT`` and ``plans list`` still works (it needs no plan).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import anyio
import jsonschema
import pytest
from mcp import Client, types

from project_planner.mcp.server import ALL_TOOLS, M5_TOOLS, M6_TOOLS, build_server
from project_planner.mcp.transport import SERVER_INSTRUCTIONS, SERVER_NAME

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE: dict[str, Any] = json.loads(
    (ROOT / "contract" / "mcp-tools.json").read_text(encoding="utf-8")
)
M6 = [t for t in CATALOGUE["tools"] if t["milestone"] == "M6"]
CHANGE_TOOLS = [t for t in M6 if t["kind"] == "change"]


class NoPlan:
    """A stand-in for PlanAccess with no plan open; it must never be written to."""

    def snapshot(self) -> None:
        return None

    async def fresh_snapshot(self, timeout: float = 30.0) -> None:
        return None

    async def write(self, request: Mapping[str, Any], *, author: str) -> Any:
        raise AssertionError("nothing is written without a plan")

    async def recent_projects(self) -> list[dict[str, str]]:
        return [{"name": "House", "folder": "C:\\Plans\\House"}]


def answer_schema(name: str) -> dict[str, Any]:
    """A schema for one answer of the catalogue (refs resolve against the whole document)."""
    return {**CATALOGUE, "$ref": f"#/answers/$defs/{name}"}


async def _listing() -> tuple[list[types.Tool], Any, str | None]:
    async with Client(build_server(NoPlan()), mode="legacy") as client:  # type: ignore[arg-type]
        listed = await client.list_tools()
        return listed.tools, client.server_info, client.instructions


def test_the_default_tool_list_is_the_full_catalogue() -> None:
    tools, info, instructions = anyio.run(_listing)
    assert [t.name for t in tools] == [t["name"] for t in CATALOGUE["tools"]]
    assert [t.name for t in ALL_TOOLS] == [t["name"] for t in CATALOGUE["tools"]]
    assert [t.name for t in M5_TOOLS + M6_TOOLS] == [t.name for t in ALL_TOOLS]
    assert [t.name for t in M6_TOOLS] == [t["name"] for t in M6]
    assert info is not None and info.name == SERVER_NAME == CATALOGUE["server"]["name"]
    assert instructions == SERVER_INSTRUCTIONS == CATALOGUE["server"]["instructions"]


@pytest.mark.parametrize("entry", M6, ids=[t["name"] for t in M6])
def test_each_tool_equals_its_catalogue_entry(entry: dict[str, Any]) -> None:
    tools, _, _ = anyio.run(_listing)
    listed = {t.name: t for t in tools}[entry["name"]]
    sent = listed.model_dump(by_alias=True, exclude_none=True, mode="json")
    assert sent["name"] == entry["name"]
    assert sent["title"] == entry["title"]
    assert sent["description"] == entry["description"]
    assert sent["inputSchema"] == entry["inputSchema"]
    assert sent["annotations"] == entry["annotations"]
    assert "outputSchema" not in sent
    # The catalogue's examples are valid input for the schema the assistant gets.
    for example in entry["examples"]:
        jsonschema.validate(example, sent["inputSchema"])


async def _call_all() -> list[tuple[str, types.CallToolResult]]:
    out = []
    async with Client(build_server(NoPlan()), mode="legacy") as client:  # type: ignore[arg-type]
        for entry in CHANGE_TOOLS:
            out.append((entry["name"], await client.call_tool(entry["name"], entry["examples"][0])))
        out.append(("plans", await client.call_tool("plans", {"action": "list"})))
    return out


def test_without_a_plan_the_change_tools_answer_no_project_and_plans_lists() -> None:
    results = anyio.run(_call_all)
    for name, result in results[:-1]:
        answer = result.structured_content
        assert result.is_error is True, name
        assert answer is not None and answer["refused"]["code"] == "NO_PROJECT", name
        assert "No plan is open" in answer["refused"]["reason"]
        jsonschema.validate(answer, answer_schema("NoProject"))
        block = result.content[0]
        assert isinstance(block, types.TextContent) and json.loads(block.text) == answer
    _, listing = results[-1]
    assert listing.is_error is False
    assert listing.structured_content == {
        "ok": True,
        "plans": [{"name": "House", "folder": "C:\\Plans\\House"}],
    }
    plans = next(t for t in M6 if t["name"] == "plans")
    jsonschema.validate(listing.structured_content, plans["answer"])
