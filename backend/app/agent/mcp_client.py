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
        if "error" in data:
            raise RuntimeError(f"MCP RPC error ({method}): {data['error']}")
        return data.get("result", {})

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

        content_blocks = result.get("content", [])
        raw_text = ""
        for block in content_blocks:
            if isinstance(block, dict) and block.get("type") == "text":
                raw_text += block.get("text", "")

        try:
            parsed = json.loads(raw_text) if raw_text else {"ok": True, "raw": result}
            if not isinstance(parsed, dict):
                parsed = {"ok": True, "data": parsed}
        except json.JSONDecodeError:
            parsed = {"ok": not result.get("isError", False), "text": raw_text}

        if result.get("isError"):
            parsed.setdefault("ok", False)

        return parsed, elapsed_ms
