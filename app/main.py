"""FastAPI application entry point.

Run locally:
    uvicorn app.main:app --host 0.0.0.0 --port 4000
Docs:
    http://localhost:4000/docs
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.config import get_settings
from app.schemas import DiscoveryResponse, ErrorResponse, ProspectQuery
from app.services.prospect_service import ProspectDiscoveryService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("prospect-discovery")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # One shared async HTTP client for the app's lifetime (connection reuse).
    app.state.http = httpx.AsyncClient(
        headers={"User-Agent": "prospect-discovery/1.0"}
    )
    logger.info("AI Prospect Discovery API v%s started", __version__)
    try:
        yield
    finally:
        await app.state.http.aclose()


app = FastAPI(
    title="AI Multi-Platform Prospect Discovery API",
    version=__version__,
    description=(
        "Discovers relevant public prospects across multiple platforms from a "
        "natural-language query, using an LLM for query understanding and "
        "authorized web search (Google Programmable Search) for discovery. "
        "Returns structured JSON. No private data is accessed and no profiles, "
        "emails or phone numbers are fabricated."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", tags=["meta"])
async def root():
    settings = get_settings()
    return {
        "service": "AI Multi-Platform Prospect Discovery API",
        "version": __version__,
        "docs": "/docs",
        "endpoint": "POST /prospect-discovery",
        "llm_provider": settings.llm_provider,
        "llm_configured": settings.llm_enabled,
        "search_configured": settings.search_enabled,
    }


@app.get("/health", tags=["meta"])
async def health():
    return {"status": "ok", "version": __version__}


@app.post(
    "/prospect-discovery",
    response_model=DiscoveryResponse,
    responses={422: {"model": ErrorResponse}, 502: {"model": ErrorResponse}},
    tags=["discovery"],
)
async def prospect_discovery(payload: ProspectQuery, request: Request):
    """Discover prospects for a natural-language query.

    Example body: `{"query": "Football lovers in Washington DC in USA"}`
    """
    settings = get_settings()
    service = ProspectDiscoveryService(settings, request.app.state.http)
    try:
        return await service.discover(payload.query)
    except Exception as exc:  # last-resort guard -> structured error, not a 500 stack
        logger.exception("discovery failed")
        return JSONResponse(
            status_code=502,
            content=ErrorResponse(
                query=payload.query,
                error="discovery_failed",
                detail=str(exc),
            ).model_dump(),
        )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("unhandled error")
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(error="internal_error", detail=str(exc)).model_dump(),
    )
