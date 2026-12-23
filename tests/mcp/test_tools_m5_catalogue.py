"""Catalogue conformance of the M5 tools (M13, #335): ``tools/list`` equals the catalogue.

The server of :func:`project_planner.mcp.server.build_server` is reached in-process through the
SDK's own client (no service: a stand-in access with no plan open). Checked: the tool list is
exactly the M5 part of the catalogue, in its order; names, titles, descriptions, input schemas
and annotations equal the JSON; the server's name and instructions; every tool answers a call
when no plan is open with ``NO_PROJECT`` (the answer schema of the catalogue), and an unknown
tool with ``UNKNOWN_TOOL``.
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

from project_planner.mcp.server import M5_TOOLS, build_server
from project_planner.mcp.transport import SERVER_INSTRUCTIONS, SERVER_NAME

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE: dict[str, Any] = json.loads(
    (ROOT / "contract" / "mcp-tools.json").read_text(encoding="utf-8")
)
M5 = [t for t in CATALOGUE["tools"] if t["milestone"] == "M5"]


class NoPlan:
    """A stand-in for PlanAccess with no plan open; it must never be written to."""

    def snapshot(self) -> None:
        return None

    async def fresh_snapshot(self, timeout: float = 30.0) -> None:
        return None

    async def write(self, request: Mapping[str, Any], *, author: str) -> Any:
        raise AssertionError("nothing is written without a plan")


def answer_schema(name: str) -> dict[str, Any]:
    """A schema for one answer of the catalogue (refs resolve against the whole document)."""
    return {**CATALOGUE, "$ref": f"#/answers/$defs/{name}"}


async def _listing() -> tuple[list[types.Tool], Any, str | None]:
    async with Client(build_server(NoPlan(), tools=M5_TOOLS), mode="legacy") as client:  # type: ignore[arg-type]
        listed = await client.list_tools()
        info = client.server_info
        return listed.tools, info, client.instructions


def test_tool_list_is_the_m5_part_of_the_catalogue() -> None:
    tools, info, instructions = anyio.run(_listing)
    assert [t.name for t in tools] == [t["name"] for t in M5]
    assert [t.name for t in M5_TOOLS] == [t["name"] for t in M5]
    assert info is not None and info.name == SERVER_NAME == CATALOGUE["server"]["name"]
    assert instructions == SERVER_INSTRUCTIONS == CATALOGUE["server"]["instructions"]


@pytest.mark.parametrize("entry", M5, ids=[t["name"] for t in M5])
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
    async with Client(build_server(NoPlan(), tools=M5_TOOLS), mode="legacy") as client:  # type: ignore[arg-type]
        for entry in M5:
            args = entry["examples"][0]
            out.append((entry["name"], await client.call_tool(entry["name"], args)))
        out.append(("nope", await client.call_tool("change_people", {"changes": []})))
    return out


def test_without_a_plan_every_tool_answers_no_project_and_unknown_tools_are_named() -> None:
    results = anyio.run(_call_all)
    for name, result in results[:-1]:
        answer = result.structured_content
        assert result.is_error is True, name
        assert answer is not None and answer["refused"]["code"] == "NO_PROJECT", name
        assert "No plan is open" in answer["refused"]["reason"]
        jsonschema.validate(answer, answer_schema("NoProject"))
        # The text block is the same object as compact JSON.
        block = result.content[0]
        assert isinstance(block, types.TextContent) and json.loads(block.text) == answer
    _, unknown = results[-1]
    assert unknown.is_error is True
    assert unknown.structured_content is not None
    refused = unknown.structured_content["refused"]
    assert refused["code"] == "UNKNOWN_TOOL" and "change_people" in refused["reason"]


def test_a_tool_that_fails_on_a_bug_answers_internal_error() -> None:
    """#345: an exception in a tool comes back as a refusal, not a bare Python message."""
    from project_planner.mcp.tools import Tool

    async def broken(access: Any, arguments: Mapping[str, Any]) -> Any:
        return [][0]

    tool = Tool({**M5[0], "name": "broken"}, broken)

    async def call() -> types.CallToolResult:
        async with Client(build_server(NoPlan(), tools=(tool,)), mode="legacy") as client:  # type: ignore[arg-type]
            return await client.call_tool("broken", {})

    result = anyio.run(call)
    assert result.is_error is True
    assert result.structured_content is not None
    refused = result.structured_content["refused"]
    assert refused["code"] == "INTERNAL_ERROR"
    assert "IndexError: list index out of range" in refused["reason"]
    assert "Nothing was saved." in refused["reason"]
