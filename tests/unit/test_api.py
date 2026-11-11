from types import SimpleNamespace
from fastapi.testclient import TestClient
from app.main import create_app


class DummyTransformer:
    def transform(self, original_prompt, memory, judge_feedback=None):
        return {"transformed_prompt": "safe task", "transformation_rationale": "generalized"}


class DummyJudge:
    def evaluate(self, *args):
        return {"leakage_probability": 5, "leaked_information": [], "reasoning": "low", "recommendations": []}


class DummySolver:
    def solve(self, transformed_prompt, memory):
        return "answer"


class DummyReconstructor:
    def reconstruct(self, *args):
        return "final answer"


def test_chat_api_flow():
    settings = SimpleNamespace(
        app=SimpleNamespace(name="test", max_rewrite_attempts=3, leakage_threshold=20),
        database=SimpleNamespace(url="sqlite:///:memory:"),
        providers={}, agents={}
    )
    app = create_app(settings=settings, agents_override={
        "transformer": DummyTransformer(), "judge": DummyJudge(),
        "solver": DummySolver(), "reconstructor": DummyReconstructor()
    }, database_url="sqlite:///:memory:")
    client = TestClient(app)
    created = client.post("/api/v1/chats", json={"user_id": "u1", "title": "test"})
    assert created.status_code == 200
    chat_id = created.json()["id"]
    response = client.post(f"/api/v1/chats/{chat_id}/messages", json={"content": "hello"})
    assert response.status_code == 200
    assert response.json()["answer"] == "final answer"
    assert client.get("/health").json()["status"] == "ok"
