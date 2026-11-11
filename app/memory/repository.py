from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database.models import AgentMemory


class MemoryRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_context(self, user_id: str, chat_id: str, agent_name: str) -> dict:
        rows = self.session.scalars(
            select(AgentMemory).where(
                AgentMemory.user_id == user_id,
                AgentMemory.agent_name == agent_name,
                (
                    (AgentMemory.scope == "user") |
                    ((AgentMemory.scope == "chat") & (AgentMemory.chat_id == chat_id))
                ),
            )
        ).all()
        result = {"user": {}, "chat": {}}
        for row in rows:
            result[row.scope] = row.memory or {}
        return result

    def save_chat_memory(self, user_id: str, chat_id: str, agent_name: str, memory: dict):
        row = self.session.scalar(
            select(AgentMemory).where(
                AgentMemory.user_id == user_id,
                AgentMemory.chat_id == chat_id,
                AgentMemory.agent_name == agent_name,
                AgentMemory.scope == "chat",
            )
        )
        if row is None:
            row = AgentMemory(
                user_id=user_id, chat_id=chat_id, agent_name=agent_name,
                scope="chat", memory=memory
            )
            self.session.add(row)
        else:
            row.memory = memory
        self.session.flush()

    def save_user_memory(self, user_id: str, agent_name: str, memory: dict):
        row = self.session.scalar(
            select(AgentMemory).where(
                AgentMemory.user_id == user_id,
                AgentMemory.chat_id.is_(None),
                AgentMemory.agent_name == agent_name,
                AgentMemory.scope == "user",
            )
        )
        if row is None:
            row = AgentMemory(
                user_id=user_id, chat_id=None, agent_name=agent_name,
                scope="user", memory=memory
            )
            self.session.add(row)
        else:
            row.memory = memory
        self.session.flush()
