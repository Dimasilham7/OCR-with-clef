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
    title="OCR + Recommendation API",
    description=(
        "Extract documents with Cloudflare Clairic, decide with Clef, "
        "and generate short or long-form suggestions. "
        "Includes HR templates plus a general-purpose /api/v1/general endpoint."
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
async def root() -> dict[str, object]:
    return {
        "service": "OCR + Recommendation API",
        "version": __version__,
        "docs": "/docs",
        "health": "/health",
        "endpoints": {
            "ocr": "/api/v1/ocr",
            "analyze_hr": "/api/v1/analyze",
            "recommend_hr": "/api/v1/recommend",
            "general": "/api/v1/general",
            "general_text": "/api/v1/general/text",
        },
        "providers": ["cloudflare", "gemini"],
    }
