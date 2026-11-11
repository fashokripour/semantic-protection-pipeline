from types import SimpleNamespace
from app.database.models import User, Chat, AgentAttempt, Message
from app.services.orchestrator import PipelineOrchestrator


class FakeTransformer:
    def __init__(self):
        self.feedback = []
    def transform(self, original_prompt, memory, judge_feedback=None):
        self.feedback.append(judge_feedback)
        return {
            "transformed_prompt": f"generalized: {original_prompt}",
            "transformation_rationale": "Specific details abstracted.",
            "preserved_constraints": ["answer the task"],
        }


class FakeJudge:
    def __init__(self, scores):
        self.scores = iter(scores)
    def evaluate(self, *args):
        score = next(self.scores)
        return {
            "leakage_probability": score,
            "leaked_information": ["domain clue"] if score >= 20 else [],
            "reasoning": "test judge",
            "recommendations": ["generalize domain"] if score >= 20 else [],
        }


class FakeSolver:
    def __init__(self):
        self.received = []
    def solve(self, transformed_prompt, memory):
        self.received.append(transformed_prompt)
        return "A generic answer."


class FakeReconstructor:
    def reconstruct(self, original_prompt, transformed_prompt, transformation_record, solver_answer, memory):
        return "Reconstructed: " + solver_answer


def setup_chat(session):
    session.add(User(id="u"))
    chat = Chat(id="chat-1", user_id="u", title="test")
    session.add(chat)
    session.flush()
    return chat


def test_pipeline_accepts_and_completes(session, settings):
    chat = setup_chat(session)
    agents = {
        "transformer": FakeTransformer(),
        "judge": FakeJudge([10]),
        "solver": FakeSolver(),
        "reconstructor": FakeReconstructor(),
    }
    result = PipelineOrchestrator(session, agents, settings).execute(chat, "original")
    assert result["status"] == "completed"
    assert result["answer"] == "Reconstructed: A generic answer."
    assert len(agents["solver"].received) == 1
    assert session.query(Message).count() == 2


def test_pipeline_retries_then_accepts(session, settings):
    chat = setup_chat(session)
    transformer = FakeTransformer()
    agents = {
        "transformer": transformer,
        "judge": FakeJudge([45, 25, 12]),
        "solver": FakeSolver(),
        "reconstructor": FakeReconstructor(),
    }
    result = PipelineOrchestrator(session, agents, settings).execute(chat, "original")
    assert result["status"] == "completed"
    assert len(transformer.feedback) == 3
    assert transformer.feedback[0] is None
    assert transformer.feedback[1]["leakage_probability"] == 45


def test_pipeline_blocks_after_retry_limit(session, settings):
    chat = setup_chat(session)
    solver = FakeSolver()
    agents = {
        "transformer": FakeTransformer(),
        "judge": FakeJudge([70, 60, 55, 50]),
        "solver": solver,
        "reconstructor": FakeReconstructor(),
    }
    result = PipelineOrchestrator(session, agents, settings).execute(chat, "original")
    assert result["status"] == "blocked"
    assert result["answer"] is None
    assert solver.received == []
    assert session.query(AgentAttempt).filter_by(agent_name="judge").count() == 4
