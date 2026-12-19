"""Try every RAG stage once with your real .env settings.

Run from the project folder:  python scripts/check_rag.py
Uses about five free Gemini requests. Nothing is faked.
"""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from backend.config import get_settings
from backend.database import init_db, session_scope, vector_backend_name
from backend.models import ChatSession, VideoShot
from backend.services import chatbot, gemini_client, rag_engine, search_connectors

CLAIM_ORIGINAL = "La tour Eiffel se trouve à Berlin."


def step(number: int, name: str, detail: str) -> None:
    print(f"[OK] {number}. {name}: {detail}")


def main() -> None:
    logging.disable(logging.INFO)
    if not get_settings().gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is empty. Open .env, paste your key and save the file.")

    init_db()
    step(1, "Database", f"tables ready, vector search uses {vector_backend_name()}")

    english = gemini_client.translate_to_english([CLAIM_ORIGINAL])[CLAIM_ORIGINAL].english
    step(2, "Translation", f"{CLAIM_ORIGINAL} -> {english}")

    hits = search_connectors.dual_query_search("Eiffel Tower location", "où se trouve la tour Eiffel")
    if not hits:
        raise RuntimeError("No search results. Check the internet connection or add TAVILY_API_KEY.")
    step(3, "Dual-query search", f"{len(hits)} results from {len({h.domain for h in hits})} sites")

    draft = rag_engine.ClaimDraft(
        shot=VideoShot(), modality="ASR", original=CLAIM_ORIGINAL, english=english,
        event_date=None, time_sensitive=False, presented_as_current=False,
        query_en="", query_original="", claim_id="check",
    )
    draft.evidence = rag_engine.candidates_for([english, CLAIM_ORIGINAL], hits)
    rag_engine.rank_for_claims([draft])
    if draft.evidence[0].embedding is None:
        raise RuntimeError("Embeddings failed. Check GEMINI_EMBEDDING_MODEL and your quota.")
    step(4, "Embeddings and ranking", f"best passage is from {draft.evidence[0].hit.domain}")

    assessment = rag_engine.assess_claims([draft], None).get("check")
    if assessment is None:
        raise RuntimeError("Gemini did not return a usable assessment. Run the check again.")
    decision = rag_engine.decide_verdict(
        status=assessment.factual_status, llm_confidence=assessment.confidence,
        explanation=assessment.explanation, stated_date=None, evidence_date=assessment.event_date,
        time_sensitive=False, presented_as_current=False, evidence=draft.evidence,
    )
    step(5, "Verdict", f"{decision.verdict} ({decision.confidence:.0%}); FALSE is expected")

    session_id, reply = chatbot.ask("In which city is the Eiffel Tower?", None, None)
    with session_scope() as session:
        session.delete(session.get(ChatSession, session_id))
    sources = [c["url"] for c in reply.citations_json if c["kind"] == "source"]
    step(6, "Grounded chat", reply.content.replace("\n", " "))
    print("     Sources:", ", ".join(sources) or "none (the bot abstained)")

    if decision.verdict != "FALSE" or not sources:
        print("\nEvery stage ran, but the search evidence was thin. Try again or add TAVILY_API_KEY.")
    else:
        print("\nRAG works end to end.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as exc:
        sys.exit(f"[FAILED] {exc}")
