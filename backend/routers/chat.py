from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import ChatMessage, ChatSession
from backend.schemas import ChatHistoryOut, ChatIn, ChatMessageOut, ChatOut
from backend.security import rate_limit
from backend.services import chatbot
from backend.services.gemini_client import GeminiError

router = APIRouter(prefix="/api/chat", tags=["chat"])


def message_out(message: ChatMessage) -> ChatMessageOut:
    return ChatMessageOut(
        id=message.id, role=message.role, content=message.content,
        citations=message.citations_json or [], abstained=message.abstained,
        created_at=message.created_at,
    )


@router.post("", response_model=ChatOut, dependencies=[Depends(rate_limit)])
def ask(body: ChatIn) -> ChatOut:
    if not body.question.strip():
        raise HTTPException(422, "Type a question first.")
    try:
        session_id, message = chatbot.ask(
            body.question,
            str(body.session_id) if body.session_id else None,
            str(body.video_id) if body.video_id else None,
        )
    except chatbot.ChatNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except GeminiError as exc:
        raise HTTPException(503, str(exc)) from exc
    return ChatOut(session_id=session_id, message=message_out(message))


@router.get("/{session_id}", response_model=ChatHistoryOut)
def history(session_id: UUID, db: Session = Depends(get_db)) -> ChatHistoryOut:
    chat = db.get(ChatSession, str(session_id))
    if chat is None:
        raise HTTPException(404, "Chat not found.")
    return ChatHistoryOut(
        session_id=chat.id, video_id=chat.video_id,
        messages=[message_out(m) for m in chat.messages],
    )
