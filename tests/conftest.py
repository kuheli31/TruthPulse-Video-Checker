"""Test setup: temporary database, no network, no Gemini quota.

Set TEST_DATABASE_URL to run the same suite against a disposable Postgres with pgvector.
"""

import os
import re
import struct
import tempfile
from datetime import date
from pathlib import Path

_folder = tempfile.mkdtemp(prefix="truthpulse-tests-")
os.environ.update({
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL")
    or f"sqlite:///{(Path(_folder) / 'test.db').as_posix()}",
    "GEMINI_API_KEY": "test-key", "EXTRACTION_MODE": "cloud_light", "VECTOR_BACKEND": "auto",
    "WORKER_API_KEY": "test-worker-key", "GEMINI_MAX_RPM": "100000", "TAVILY_API_KEY": "",
    "GNEWS_API_KEY": "", "RATE_LIMIT_PER_MIN": "1000", "TRUST_PROXY_HEADERS": "false",
    "MAX_UPLOAD_MB": "1", "MAX_VIDEO_SECONDS": "120", "JOB_TIMEOUT_SECONDS": "300",
})

import pytest
from fastapi.testclient import TestClient

from backend import config, schemas, security
from backend.database import Base, SessionLocal
from backend.main import app
from backend.services import extraction, gemini_client, search_connectors
from backend.services.search_connectors import SearchHit


@pytest.fixture(scope="session")
def _running_app():
    with TestClient(app) as client:
        yield client


@pytest.fixture
def settings(monkeypatch, tmp_path):
    current = config.get_settings()
    monkeypatch.setattr(type(current), "upload_dir", tmp_path / "uploads")
    return current


@pytest.fixture
def client(_running_app, settings):
    security.limiter.reset()
    search_connectors._paused_until.clear()
    yield _running_app
    gemini_client.flush_usage()
    with SessionLocal() as session, session.begin():
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())


@pytest.fixture
def db(client):
    with SessionLocal() as session:
        yield session


def vector(*values: float) -> list[float]:
    return list(values) + [0.0] * (768 - len(values))


class FakeGemini:
    """Answers by schema. Set `answers[Schema]` to an instance, a callable or an exception."""

    def __init__(self):
        self.answers = {}
        self.calls = []

    def __call__(self, *, contents, schema, system, operation, fast=False):
        self.calls.append((operation, contents))
        answer = self.answers[schema]
        if isinstance(answer, Exception):
            raise answer
        return answer(contents) if callable(answer) else answer

    def count(self, operation):
        return sum(1 for name, _ in self.calls if name == operation)

    def prompt(self, operation):
        return next(contents for name, contents in self.calls if name == operation)


@pytest.fixture
def gemini(monkeypatch):
    fake = FakeGemini()
    monkeypatch.setattr(gemini_client, "generate_structured", fake)
    monkeypatch.setattr(
        gemini_client, "embed_texts",
        lambda texts, query=False: [vector(1.0, len(t) % 7) for t in texts],
    )
    return fake


@pytest.fixture
def searches(monkeypatch):
    """Replaces the external search and records the queries it receives."""
    state = {"queries": [], "hits": []}

    def fake_search(query_en, query_original):
        state["queries"].append((query_en, query_original))
        return state["hits"]

    monkeypatch.setattr(search_connectors, "dual_query_search", fake_search)
    return state


def mp4_bytes(seconds: int = 12) -> bytes:
    def box(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I4s", 8 + len(body), kind) + body

    mvhd = box(b"mvhd", bytes(12) + struct.pack(">II", 1000, seconds * 1000) + bytes(80))
    return box(b"ftyp", b"isom" + bytes(8)) + box(b"mdat", bytes(64)) + box(b"moov", mvhd)


HINDI = "दिल्ली में बाढ़ आई है"
FLOOD_HITS = [
    SearchHit("https://www.reuters.com/flood", "Delhi flood 2019",
              "Heavy rain caused a flood in Delhi in July 2019.", "ddg", date(2019, 7, 10)),
    SearchHit("https://example.com/flood", "Flood archive",
              "Pictures of the 2019 Delhi flood.", "ddg", date(2019, 7, 12)),
]


def _translate(contents):
    lines = re.findall(r"^\[(\d+)\] (.*)$", contents, re.MULTILINE)
    english = {HINDI: "There is a flood in Delhi"}
    return schemas.LLMTranslations(items=[
        {"id": int(i), "source_language": "hi", "english": english.get(text, f"EN {text}")}
        for i, text in lines
    ])


def _assess(contents):
    # The stance must follow the source, whatever order the ranking produced.
    pairs = re.findall(r"^\[(C1E\d)\] (\S+)", contents, re.MULTILINE)
    return schemas.LLMAssessments(assessments=[{
        "claim_id": "C1", "factual_status": "supported", "event_date": "2019-07",
        "confidence": 0.95, "explanation": "Reuters reports a Delhi flood in July 2019.",
        "stances": [
            {"evidence_id": key, "stance": "SUPPORTS" if "reuters" in host else "NEUTRAL"}
            for key, host in pairs
        ],
    }])


@pytest.fixture
def hindi_video(client, gemini, searches, monkeypatch):
    """A completed analysis: old Hindi flood footage shared as breaking news."""
    monkeypatch.setattr(extraction, "extract_from_file", lambda path, hint: extraction.Extraction(
        segments=[
            extraction.Segment(0, 5, asr=HINDI, ocr="BREAKING NEWS", language="hi"),
            extraction.Segment(5, 12, asr="सब सुरक्षित रहें", language="hi"),
        ],
        title="ignored for uploads", language="hi", language_confidence=0.98, duration=12.0,
    ))
    gemini.answers[schemas.LLMTranslations] = _translate
    gemini.answers[schemas.LLMClaims] = schemas.LLMClaims(claims=[{
        "segment": 0, "modality": "COMBINED", "claim_original": HINDI,
        "claim_english": "Delhi is flooded right now.", "event_date": None,
        "time_sensitive": True, "presented_as_current": True,
        "search_query_english": "Delhi flood", "search_query_original": "दिल्ली बाढ़",
    }])
    gemini.answers[schemas.LLMAssessments] = _assess
    searches["hits"] = FLOOD_HITS
    response = client.post(
        "/api/videos/analyze", files={"file": ("flood clip.mp4", mp4_bytes(), "video/mp4")},
        data={"event_id": "delhi-2019"},
    )
    assert response.status_code == 202, response.text
    return response.json()["video_id"]
