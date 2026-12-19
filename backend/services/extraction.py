"""Turn a video into timestamped text segments without any local ML model.

cloud_light: YouTube captions first, otherwise Gemini multimodal understanding.
worker_queue: the Colab worker posts the same `Extraction` structure back over HTTP.
"""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

from backend.config import get_settings
from backend.schemas import LLMExtraction
from backend.security import (
    ALLOWED_TYPES, GEMINI_MIME, download_public_file, looks_like_video, probe_duration,
)
from backend.services import gemini_client

log = logging.getLogger(__name__)

SEGMENT_SECONDS = 8.0
LOGIN_WALLED = (
    "tiktok.com", "instagram.com", "facebook.com", "fb.watch", "x.com", "twitter.com",
    "snapchat.com", "threads.net", "threads.com", "linkedin.com",
)
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}


class ExtractionError(RuntimeError):
    """The video could not be read. The message is safe to show to users."""


@dataclass
class Segment:
    start: float
    end: float
    asr: str = ""
    ocr: str = ""
    language: str | None = None
    keyframe_url: str | None = None


@dataclass
class Extraction:
    segments: list[Segment] = field(default_factory=list)
    title: str | None = None
    language: str | None = None
    language_confidence: float | None = None
    duration: float | None = None


# ---------- URL handling ----------

def youtube_id(url: str) -> str | None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    candidate = None
    if host == "youtu.be":
        candidate = parts.path.strip("/").split("/")[0]
    elif host in YOUTUBE_HOSTS:
        match = re.match(r"^/(?:shorts|embed|live|v)/([^/]+)", parts.path)
        candidate = match.group(1) if match else parse_qs(parts.query).get("v", [""])[0]
    return candidate if candidate and re.fullmatch(r"[\w-]{11}", candidate) else None


def unsupported_url_reason(url: str) -> str | None:
    """Explain up front when a link cannot be analysed, instead of failing later."""
    if youtube_id(url):
        return None
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in YOUTUBE_HOSTS or host == "youtu.be":
        return "This YouTube link does not point to a single video."
    if any(host == h or host.endswith("." + h) for h in LOGIN_WALLED):
        return (
            "This platform does not allow direct access to its videos. "
            "Save the clip and upload the file instead."
        )
    if Path(parts.path).suffix.lower() not in ALLOWED_TYPES:
        return "Use a YouTube link or a direct link to an MP4, MOV, WebM, M4V or 3GP file."
    return None


# ---------- YouTube captions ----------

def _pick_transcript(tracks):
    """Prefer human captions in the spoken language, then automatic ones, then any track."""
    tracks = list(tracks)
    manual = [t for t in tracks if not t.is_generated]
    generated = [t for t in tracks if t.is_generated]
    if generated:
        spoken = generated[0].language_code.split("-")[0]
        for track in manual:
            if track.language_code.split("-")[0] == spoken:
                return track
        return generated[0]
    return manual[0] if manual else None


def merge_captions(snippets, language: str | None, max_seconds: float) -> list[Segment]:
    """Join short caption lines into segments of about eight seconds."""
    segments: list[Segment] = []
    for text, start, duration in snippets:
        # Drop sound cues such as [Music], but keep sung words written between note signs.
        text = " ".join(re.sub(r"[♪♫]", " ", text).split())
        if not text or re.fullmatch(r"\[[^\]]*\]|\([^)]*\)", text):
            continue
        if start >= max_seconds:
            break
        end = min(start + duration, max_seconds)
        if segments and end - segments[-1].start <= SEGMENT_SECONDS:
            segments[-1].asr += " " + text
            segments[-1].end = max(segments[-1].end, end)
        else:
            if segments:  # automatic captions overlap each other
                segments[-1].end = min(segments[-1].end, start)
            segments.append(Segment(start, end, asr=text, language=language))
    return segments


def fetch_youtube_captions(video_id: str) -> Extraction | None:
    """Captions if YouTube shares them with this server, else None."""
    from youtube_transcript_api import YouTubeTranscriptApi

    limit = get_settings().max_video_seconds
    try:
        track = _pick_transcript(YouTubeTranscriptApi().list(video_id))
        if track is None:
            return None
        fetched = list(track.fetch())
    except Exception as exc:
        # Cloud hosts are often blocked by YouTube; Gemini handles the video in that case.
        log.info("No YouTube captions (%s)", type(exc).__name__)
        return None
    language = track.language_code.split("-")[0]
    segments = merge_captions([(s.text, s.start, s.duration) for s in fetched], language, limit)
    if not segments:
        return None
    last = fetched[-1]
    return Extraction(
        segments=segments, language=language,
        language_confidence=0.9 if track.is_generated else 1.0,
        duration=min(last.start + last.duration, limit),
    )


def youtube_title(video_id: str) -> str | None:
    try:
        response = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"},
            timeout=5,
        )
        return response.json().get("title") if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


# ---------- Gemini multimodal ----------

