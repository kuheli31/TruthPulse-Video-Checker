"""Grounded Q&A: answers only from retrieved shots and evidence, or abstains."""

import logging
import re
from dataclasses import dataclass

from sqlalchemy import select

from backend.database import session_scope
from backend.models import ChatMessage, ChatSession, Claim, Video, VideoShot
from backend.schemas import Citation, LLMChatAnswer
from backend.security import wrap_untrusted
from backend.services import gemini_client, rag_engine, search_connectors
from backend.services.extraction import parse_timestamp
from backend.services.rag_engine import mmss
from backend.services.vector_store import search_video_evidence

log = logging.getLogger(__name__)

MAX_SOURCES = 8
HISTORY_MESSAGES = 6
DEFAULT_ABSTENTION = (
    "I can't answer that from the retrieved evidence. No source or video segment I have "
    "supports an answer, so I would rather not guess."
)


class ChatNotFound(LookupError):
    pass


@dataclass(frozen=True)
class SourceRef:
    label: str
    url: str
    title: str | None
    domain: str
    published: str | None
    text: str

    def citation(self) -> Citation:
        return Citation(
            kind="source", label=self.label, url=self.url, title=self.title, domain=self.domain,
            published_date=self.published,
        )


# ---------- Post-generation guardrails ----------

URL_PATTERN = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+", re.IGNORECASE)
TIME_PATTERN = re.compile(
    r"\[\s*((?:\d{1,2}:)?\d{1,3}:\d{2})\s*(?:[-–—]|to)\s*((?:\d{1,2}:)?\d{1,3}:\d{2})\s*\]"
)


