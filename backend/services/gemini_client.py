"""All Gemini access: pacing, retries, model fallback, structured JSON, cache, embeddings.

The SDK is imported lazily so an idle server stays small in memory.
"""

import hashlib
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_random_exponential

from backend.config import get_settings
from backend.database import session_scope
from backend.models import EMBEDDING_DIM, ApiUsageLog, TranslationCache, utcnow
from backend.schemas import LLMTranslations
from backend.security import UNTRUSTED_NOTICE, wrap_untrusted

try:  # newer google-genai releases use this fork of httpx when it is installed
    import httpx2

    NETWORK_ERRORS: tuple[type[Exception], ...] = (httpx.TransportError, httpx2.TransportError)
    TIMEOUTS: tuple[type[Exception], ...] = (httpx.TimeoutException, httpx2.TimeoutException)
except ImportError:
    NETWORK_ERRORS = (httpx.TransportError,)
    TIMEOUTS = (httpx.TimeoutException,)

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)

RETRYABLE = {429, 500, 503, 504}


class GeminiError(RuntimeError):
    """Gemini could not produce a usable answer. The message is safe to show to users."""


class GeminiNotConfigured(GeminiError):
    pass


class GeminiParseError(GeminiError):
    """The model answered, but never with valid JSON for the requested schema."""


class TokenBucket:
    """Paces calls to a per-minute quota while allowing a burst of two."""

    def __init__(self, per_minute: int):
        self.rate = max(per_minute, 1) / 60
        self.capacity = float(min(2, max(per_minute, 1)))
        self.tokens = self.capacity
        self.updated = time.monotonic()
        self._lock = threading.Lock()

    def reserve(self) -> float:
        """Take one token and return how long the caller must wait before using it."""
        with self._lock:
            now = time.monotonic()
            self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
            self.updated = now
            self.tokens -= 1
            return 0.0 if self.tokens >= 0 else -self.tokens / self.rate

    def acquire(self) -> None:
        wait = self.reserve()
        if wait > 0:
            time.sleep(wait)


_buckets: dict[str, TokenBucket] = {}
_client = None
_lock = threading.Lock()


def _bucket(model: str) -> TokenBucket:
    """Google applies free-tier limits per model, so each model gets its own bucket."""
    with _lock:
        if model not in _buckets:
            _buckets[model] = TokenBucket(get_settings().gemini_max_rpm)
        return _buckets[model]


def get_client():
    global _client
    key = get_settings().gemini_api_key
    if not key:
        raise GeminiNotConfigured(
            "GEMINI_API_KEY is not set on the server. Add a free key from Google AI Studio."
        )
    with _lock:
        if _client is None:
            from google import genai
            from google.genai import types

            _client = genai.Client(api_key=key, http_options=types.HttpOptions(timeout=90_000))
        return _client


# One background thread, so a distant database never slows down an analysis.
_usage_writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="usage-log")


def flush_usage() -> None:
    """Wait until every usage row so far is written."""
    _usage_writer.submit(lambda: None).result()


def log_usage(
    provider: str, operation: str, model: str | None = None, *,
    cache_hit: bool = False, status_code: int | None = None, latency_ms: int | None = None,
) -> None:
    row = ApiUsageLog(
        provider=provider, model=model, operation=operation, cache_hit=cache_hit,
        status_code=status_code, latency_ms=latency_ms, created_at=utcnow(),
    )
    _usage_writer.submit(_write_usage, row)


def _write_usage(row: ApiUsageLog) -> None:
    try:
        with session_scope() as session:
            session.add(row)
    except Exception:
        log.warning("Could not write api_usage_logs row", exc_info=True)


def _status_of(exc: BaseException | None) -> int | None:
    code = getattr(exc, "code", None)
    return code if isinstance(code, int) else None


def _is_retryable(exc: BaseException) -> bool:
    # A timeout already cost 90 seconds: move on to the other model instead of waiting again.
    if isinstance(exc, TIMEOUTS):
        return False
    return isinstance(exc, NETWORK_ERRORS) or _status_of(exc) in RETRYABLE


