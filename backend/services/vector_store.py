"""Hybrid ranking: pgvector on Postgres, pure-Python cosine on SQLite, plus keyword overlap."""

import math
import re

from sqlalchemy import Float, select
from sqlalchemy.orm import Session

from backend.database import vector_backend_name
from backend.models import Claim, EvidenceChunk

STOPWORDS = frozenset(
    "the a an and or of to in on for with that this it is are was were be been by at as from has "
    "have had not but its their his her they he she you we i will would can could did do does "
    "what which who when where why how".split()
)
VECTOR_WEIGHT = 0.75


def cosine(a: list[float], b: list[float]) -> float:
    dot = norm_a = norm_b = 0.0
    for x, y in zip(a, b, strict=True):
        dot += x * y
        norm_a += x * x
        norm_b += y * y
    return dot / math.sqrt(norm_a * norm_b) if norm_a and norm_b else 0.0


def keywords(text: str) -> set[str]:
    """Unicode word set. Scripts written without spaces fall back to character pairs."""
    tokens: set[str] = set()
    # \w alone would split Indic words at their vowel signs, so split on separators instead.
    for word in re.split(r"[\s!-/:-@\[-`{-~\u2000-\u206f\u3000-\u303f\u0964\u0965]+", text.lower()):
        if not word:
            continue
        if re.search(r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff]", word):
            tokens.update(word[i:i + 2] for i in range(max(len(word) - 1, 1)))
        elif word not in STOPWORDS and (len(word) > 1 or word.isdigit()):
            tokens.add(word)
    return tokens


def lexical_score(queries: list[str], text: str) -> float:
    """Best share of query keywords found in the text, across the query variants."""
    words = keywords(text)
    best = 0.0
    for query in queries:
        wanted = keywords(query)
        if wanted:
            best = max(best, len(wanted & words) / len(wanted))
    return best


def hybrid_score(similarity: float | None, lexical: float) -> float:
    if similarity is None:
        return lexical
    return VECTOR_WEIGHT * max(similarity, 0.0) + (1 - VECTOR_WEIGHT) * lexical


def search_video_evidence(
    session: Session, video_id: str, queries: list[str],
    query_vector: list[float] | None, limit: int = 8,
) -> list[tuple[EvidenceChunk, float]]:
    """Best stored evidence for a question, limited to one video's claims."""
    base = (
        select(EvidenceChunk)
        .join(Claim, EvidenceChunk.claim_id == Claim.id)
        .where(Claim.video_id == video_id, EvidenceChunk.stance != "UNRELATED")
    )
    scored: list[tuple[EvidenceChunk, float]] = []
    if query_vector is not None and vector_backend_name() == "pgvector":
        distance = EvidenceChunk.embedding.op("<=>", return_type=Float)(query_vector)
        nearest = (
            base.add_columns(distance)
            .where(EvidenceChunk.embedding.is_not(None))
            .order_by(distance)
            .limit(limit * 4)
        )
        for chunk, dist in session.execute(nearest):
            scored.append(
                (chunk, hybrid_score(1 - dist, lexical_score(queries, chunk.chunk_text)))
            )
        rows = session.scalars(base.where(EvidenceChunk.embedding.is_(None)).limit(200))
    else:
        rows = session.scalars(base.limit(500))
    for chunk in rows:
        similarity = (
            cosine(query_vector, chunk.embedding)
            if query_vector is not None and chunk.embedding else None
        )
        scored.append((chunk, hybrid_score(similarity, lexical_score(queries, chunk.chunk_text))))
    scored.sort(key=lambda pair: pair[1], reverse=True)

    seen: set[tuple[str, str]] = set()
    unique = []
    for chunk, score in scored:
        key = (chunk.source_id, chunk.chunk_text)
        if key not in seen:
            seen.add(key)
            unique.append((chunk, score))
    return unique[:limit]
