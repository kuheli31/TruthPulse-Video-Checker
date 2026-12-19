"""FastAPI application entry point: uvicorn backend.main:app"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import get_settings
from backend.database import SessionLocal, init_db
from backend.routers import chat, claims, export, health, videos, worker
from backend.security import BodySizeLimitMiddleware
from backend.services import pipeline

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
# httpx logs full request URLs, which can contain search API keys.
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with SessionLocal() as session:
        pipeline.fail_stale_jobs(session)
    pipeline.clean_orphan_uploads()
    yield


settings = get_settings()
app = FastAPI(
    title="TruthPulse Video API",
    description="Multilingual short-form video fact-checking with temporal verification.",
    version="1.0.0",
    lifespan=lifespan,
)
# Multipart framing needs a little more room than the file itself.
app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_upload_bytes + 1024 * 1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
    expose_headers=["Content-Disposition", "Retry-After"],
)

for module in (health, videos, claims, chat, export, worker):
    app.include_router(module.router)


@app.get("/", include_in_schema=False)
def root() -> dict[str, str]:
    return {"name": "TruthPulse Video API", "docs": "/docs", "health": "/api/health"}
