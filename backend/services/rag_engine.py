"""Claim extraction, dual-query retrieval, temporal verification and 5-class verdicts.

The language model judges what the evidence says. Plain Python (`decide_verdict`) applies the
date rules and confidence limits, so every verdict can be explained and unit-tested.
"""

import difflib
import logging
import re
from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.models import Claim, EvidenceChunk, EvidenceSource, VideoShot, utcnow
from backend.schemas import LLMAssessments, LLMClaimAssessment, LLMClaims
from backend.security import wrap_untrusted
from backend.services import gemini_client
from backend.services.search_connectors import SOCIAL_TRUST, SearchHit, trust_score
from backend.services.vector_store import cosine, hybrid_score, lexical_score

log = logging.getLogger(__name__)

CHUNK_CHARS = 900
CANDIDATES_PER_CLAIM = 12
EVIDENCE_PER_CLAIM = 6
CLAIMS_PER_VERDICT_CALL = 3
# Without dates for the event itself, sources older than this suggest recycled news.
STALE_SOURCE_DAYS = 180


# ---------- Dates ----------

def parse_partial_date(value: str | None) -> tuple[date, date] | None:
    """'2021', '2021-07' or '2021-07-04' -> (first possible day, last possible day)."""
    match = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", (value or "").strip())
    if not match:
        return None
    year, month, day = (int(g) if g else None for g in match.groups())
    try:
        if month is None:
            return date(year, 1, 1), date(year, 12, 31)
        if day is None:
            return date(year, month, 1), date(year, month, monthrange(year, month)[1])
        return date(year, month, day), date(year, month, day)
    except ValueError:
        return None


# ---------- Claim extraction ----------

@dataclass
class Evidence:
    hit: SearchHit
    text: str
    chunk_index: int = 0
    embedding: list[float] | None = None
    score: float = 0.0
    stance: str = "NEUTRAL"
    key: str = ""

    @property
    def trust(self) -> float:
        return trust_score(self.hit.domain)


@dataclass
class ClaimDraft:
    shot: VideoShot
    modality: str
    original: str
    english: str
    event_date: str | None
    time_sensitive: bool
    presented_as_current: bool
    query_en: str
    query_original: str
    claim_id: str = ""
    evidence: list[Evidence] = field(default_factory=list)


def mmss(seconds: float) -> str:
    total = max(int(seconds), 0)
    return f"{total // 60:02d}:{total % 60:02d}"


def transcript_block(shots: list[VideoShot], max_chars: int = 14_000) -> str:
    lines = []
    for number, shot in enumerate(shots):
        parts = [f"[{number}] {mmss(shot.start_sec)}-{mmss(shot.end_sec)} lang={shot.detected_lang}"]
        for label, original, english in (
            ("SPEECH", shot.asr_text_original, shot.asr_text_english),
            ("ON-SCREEN", shot.ocr_text_original, shot.ocr_text_english),
        ):
            if original:
                parts.append(f"  {label}: {original}")
                if english and english != original:
                    parts.append(f"  {label} (English): {english}")
        lines.append("\n".join(parts))
    return "\n".join(lines)[:max_chars]


def _verbatim(candidate: str, shot: VideoShot) -> str:
    """Keep the model's quote only if it really is in the shot; otherwise use the shot text."""
    sources = [t for t in (shot.asr_text_original, shot.ocr_text_original) if t]
    wanted = " ".join(candidate.lower().split())
    if not sources:
        return candidate.strip()
    if wanted and any(wanted in " ".join(s.lower().split()) for s in sources):
        return candidate.strip()
    return max(sources, key=lambda s: difflib.SequenceMatcher(None, wanted, s.lower()).ratio())