PROMPT = """Transcribe this short video for a fact-checking team.
Split it into segments of roughly 5 to 10 seconds that follow the cuts and sentences.
- start, end: MM:SS timestamps inside the video.
- spoken_text: exactly what is said, in the original language and its usual script. Keep
  code-mixed speech (Hinglish, Banglish and similar) as spoken. Never translate.
- on_screen_text: captions, headlines, dates and labels exactly as shown, in the original
  language. Ignore app buttons and watermarks. Leave out text that only repeats the speech.
- visual_note: one short English note, only if the picture itself states something checkable.
- language: ISO 639-1 code. For code-mixed segments use the non-English language.
Use empty strings where nothing applies. Never guess words you cannot hear or read."""


def parse_timestamp(value: str) -> float | None:
    """'1:05', '00:01:05' or '65.5s' -> seconds."""
    text = value.strip().strip("[]").removesuffix("s")
    try:
        parts = [float(p) for p in text.split(":")]
    except ValueError:
        return None
    if not 1 <= len(parts) <= 3 or any(p < 0 for p in parts):
        return None
    total = 0.0
    for part in parts:
        total = total * 60 + part
    return total


def language_code(value: str | None) -> str | None:
    match = re.match(r"^[a-z]{2,3}(?=$|[-_])", (value or "").strip().lower())
    return match.group(0) if match else None


def segments_from_llm(answer: LLMExtraction, duration: float) -> list[Segment]:
    segments: list[Segment] = []
    for item in answer.segments:
        start, end = parse_timestamp(item.start), parse_timestamp(item.end)
        speech, screen = item.spoken_text.strip(), item.on_screen_text.strip()
        if not speech and not screen and item.visual_note.strip():
            screen = f"[Visual] {item.visual_note.strip()}"
        if start is None or start > duration or not (speech or screen):
            continue
        end = min(max(end or start, start + 1), duration) if duration > start else start
        segments.append(Segment(
            start, end, asr=speech, ocr=screen,
            language=language_code(item.language) or language_code(answer.detected_language),
        ))
    segments.sort(key=lambda s: s.start)
    return segments


def _understand(video_part, duration: float, hint: str) -> Extraction:
    prompt = PROMPT
    if hint != "auto" and language_code(hint):
        prompt += f"\nThe uploader says the main language is '{language_code(hint)}'."
    answer = gemini_client.generate_structured(
        contents=[video_part, prompt], schema=LLMExtraction,
        system="You transcribe speech and on-screen text verbatim in any language.",
        operation="extract_video", fast=True,
    )
    return Extraction(
        segments=segments_from_llm(answer, duration), title=answer.title.strip() or None,
        language=language_code(answer.detected_language),
        language_confidence=min(max(answer.language_confidence, 0.0), 1.0), duration=duration,
    )


def check_video_file(path: Path) -> float | None:
    """Validate the real content of a stored file and return its duration if readable."""
    if not looks_like_video(path):
        raise ExtractionError("The file content is not a supported video.")
    duration = probe_duration(path)
    limit = get_settings().max_video_seconds
    if duration is not None and duration > limit + 1:
        raise ExtractionError(f"The video is {duration:.0f} s long. The limit is {limit} s.")
    return duration


def extract_from_file(path: Path, hint: str) -> Extraction:
    from google.genai import types

    duration = check_video_file(path) or float(get_settings().max_video_seconds)
    mime = GEMINI_MIME[path.suffix.lower()]
    uploaded = gemini_client.upload_video(path, mime)
    try:
        return _understand(
            types.Part.from_uri(file_uri=uploaded.uri, mime_type=mime), duration, hint
        )
    finally:
        gemini_client.delete_video(uploaded)


def extract_from_url(url: str, job_id: str, hint: str) -> Extraction:
    settings = get_settings()
    video_id = youtube_id(url)
    if video_id:
        extraction = fetch_youtube_captions(video_id)
        if extraction is None:
            from google.genai import types

            part = types.Part(
                file_data=types.FileData(file_uri=f"https://www.youtube.com/watch?v={video_id}"),
                video_metadata=types.VideoMetadata(end_offset=f"{settings.max_video_seconds}s"),
            )
            extraction = _understand(part, float(settings.max_video_seconds), hint)
            if extraction.segments:
                extraction.duration = extraction.segments[-1].end
        extraction.title = youtube_title(video_id) or extraction.title
        return extraction

    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(urlsplit(url).path).suffix.lower()
    path = settings.upload_dir / f"{job_id}{suffix}"
    try:
        content_type = download_public_file(url, path, settings.max_upload_bytes)
        if content_type and not content_type.startswith(("video/", "application/octet-stream")):
            raise ExtractionError("This link does not return a video file.")
        return extract_from_file(path, hint)
    except httpx.HTTPError as exc:
        raise ExtractionError("The video could not be downloaded from this link.") from exc
    except ValueError as exc:  # includes UnsafeURLError; these messages are written for users
        raise ExtractionError(str(exc)) from exc
    finally:
        path.unlink(missing_ok=True)
