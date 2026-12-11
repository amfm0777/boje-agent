"""Punto de entrada de FastAPI."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from boeclaro.api.routes.health import router as health_router
from boeclaro.config import load_config


def create_app(config_path: str | Path | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.config = load_config(config_path)
        yield

    app = FastAPI(title="BOE·BOJA Claro", lifespan=lifespan)
    app.include_router(health_router, prefix="/api")
    return app


app = create_app()
