"""Throwaway stdio <-> Streamable HTTP relay proving the bridge idea (M02 spike; the real bridge
is ``planner mcp``, task M10).

Run as a script: ``python stdio_relay.py URL [TOKEN]``. It reads MCP messages from stdin and
forwards them to the planner's ``/mcp`` endpoint, and writes the answers to stdout, with the
SDK's own transports on both sides (so it relays at the message level: whatever the protocol
era, the HTTP side adds the headers). It exits when stdin closes.

Not imported by the tests (and there must be no ``tests/mcp/__init__.py``: it would make this
folder a package named ``mcp`` that hides the SDK).
"""

from __future__ import annotations

import os
import sys
from typing import Any

import anyio
import httpx2
from mcp.client.streamable_http import streamable_http_client
from mcp.server.stdio import stdio_server
from mcp.shared._httpx_utils import create_mcp_http_client


async def _pump(source: Any, sink: Any, name: str) -> None:
    async for message in source:
        if isinstance(message, Exception):  # a line or answer the transport could not read
            print(f"relay: {name}: {message!r}", file=sys.stderr, flush=True)
            continue
        await sink.send(message)


async def relay(url: str, token: str | None) -> None:
    headers = {"Authorization": f"Bearer {token}"} if token else None
    client: httpx2.AsyncClient = create_mcp_http_client(headers=headers)
    async with client, stdio_server() as (stdin_read, stdout_write):
        async with (
            streamable_http_client(url, http_client=client) as (http_read, http_write),
            anyio.create_task_group() as tg,
        ):

            async def upstream() -> None:
                await _pump(stdin_read, http_write, "stdin")
                tg.cancel_scope.cancel()  # the assistant closed stdin: stop

            tg.start_soon(upstream)
            tg.start_soon(_pump, http_read, stdout_write, "http")
        # stdio_server() waits for its stdout writer, which ends only when this side closes.
        await stdout_write.aclose()


def main(argv: list[str]) -> int:
    if not 1 <= len(argv) <= 2:
        print("usage: stdio_relay.py URL [TOKEN]", file=sys.stderr)
        return 2
    anyio.run(relay, argv[0], argv[1] if len(argv) > 1 else None)
    exit_file = os.environ.get("RELAY_EXIT_FILE")  # tests: proof of a clean exit
    if exit_file:
        with open(exit_file, "w", encoding="utf-8") as fh:
            fh.write(str(os.getpid()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