def enforce_grounding(
    answer: str, sources: list[SourceRef], shots: list[tuple[float, float]]
) -> tuple[str, list[Citation]]:
    """Keep only citations that exist: known [S#] labels, allow-listed URLs, real timestamps."""
    by_label = {s.label: s for s in sources}
    by_url = {s.url.rstrip("/"): s for s in sources}
    citations: dict[str, Citation] = {}

    def replace_url(match: re.Match) -> str:
        raw = match.group(0)
        url = raw.rstrip(".,;:!?")
        source = by_url.get(url.rstrip("/"))
        return (f"[{source.label}]" if source else "") + raw[len(url):]

    def replace_link(match: re.Match) -> str:
        source = by_url.get(match.group(2).strip().rstrip("/"))
        return f"{match.group(1)} [{source.label}]" if source else match.group(1)

    def replace_label_group(match: re.Match) -> str:
        kept = []
        for number in re.findall(r"\d+", match.group(0)):
            source = by_label.get(f"S{number}")
            if source:
                citations[source.label] = source.citation()
                kept.append(f"[{source.label}]")
        return "".join(kept)

    def replace_time(match: re.Match) -> str:
        start, end = parse_timestamp(match.group(1)), parse_timestamp(match.group(2))
        if start is None or end is None or end < start:
            return ""
        # Displayed times drop fractions, so allow one second of rounding.
        if not any(start <= s_end + 1 and end >= s_start - 1 for s_start, s_end in shots):
            return ""
        label = f"{mmss(start)}-{mmss(end)}"
        citations[label] = Citation(kind="timestamp", label=label, start_sec=start, end_sec=end)
        return f"[{label}]"

    text = re.sub(r"!?\[([^\]]*)\]\(([^)]*)\)", replace_link, answer)
    text = URL_PATTERN.sub(replace_url, text)
    text = re.sub(r"\[\s*S\d+(?:\s*[,;]\s*S?\d+)*\s*\]", replace_label_group, text)
    text = TIME_PATTERN.sub(replace_time, text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip(), list(citations.values())


# ---------- Context ----------

def _video_context(video_id: str, queries: list[str], vector: list[float] | None):
    with session_scope() as session:
        video = session.get(Video, video_id)
        if video is None:
            raise ChatNotFound("This video no longer exists.")
        shots = list(session.scalars(
            select(VideoShot).where(VideoShot.video_id == video_id).order_by(VideoShot.shot_index)
        ))
        claims = list(session.scalars(
            select(Claim).where(Claim.video_id == video_id).order_by(Claim.start_sec)
        ))
        chunks = search_video_evidence(session, video_id, queries, vector, MAX_SOURCES * 2)
        claim_text = {c.id: c.claim_text_english for c in claims}
        grouped: dict[str, list] = {}
        for chunk, _score in chunks:
            grouped.setdefault(chunk.source.url, []).append(chunk)
        sources = []
        for number, (url, items) in enumerate(list(grouped.items())[:MAX_SOURCES], 1):
            source = items[0].source
            text = "\n".join(
                f"{c.chunk_text}\n({c.stance} the claim: {claim_text.get(c.claim_id, '')})"
                for c in items[:2]
            )
            sources.append(SourceRef(
                f"S{number}", url, source.title, source.canonical_domain,
                source.published_date.isoformat() if source.published_date else None, text,
            ))
        findings = "\n".join(
            f"[{mmss(c.start_sec)}-{mmss(c.end_sec)}] {c.claim_text_english} => verdict "
            f"{c.verdict}, confidence {c.confidence:.2f}, event date "
            f"{c.event_date_extracted or 'unknown'}. {c.explanation or ''}"
            for c in claims
        )
    video_text = f"Title: {video.title}\n{rag_engine.transcript_block(shots)}"
    return [(s.start_sec, s.end_sec) for s in shots], sources, video_text, findings


def _search_context(question_en: str, question: str) -> list[SourceRef]:
    """General fact-check mode: live dual-query search, ranked and stored like claim evidence."""
    hits = search_connectors.dual_query_search(question_en, question)
    evidence = rag_engine.candidates_for([question_en, question], hits)
    if not evidence:
        return []
    vectors = gemini_client.embed_texts([f"{e.hit.title}\n{e.text}" for e in evidence])
    query = gemini_client.embed_texts([question_en], query=True) if vectors else None
    for index, item in enumerate(evidence):
        item.embedding = vectors[index] if vectors else None
    ranked = rag_engine.rank_evidence(
        [question_en, question], query[0] if query else None, evidence, MAX_SOURCES
    )
    with session_scope() as session:
        rag_engine.store_evidence(session, ranked, None)
    grouped: dict[str, list[rag_engine.Evidence]] = {}
    for item in ranked:
        grouped.setdefault(item.hit.url, []).append(item)
    return [
        SourceRef(
            f"S{number}", url, items[0].hit.title or None, items[0].hit.domain,
            items[0].hit.published.isoformat() if items[0].hit.published else None,
            "\n".join(i.text for i in items),
        )
        for number, (url, items) in enumerate(grouped.items(), 1)
    ]


# ---------- Conversation ----------

def _open_session(session_id: str | None, video_id: str | None):
    with session_scope() as session:
        if session_id:
            chat = session.get(ChatSession, session_id)
            if chat is None:
                raise ChatNotFound("This chat no longer exists.")
            if video_id and chat.video_id != video_id:
                raise ChatNotFound("This chat belongs to a different video.")
            rows = list(session.scalars(
                select(ChatMessage).where(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.created_at.desc()).limit(HISTORY_MESSAGES)
            ))
            return chat.id, chat.video_id, [(m.role, m.content) for m in reversed(rows)]
        if video_id:
            video = session.get(Video, video_id)
            if video is None:
                raise ChatNotFound("This video no longer exists.")
            if video.status != "completed":
                raise ValueError("Wait until the analysis is complete before asking questions.")
        return None, video_id, []


def ask(question: str, session_id: str | None, video_id: str | None) -> tuple[str, ChatMessage]:
    question = question.strip()
    session_id, video_id, history = _open_session(session_id, video_id)
    gemini_client.get_client()  # fail early, before searching, when no key is configured

    question_en = question
    if not gemini_client.looks_english(question):
        question_en = gemini_client.translate_to_english([question])[question].english
    queries = list(dict.fromkeys([question_en, question]))

    shots: list[tuple[float, float]] = []
    blocks = []
    if video_id:
        vectors = gemini_client.embed_texts([question_en], query=True)
        shots, sources, video_text, findings = _video_context(
            video_id, queries, vectors[0] if vectors else None
        )
        blocks.append(wrap_untrusted("untrusted_video_text", video_text))
        blocks.append("Fact-check results already produced by this application:\n"
                      + wrap_untrusted("untrusted_evidence", findings or "No claims found."))
    else:
        sources = _search_context(question_en, question)
    evidence = "\n\n".join(
        f"[{s.label}] {s.domain} | published: {s.published or 'unknown'}\n{s.title}\n{s.text}"
        for s in sources
    )
    blocks.append(wrap_untrusted("untrusted_evidence", evidence or "No sources were retrieved."))
    if history:
        transcript = "\n".join(f"{role}: {content[:600]}" for role, content in history)
        blocks.append("Earlier messages, for context only:\n"
                      + wrap_untrusted("untrusted_user_question", transcript))
    blocks.append("Question to answer:\n" + wrap_untrusted("untrusted_user_question", question))

    answer = gemini_client.generate_structured(
        contents="\n\n".join(blocks),
        schema=LLMChatAnswer,
        system=(
            "You answer questions about a fact-checked video or a news claim. Use only the "
            "material provided, never your own memory.\n"
            "- Write in the same language and script as the question.\n"
            "- Cite every factual sentence: [S1] for a source, [MM:SS-MM:SS] for a moment in the "
            "video, copied from the material. Never write out a URL.\n"
            "- The video itself is what is being checked, so it is not proof that a claim is true.\n"
            "- If the material is missing, conflicting or too thin, set abstained to true, say so "
            "in the answer, and list what is missing in missing_information.\n"
            "- Be brief: at most 150 words. Plain sentences, **bold** and '-' lists are allowed."
        ),
        operation="chat",
        fast=True,
    )
    content, citations = enforce_grounding(answer.answer, sources, shots)
    abstained = answer.abstained
    missing = enforce_grounding(answer.missing_information, sources, shots)[0]
    if not citations and not abstained:
        # An uncited answer cannot be checked, so it is withheld.
        abstained = True
        content = missing or DEFAULT_ABSTENTION
    elif abstained and missing and missing not in content:
        content = f"{content}\n\n{missing}".strip()
    content = content or DEFAULT_ABSTENTION

    with session_scope() as session:
        if session_id is None:
            chat = ChatSession(video_id=video_id)
            session.add(chat)
            session.flush()
            session_id = chat.id
        session.add(ChatMessage(session_id=session_id, role="user", content=question))
        session.flush()
        reply = ChatMessage(
            session_id=session_id, role="assistant", content=content, abstained=abstained,
            citations_json=[c.model_dump(exclude_none=True) for c in citations],
        )
        session.add(reply)
    return session_id, reply
