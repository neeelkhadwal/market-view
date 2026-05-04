"""FastAPI surface for market-view.

Phase 0 ships only the health check. The /ask and /query/{pattern} endpoints
arrive in Phase 3 alongside the orchestrator.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from common.config import get_settings
from common.logging import configure_logging, get_logger
from kg.client import Neo4jClient

log = get_logger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    log.info("api_startup", env=settings.app_env)
    yield
    log.info("api_shutdown")


app = FastAPI(
    title="market-view",
    version="0.0.1",
    description="Stock Knowledge Graph + LLM reasoning system",
    lifespan=_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten before Phase 4 public deploy
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    neo4j: Literal["up", "down"]
    version: str


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness + Neo4j connectivity probe."""
    neo4j_up = "down"
    client = Neo4jClient()
    try:
        client.verify_connectivity()
        neo4j_up = "up"
    except Exception as e:
        log.warning("neo4j_unreachable", error=str(e))
    finally:
        client.close()

    return HealthResponse(
        status="ok" if neo4j_up == "up" else "degraded",
        neo4j=neo4j_up,  # type: ignore[arg-type]
        version="0.0.1",
    )
