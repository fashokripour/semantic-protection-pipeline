from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.schemas import CreateChatRequest, SendMessageRequest
from app.database.models import User, Chat, Message, PipelineRun, AgentAttempt
import logging

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1")


def get_db(request: Request):
    factory = request.app.state.session_factory
    with factory() as session:
        yield session


@router.post("/chats")
def create_chat(payload: CreateChatRequest, db: Session = Depends(get_db)):
    user = db.get(User, payload.user_id)
    if user is None:
        user = User(id=payload.user_id)
        db.add(user)
    chat = Chat(id=str(uuid4()), user_id=payload.user_id, title=payload.title)
    db.add(chat)
    db.commit()
    return {"id": chat.id, "user_id": chat.user_id, "title": chat.title}


@router.get("/chats/{chat_id}")
def get_chat(chat_id: str, db: Session = Depends(get_db)):
    chat = db.get(Chat, chat_id)
    if chat is None:
        raise HTTPException(404, "Chat not found")
    messages = db.scalars(
        select(Message).where(Message.chat_id == chat_id).order_by(Message.id)
    ).all()
    return {
        "id": chat.id, "user_id": chat.user_id, "title": chat.title,
        "messages": [{"role": m.role, "content": m.content} for m in messages]
    }


@router.post("/chats/{chat_id}/messages")

def send_message(chat_id: str, payload: SendMessageRequest, request: Request,
                 db: Session = Depends(get_db)):
    chat = db.get(Chat, chat_id)
    if chat is None:
        raise HTTPException(404, "Chat not found")

    try:
        orchestrator = request.app.state.orchestrator_factory(db)
        return orchestrator.execute(chat, payload.content)

    except Exception as exc:
        logger.exception(
            "Message processing failed. chat_id=%s",
            chat_id
        )
        raise HTTPException(
            status_code=502,
            detail=f"Pipeline execution failed: {type(exc).__name__}"
        ) from exc


@router.get("/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db)):
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    attempts = db.scalars(
        select(AgentAttempt).where(AgentAttempt.run_id == run_id)
        .order_by(AgentAttempt.id)
    ).all()
    return {
        "id": run.id, "chat_id": run.chat_id, "status": run.status, "error": run.error,
        "attempts": [{
            "agent": a.agent_name, "attempt": a.attempt_number, "status": a.status,
            "score": a.score, "decision": a.decision, "input": a.input_data,
            "output": a.output_data
        } for a in attempts]
    }
