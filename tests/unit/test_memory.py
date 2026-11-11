from app.database.models import User, Chat
from app.memory.repository import MemoryRepository


def test_chat_memory_is_scoped(session):
    session.add(User(id="u1"))
    session.add_all([Chat(id="c1", user_id="u1"), Chat(id="c2", user_id="u1")])
    session.flush()
    repo = MemoryRepository(session)
    repo.save_chat_memory("u1", "c1", "transformer", {"note": "chat one"})
    session.commit()
    assert repo.get_context("u1", "c1", "transformer")["chat"]["note"] == "chat one"
    assert repo.get_context("u1", "c2", "transformer")["chat"] == {}
