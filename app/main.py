from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.deps import get_client
from app.api.routes import router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    client = get_client()
    await client.aclose()


app = FastAPI(
    title="OCR + HR Recommendation API",
    description=(
        "Read/extract HR documents with Cloudflare Clairic, decide with Clef, "
        "and return short explanations."
    ),
    version=__version__,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/")
async def root() -> dict[str, str]:
    return {
        "service": "OCR + HR Recommendation API",
        "version": __version__,
        "docs": "/docs",
        "health": "/health",
    }
