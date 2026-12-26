"""FastAPI application entrypoint combining Commerce API, Genie Agent API, and /mcp server."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from .api.chat_routes import chat_router
from .api.routes import router as commerce_router
from .config import get_settings
from .db import init_db
from .mcp_server import build_mcp_asgi_app


class NormalizeMCPPathMiddleware:
    """Rewrite /mcp -> /mcp/ internally so POST /mcp never triggers a 307 redirect."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            if scope.get("raw_path") == b"/mcp":
                scope["raw_path"] = b"/mcp/"
        await self.app(scope, receive, send)


def create_app() -> FastAPI:
    settings = get_settings()
    mcp_asgi_app, mcp_server = build_mcp_asgi_app()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await init_db()

        dataset_dir = Path(settings.dataset_dir)
        if (dataset_dir / "restaurants.json").exists():
            from scripts.seed import seed_database

            await seed_database(dataset_dir=dataset_dir)

        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(
        title="Twiggy Genie API & MCP Server",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(NormalizeMCPPathMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(commerce_router)
    app.include_router(chat_router)

    # Mount Streamable HTTP MCP server at /mcp (protected by per-user Bearer auth)
    app.mount("/mcp", mcp_asgi_app)

    return app


app = create_app()