def extract_claims(shots: list[VideoShot], posted: date | None) -> list[ClaimDraft]:
    limit = get_settings().max_claims_per_video
    answer = gemini_client.generate_structured(
        contents=(
            f"Today is {utcnow().date()}. The video was posted on {posted or 'an unknown date'}.\n"
            f"List up to {limit} of the most important factual claims in this short video that can "
            "be checked against public sources. Skip opinions, jokes, greetings and adverts. Merge "
            "repeats. Return an empty list if there is nothing to check.\n"
            "- segment: the number in square brackets.\n"
            "- modality: ASR for speech, OCR for on-screen text, COMBINED if both state it, VISUAL "
            "if only shown.\n"
            "- claim_english must make sense on its own: resolve pronouns and names.\n"
            "- presented_as_current: true when the video frames the event as new, breaking, today "
            "or ongoing.\n"
            "- search queries: short keyword queries that do not assume the claim is true or "
            "false.\n"
            + wrap_untrusted("untrusted_video_text", transcript_block(shots))
        ),
        schema=LLMClaims,
        system="You extract checkable factual claims from video transcripts for fact-checkers.",
        operation="extract_claims",
        fast=True,
    )
    drafts = []
    for item in answer.claims[:limit]:
        if not 0 <= item.segment < len(shots) or not item.claim_english.strip():
            continue
        shot = shots[item.segment]
        drafts.append(ClaimDraft(
            shot=shot, modality=item.modality, original=_verbatim(item.claim_original, shot),
            english=item.claim_english.strip(), event_date=item.event_date,
            time_sensitive=item.time_sensitive, presented_as_current=item.presented_as_current,
            query_en=item.search_query_english.strip() or item.claim_english.strip(),
            query_original=item.search_query_original.strip(),
        ))
    return drafts


# ---------- Retrieval and ranking ----------

def chunk_text(text: str, size: int = CHUNK_CHARS) -> list[str]:
    chunks: list[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?])\s+|(?<=[।。！？])\s*", text):
        while len(sentence) > size:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(sentence[:size])
            sentence = sentence[size:]
        if current and len(current) + len(sentence) + 1 > size:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


def candidates_for(queries: list[str], hits: list[SearchHit]) -> list[Evidence]:
    """Split hits into chunks and keep the best by keyword match, so embedding stays cheap."""
    found = [
        Evidence(hit=hit, text=text, chunk_index=index)
        for hit in hits
        for index, text in enumerate(chunk_text(hit.text or hit.title)[:3])
    ]
    found.sort(
        key=lambda e: lexical_score(queries, f"{e.hit.title} {e.text}") + 0.3 * e.trust,
        reverse=True,
    )
    return found[:CANDIDATES_PER_CLAIM]


def rank_evidence(
    queries: list[str], query_vector: list[float] | None, evidence: list[Evidence],
    limit: int = EVIDENCE_PER_CLAIM,
) -> list[Evidence]:
    for item in evidence:
        similarity = (
            cosine(query_vector, item.embedding) if query_vector and item.embedding else None
        )
        relevance = hybrid_score(similarity, lexical_score(queries, f"{item.hit.title} {item.text}"))
        item.score = round(min(0.9 * relevance + 0.1 * item.trust, 1.0), 4)
    kept: list[Evidence] = []
    per_url: dict[str, int] = {}
    for item in sorted(evidence, key=lambda e: e.score, reverse=True):
        if per_url.get(item.hit.url, 0) < 2:
            per_url[item.hit.url] = per_url.get(item.hit.url, 0) + 1
            kept.append(item)
    return kept[:limit]


def rank_for_claims(drafts: list[ClaimDraft]) -> None:
    """Embed all claims and candidates together, then keep the best evidence per claim."""
    texts = [f"{e.hit.title}\n{e.text}" for d in drafts for e in d.evidence]
    vectors = gemini_client.embed_texts(texts) if texts else None
    claim_vectors = (
        gemini_client.embed_texts([d.english for d in drafts], query=True) if vectors else None
    )
    position = 0
    for index, draft in enumerate(drafts):
        for item in draft.evidence:
            item.embedding = vectors[position] if vectors else None
            position += 1
        draft.evidence = rank_evidence(
            [draft.english, draft.original],
            claim_vectors[index] if claim_vectors else None, draft.evidence,
        )


def upsert_source(session: Session, hit: SearchHit) -> EvidenceSource:
    lookup = select(EvidenceSource).where(EvidenceSource.url == hit.url)
    source = session.scalar(lookup)
    if source is not None:
        source.fetched_at = utcnow()
        source.published_date = source.published_date or hit.published
        source.content_hash = hit.content_hash
        return source
    source = EvidenceSource(
        url=hit.url, canonical_domain=hit.domain[:255], title=hit.title or None,
        source_type=hit.source_type, language=hit.language, published_date=hit.published,
        content_hash=hit.content_hash, trust_score=trust_score(hit.domain),
    )
    try:
        with session.begin_nested():
            session.add(source)
    except IntegrityError:  # another request stored the same URL first
        source = session.scalar(lookup)
    return source


def store_evidence(session: Session, evidence: list[Evidence], claim_id: str | None) -> None:
    for item in evidence:
        source = upsert_source(session, item.hit)
        session.add(EvidenceChunk(
            source_id=source.id, claim_id=claim_id, chunk_index=item.chunk_index,
            chunk_text=item.text, language=item.hit.language, embedding=item.embedding,
            stance=item.stance, relevance_score=item.score,
        ))


