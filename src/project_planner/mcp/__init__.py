"""The planner's MCP endpoint: the tools an AI assistant uses to read and change a plan (D66).

The planner service offers the tools of ``contract/mcp-tools.json`` over Streamable HTTP at
``/mcp`` (:mod:`.transport`); assistants that speak only stdio reach it through the
``planner mcp`` bridge. Wave 0 (M02) holds only the transport and the ``plan_overview`` tool;
the tools themselves come with M13 and M14.

Do not import the MCP SDK here: ``import project_planner.mcp`` stays cheap, and the SDK is
loaded only by the modules that use it.
"""

from __future__ import annotations

__all__: list[str] = []
