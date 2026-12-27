"""Async Streamable HTTP MCP client used by Genie Agent to invoke /mcp with per-user Bearer auth.

Supports both in-process ASGI calls (zero single-worker deadlock when mounted in the same FastAPI app)
and remote HTTP calls when pointed at an external MCP server URL.
"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx
from fastapi import FastAPI

from ..responses import TOOL_RESULTS


class TwiggyMCPClient:
    def __init__(
        self,
        *,
        bearer_token: str,
        app: FastAPI | None = None,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        if app is None and not base_url:
            raise ValueError("TwiggyMCPClient requires either a FastAPI app or a remote base_url.")
        self._bearer_token = bearer_token
        self._app = app
        self._base_url = (base_url or "http://internal-mcp").rstrip("/")
        self._timeout = timeout_seconds
        self._req_id = 0
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "TwiggyMCPClient":
        headers = {
            "Authorization": f"Bearer {self._bearer_token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if self._app is not None:
            transport = httpx.ASGITransport(app=self._app)
            self._client = httpx.AsyncClient(
                transport=transport,
                base_url="http://internal-mcp",
                headers=headers,
                timeout=self._timeout,
            )
        else:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                headers=headers,
                timeout=self._timeout,
            )
        await self._rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "twiggy-genie-agent", "version": "1.0.0"},
            },
        )
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._client is None:
            raise RuntimeError("TwiggyMCPClient must be used inside an async with block.")
        self._req_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": method,
            "params": params or {},
        }
        resp = await self._client.post("/mcp", json=payload)
        resp.raise_for_status()
        data = resp.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid MCP RPC response")
        if "error" in data:
            raise RuntimeError(f"MCP RPC error ({method}): {data['error']}")
        if (data.get("jsonrpc") != "2.0" or type(data.get("id")) is not int or data["id"] != payload["id"]
                or not isinstance(data.get("result"), dict)):
            raise ValueError("Invalid MCP RPC response")
        return data["result"]

    async def list_tools(self) -> list[dict[str, Any]]:
        result = await self._rpc("tools/list", {})
        return result.get("tools", [])

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
        started = time.perf_counter()
        result = await self._rpc(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        try:
            parsed = _parse_tool_result(name, result)
        except (KeyError, ValueError, TypeError):
            parsed = {
                "ok": False, "error_code": "INVALID_MCP_RESPONSE",
                "error": "Cannot verify the tool result. Check the cart or orders before retrying.",
                "details": {},
            }
        return parsed, elapsed_ms


def _parse_tool_result(name: str, result: dict) -> dict:
    if not isinstance(result, dict) or result.get("isError", False) is not False:
        raise ValueError("MCP tool error")
    # Older servers send only JSON text. If both representations are supplied
    # they must agree, including the success flag.
    blocks = result.get("content", [])
    if not isinstance(blocks, list):
        raise ValueError("Invalid MCP content")
    payload = result.get("structuredContent")
    if blocks:
        if len(blocks) != 1 or not isinstance(blocks[0], dict) or blocks[0].get("type") != "text":
            raise ValueError("Expected one JSON text block")
        text = json.loads(blocks[0]["text"])
        if "structuredContent" in result and (
            not isinstance(payload, dict) or type(payload.get("ok")) is not bool or text != payload
        ):
            raise ValueError("Conflicting MCP representations")
        payload = text
    if not isinstance(payload, dict) or type(payload.get("ok")) is not bool:
        raise ValueError("Missing MCP result")
    return TOOL_RESULTS[name].model_validate(payload).model_dump()