# ---------- Verdicts ----------

def evidence_block(evidence: list[Evidence]) -> str:
    return "\n".join(
        f"[{e.key}] {e.hit.domain} | published: {e.hit.published or 'unknown'} | "
        f"type: {'social post' if e.trust <= SOCIAL_TRUST else 'web'}\n"
        f"Title: {e.hit.title}\n{e.text}"
        for e in evidence
    )


def _label(value: str) -> str:
    return value.strip().strip("[]").upper()


def assess_claims(drafts: list[ClaimDraft], posted: date | None) -> dict[str, LLMClaimAssessment]:
    """Judge claims a few per call to respect the free quota, with the calls side by side."""
    with_evidence = [d for d in drafts if d.evidence]
    batches = [
        with_evidence[i:i + CLAIMS_PER_VERDICT_CALL]
        for i in range(0, len(with_evidence), CLAIMS_PER_VERDICT_CALL)
    ]
    results: dict[str, LLMClaimAssessment] = {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for part in pool.map(lambda batch: _assess_batch(batch, posted), batches):
            results.update(part)
    return results


def _assess_batch(batch: list[ClaimDraft], posted: date | None) -> dict[str, LLMClaimAssessment]:
    results: dict[str, LLMClaimAssessment] = {}
    sections = []
    for number, draft in enumerate(batch, 1):
        for position, item in enumerate(draft.evidence, 1):
            item.key = f"C{number}E{position}"
        claim = (
            f"English: {draft.english}\nOriginal: {draft.original}\n"
            f"Date mentioned in the video: {draft.event_date or 'none'}"
        )
        sections.append("\n".join([
            f"### Claim C{number}",
            wrap_untrusted("untrusted_video_text", claim),
            wrap_untrusted("untrusted_evidence", evidence_block(draft.evidence)),
        ]))
    try:
        answer = gemini_client.generate_structured(
            contents=(
                f"Today is {utcnow().date()}. The video was posted on "
                f"{posted or 'an unknown date'}.\n"
                "Assess every claim using only its own evidence, not your own memory.\n"
                "- factual_status: supported, refuted, distorted (real facts with missing or "
                "misleading context), or insufficient. Choose insufficient when the evidence "
                "does not address the claim directly or conflicts without resolution.\n"
                "- event_date: when the event took place according to the evidence, not when "
                "the article was published. Use null if it is not stated.\n"
                "- Do not judge whether an event is old news; the date check happens later.\n"
                "- stances: one entry for every evidence id.\n"
                "- explanation: two or three plain English sentences naming the publications "
                "relied on. Do not mention evidence ids.\n\n" + "\n\n".join(sections)
            ),
            schema=LLMAssessments,
            system="You are a cautious, neutral fact-checker who relies only on given evidence.",
            operation="assess_claims",
        )
    except gemini_client.GeminiParseError:
        log.warning("Assessment JSON was invalid twice; claims stay UNVERIFIED")
        return results
    by_label = {_label(a.claim_id): a for a in answer.assessments}
    for number, draft in enumerate(batch, 1):
        assessment = by_label.get(f"C{number}")
        if assessment is None:
            continue
        stances = {_label(s.evidence_id): s.stance for s in assessment.stances}
        for item in draft.evidence:
            item.stance = stances.get(item.key, "NEUTRAL")
        results[draft.claim_id] = assessment
    return results


@dataclass(frozen=True)
class Decision:
    verdict: str
    confidence: float
    explanation: str
    event_date: date | None


def decide_verdict(
    *, status: str, llm_confidence: float, explanation: str,
    stated_date: str | None, evidence_date: str | None,
    time_sensitive: bool, presented_as_current: bool,
    evidence: list[Evidence], today: date | None = None,
) -> Decision:
    """Turn a factual assessment into one of the five verdicts using explicit date rules."""
    today = today or utcnow().date()
    window = get_settings().recent_window_days
    # Dates found in evidence outrank dates claimed by the video.
    dated_by = next((d for d in (evidence_date, stated_date) if parse_partial_date(d)), None)
    period = parse_partial_date(dated_by)
    event_date = period[0] if period else None

    def unverified(reason: str) -> Decision:
        return Decision("UNVERIFIED", 0.0, f"{explanation} {reason}".strip(), event_date)

    wanted = {
        "supported": {"SUPPORTS"}, "refuted": {"CONTRADICTS"},
        "distorted": {"SUPPORTS", "CONTRADICTS"},
    }.get(status)
    if wanted is None:
        return unverified("The evidence found is not enough to confirm or reject this claim.")
    relevant = [e for e in evidence if e.stance in wanted]
    if not relevant:
        return unverified("No retrieved source directly backs a verdict.")
    if all(e.trust <= SOCIAL_TRUST for e in relevant):
        return unverified("Only social media posts address this claim, which is not enough.")

    # More independent and more trusted sources allow more confidence.
    domains = {e.hit.domain for e in relevant if e.trust > SOCIAL_TRUST}
    best_trust = max(e.trust for e in relevant)
    ceiling = min(0.45 + 0.35 * best_trust + 0.08 * (len(domains) - 1), 0.97)
    opposing = {"supported": "CONTRADICTS", "refuted": "SUPPORTS"}.get(status)
    if any(e.stance == opposing and e.trust > SOCIAL_TRUST for e in evidence):
        ceiling = min(ceiling, 0.6)
    confidence = min(max(llm_confidence, 0.0), ceiling)

    def verdict(label: str, note: str = "", cap: float = 1.0) -> Decision:
        return Decision(
            label, round(min(confidence, cap), 2), f"{explanation} {note}".strip(), event_date
        )

    if status == "refuted":
        return verdict("FALSE")
    if status == "distorted":
        return verdict("MISLEADING/OUTDATED")
    if not time_sensitive:
        return verdict("TRUE-CURRENT")

    if period:
        # Use the latest possible day, so a vague date is not called old too early.
        age_days = (today - min(period[1], today)).days
        if age_days <= window:
            return verdict("TRUE-CURRENT")
        if presented_as_current:
            return verdict(
                "MISLEADING/OUTDATED",
                f"The event dates from {dated_by}, but the video presents it as current.",
            )
        return verdict("TRUE-HISTORICAL", f"The event dates from {dated_by}.")

    published = [e.hit.published for e in relevant if e.hit.published]
    if presented_as_current and published and (today - max(published)).days > STALE_SOURCE_DAYS:
        return verdict(
            "MISLEADING/OUTDATED",
            f"The newest supporting source is from {max(published)}, but the video presents this "
            "as current.", cap=0.6,
        )
    return verdict(
        "TRUE-CURRENT", "No exact event date was found, so its timing is less certain.", cap=0.6
    )


def apply_decision(claim: Claim, draft: ClaimDraft, assessment: LLMClaimAssessment | None) -> None:
    if assessment is None:
        stated = parse_partial_date(draft.event_date)
        claim.event_date_extracted = stated[0] if stated else None
        claim.verdict, claim.confidence = "UNVERIFIED", 0.0
        claim.explanation = (
            "The evidence could not be assessed reliably, so no verdict was given."
            if draft.evidence else "No relevant evidence was found for this claim."
        )
        return
    decision = decide_verdict(
        status=assessment.factual_status, llm_confidence=assessment.confidence,
        explanation=assessment.explanation.strip(), stated_date=draft.event_date,
        evidence_date=assessment.event_date, time_sensitive=draft.time_sensitive,
        presented_as_current=draft.presented_as_current, evidence=draft.evidence,
    )
    claim.verdict, claim.confidence = decision.verdict, decision.confidence
    claim.explanation, claim.event_date_extracted = decision.explanation, decision.event_date


VERDICT_WORDS = {
    "FALSE": "false", "MISLEADING/OUTDATED": "misleading or outdated",
    "TRUE-CURRENT": "true and current", "TRUE-HISTORICAL": "true but historical",
    "UNVERIFIED": "unverified",
}


def summarise(verdicts: list[str]) -> tuple[str, str]:
    """Overall verdict: the most serious problem wins; mostly unchecked stays UNVERIFIED."""
    if not verdicts:
        return "UNVERIFIED", "No checkable factual claims were found in this video."
    counts = {v: verdicts.count(v) for v in VERDICT_WORDS if v in verdicts}
    if "FALSE" in counts:
        overall = "FALSE"
    elif "MISLEADING/OUTDATED" in counts:
        overall = "MISLEADING/OUTDATED"
    elif counts.get("UNVERIFIED", 0) * 2 >= len(verdicts):
        overall = "UNVERIFIED"
    else:
        overall = max(("TRUE-CURRENT", "TRUE-HISTORICAL"), key=lambda v: counts.get(v, 0))
    noun = "claim" if len(verdicts) == 1 else "claims"
    details = ", ".join(f"{count} {VERDICT_WORDS[v]}" for v, count in counts.items())
    return overall, f"Checked {len(verdicts)} {noun}: {details}."