def _call(model: str, operation: str, func, attempts: int = 4):
    """Run one SDK call with pacing, exponential backoff with jitter, and usage logging."""
    for attempt in Retrying(
        retry=retry_if_exception(_is_retryable),
        stop=stop_after_attempt(attempts),
        wait=wait_random_exponential(multiplier=2, max=30),
        reraise=True,
    ):
        with attempt:
            _bucket(model).acquire()
            started = time.monotonic()
            status = 200
            try:
                return func()
            except Exception as exc:
                status = _status_of(exc) or 0
                raise
            finally:
                log_usage(
                    "gemini", operation, model, status_code=status,
                    latency_ms=int((time.monotonic() - started) * 1000),
                )


def _friendly(exc: BaseException | None) -> str:
    status = _status_of(exc)
    if status == 429:
        return "The free Gemini quota is used up for now. Wait a minute and try again."
    if status in (401, 403):
        return "Gemini rejected the API key. Check GEMINI_API_KEY."
    if status == 400:
        if "api key" in str(exc).lower():
            return "Gemini rejected the API key. Check GEMINI_API_KEY."
        return "Gemini could not process this input. Try a shorter clip or a different format."
    return "Gemini is temporarily unavailable. Please try again shortly."


def generate_structured(
    *, contents, schema: type[T], system: str, operation: str, fast: bool = False
) -> T:
    """Ask for JSON matching `schema`, with one retry on invalid output.

    Falls back to the other configured model if the first is out of quota or unavailable.
    """
    client = get_client()
    from google.genai import types

    settings = get_settings()
    models = [settings.gemini_model, settings.gemini_fast_model]
    if fast:
        models.reverse()
    models = list(dict.fromkeys(models))
    # No temperature/top_p/top_k: Gemini 3 models deprecate sampling parameters.
    config = types.GenerateContentConfig(
        system_instruction=f"{system}\n\n{UNTRUSTED_NOTICE}",
        response_mime_type="application/json",
        response_schema=schema,
    )

    last_error: Exception | None = None
    for index, model in enumerate(models):
        has_fallback = index < len(models) - 1
        for _parse_attempt in range(2):
            try:
                response = _call(
                    model, operation,
                    lambda m=model: client.models.generate_content(
                        model=m, contents=contents, config=config
                    ),
                    attempts=2 if has_fallback else 4,
                )
            except Exception as exc:
                if _status_of(exc) is None and not isinstance(exc, NETWORK_ERRORS):
                    raise
                log.warning("Gemini %s failed on %s: status %s", operation, model, _status_of(exc))
                last_error = exc
                break
            try:
                return schema.model_validate_json(response.text or "")
            except ValidationError as exc:
                log.warning("Gemini %s returned invalid JSON on %s", operation, model)
                last_error = exc
        if isinstance(last_error, ValidationError):
            raise GeminiParseError("Gemini returned an answer in an unexpected format.")
        if _status_of(last_error) in (400, 401, 403):
            break
    raise GeminiError(_friendly(last_error)) from last_error


# ---------- Video files ----------

def upload_video(path: Path, mime_type: str):
    """Stream a file to the Files API (keeps it out of RAM) and wait until it is ready."""
    client = get_client()
    from google.genai import types

    try:
        uploaded = client.files.upload(
            file=str(path), config=types.UploadFileConfig(mime_type=mime_type)
        )
        deadline = time.monotonic() + 120
        while uploaded.state == types.FileState.PROCESSING:
            if time.monotonic() > deadline:
                delete_video(uploaded)
                raise GeminiError("Gemini took too long to prepare the video.")
            time.sleep(2)
            uploaded = client.files.get(name=uploaded.name)
    except GeminiError:
        raise
    except Exception as exc:
        raise GeminiError(_friendly(exc)) from exc
    if uploaded.state == types.FileState.FAILED:
        raise GeminiError("Gemini could not read this video file.")
    return uploaded


def delete_video(uploaded) -> None:
    try:
        get_client().files.delete(name=uploaded.name)
    except Exception:
        log.warning("Could not delete a temporary Gemini file; it expires within 48 hours")


# ---------- Translation with SHA-256 cache ----------

@dataclass(frozen=True)
class Translation:
    english: str
    source_lang: str | None


def translation_hash(text: str, target_lang: str = "en") -> str:
    return hashlib.sha256(f"{target_lang}\n{' '.join(text.split())}".encode()).hexdigest()


ENGLISH_HINTS = frozenset(
    "the is are was were be an and or of to in on for with that this it what which who when "
    "where why how did does do has have not from by at as "
    # Common words in questions about a result, such as "Show contradicting sources".
    "show source sources evidence claim claims video timestamp misleading false true".split()
)


def looks_english(text: str) -> bool:
    """Cheap check that avoids an API call for plainly English text."""
    words = re.findall(r"[^\W\d_]+", text.lower())
    if not words:
        return True
    if sum(c.isalpha() and not c.isascii() for c in text) > 0.1 * len(text):
        return False
    return sum(word in ENGLISH_HINTS for word in words) / len(words) >= 0.2


def _batches(texts: list[str], max_items: int = 40, max_chars: int = 8000):
    batch: list[str] = []
    size = 0
    for text in texts:
        if batch and (len(batch) >= max_items or size + len(text) > max_chars):
            yield batch
            batch, size = [], 0
        batch.append(text)
        size += len(text)
    if batch:
        yield batch


def translate_to_english(texts: list[str]) -> dict[str, Translation]:
    """Translate many texts in as few calls as possible, checking the cache first."""
    unique = [t for t in dict.fromkeys(texts) if t and t.strip()]
    if not unique:
        return {}
    hashes = {text: translation_hash(text) for text in unique}
    results: dict[str, Translation] = {}
    with session_scope() as session:
        rows = session.query(TranslationCache).filter(
            TranslationCache.text_hash.in_(set(hashes.values()))
        )
        cached = {r.text_hash: Translation(r.translated_text, r.source_lang) for r in rows}
    for text in unique:
        if hashes[text] in cached:
            results[text] = cached[hashes[text]]
    if results:
        log_usage("translation_cache", "translate", cache_hit=True, status_code=200)

    for batch in _batches([t for t in unique if t not in results]):
        numbered = "\n".join(f"[{i}] {' '.join(t.split())}" for i, t in enumerate(batch))
        answer = generate_structured(
            contents=(
                "Translate every numbered line into natural, faithful English. Keep names, numbers "
                "and dates exactly. Handle code-mixed text such as Hinglish or Banglish. Return one "
                "item per line with the same id.\n"
                + wrap_untrusted("untrusted_video_text", numbered)
            ),
            schema=LLMTranslations,
            system="You are a precise professional translator.",
            operation="translate",
            fast=True,
        )
        by_id = {item.id: item for item in answer.items}
        if any(i not in by_id or not by_id[i].english.strip() for i in range(len(batch))):
            raise GeminiError("The translation step returned an incomplete answer.")
        with session_scope() as session:
            for i, text in enumerate(batch):
                english = by_id[i].english.strip()
                lang = by_id[i].source_language.strip()[:35] or None
                results[text] = Translation(english, lang)
                session.merge(TranslationCache(
                    text_hash=hashes[text], source_lang=lang, target_lang="en", source_text=text,
                    translated_text=english, model_used=get_settings().gemini_fast_model,
                ))
    return results


# ---------- Embeddings ----------

def embed_texts(texts: list[str], *, query: bool = False) -> list[list[float]] | None:
    """768-dim embeddings, or None if unavailable (ranking then uses keywords only)."""
    if not texts:
        return []
    model = get_settings().gemini_embedding_model
    vectors: list[list[float]] = []
    try:
        client = get_client()
        from google.genai import types

        config = types.EmbedContentConfig(
            task_type="RETRIEVAL_QUERY" if query else "RETRIEVAL_DOCUMENT",
            output_dimensionality=EMBEDDING_DIM,
        )
        for start in range(0, len(texts), 100):
            batch = [t[:6000] for t in texts[start:start + 100]]
            response = _call(
                model, "embed",
                lambda b=batch: client.models.embed_content(model=model, contents=b, config=config),
                attempts=3,
            )
            vectors.extend(list(e.values) for e in response.embeddings)
    except Exception as exc:
        log.warning("Embeddings unavailable, using keyword ranking: %s", type(exc).__name__)
        return None
    if len(vectors) != len(texts) or any(len(v) != EMBEDDING_DIM for v in vectors):
        log.warning("Embedding response had an unexpected shape; using keyword ranking")
        return None
    return vectors
