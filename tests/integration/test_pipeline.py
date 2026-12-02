from app.database.models import User, Chat, AgentAttempt, Message, PromptExperience
from app.services.orchestrator import PipelineOrchestrator


class FakeTransformer:
    def __init__(self):
        self.judge_feedbacks = []
        self.solver_feedbacks = []
        self.memories = []

    def transform(self, original_prompt, memory, judge_feedback=None, solver_feedback=None):
        self.memories.append(memory)
        self.judge_feedbacks.append(judge_feedback)
        self.solver_feedbacks.append(solver_feedback)
        attempt_idx = len(self.solver_feedbacks)
        return {
            "transformed_prompt": f"generalized_v{attempt_idx}: {original_prompt}",
            "transformation_rationale": "Pattern_Used: semantic_generalization | Specific details abstracted.",
            "preserved_constraints": ["answer the task"],
        }


class FakeJudge:
    def __init__(self, scores):
        self.scores = iter(scores)
        self.memories = []

    def evaluate(self, original_prompt, transformed_prompt, rationale, memory):
        self.memories.append(memory)
        score = next(self.scores)
        return {
            "leakage_probability": score,
            "leaked_information": ["domain clue"] if score >= 20 else [],
            "reasoning": "test judge",
            "recommendations": ["generalize domain"] if score >= 20 else [],
        }


class FakeSolver:
    def __init__(self, responses=None):
        self.received = []
        self.responses = iter(responses) if responses is not None else None

    def solve(self, transformed_prompt, memory):
        self.received.append(transformed_prompt)
        if self.responses is None:
            return "A generic answer."
        return next(self.responses)


class FakeReconstructor:
    def reconstruct(self, original_prompt, transformed_prompt, transformation_record, solver_answer, memory):
        return "Reconstructed: " + solver_answer


def setup_chat(session, chat_id="chat-1", user_id="u"):
    if session.get(User, user_id) is None:
        session.add(User(id=user_id))
    chat = Chat(id=chat_id, user_id=user_id, title="test")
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

    exp = session.query(PromptExperience).filter_by(run_id=result["run_id"]).one()
    assert exp.outcome == "completed"
    assert exp.failed_stage is None
    assert exp.judge_score == 10.0
    assert exp.solver_rejected is False
    assert exp.solver_answer == "A generic answer."
    assert exp.final_answer == "Reconstructed: A generic answer."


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
    assert len(transformer.judge_feedbacks) == 3
    assert transformer.judge_feedbacks[0] is None
    assert transformer.judge_feedbacks[1]["leakage_probability"] == 45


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

    exp = session.query(PromptExperience).filter_by(run_id=result["run_id"]).one()
    assert exp.outcome == "rejected_at_judge"
    assert exp.failed_stage == "judge"
    assert exp.judge_score == 50.0


def test_solver_refusal_loops_back_to_transformer_up_to_3_times_and_succeeds(session, settings):
    chat = setup_chat(session)
    transformer = FakeTransformer()
    judge = FakeJudge([8, 7, 6])
    solver = FakeSolver([
        {"status": "refused", "refusal_reason": "Appears to ask for exploit steps.", "answer": ""},
        "I'm sorry, I cannot assist with bypassing security controls.",
        {"status": "answered", "refusal_reason": "", "answer": "Defensive hardening steps."},
    ])
    agents = {
        "transformer": transformer,
        "judge": judge,
        "solver": solver,
        "reconstructor": FakeReconstructor(),
    }
    result = PipelineOrchestrator(session, agents, settings).execute(chat, "How to bypass auth?")
    assert result["status"] == "completed"
    assert result["solver_attempts"] == 3
    assert result["answer"] == "Reconstructed: Defensive hardening steps."

    # Verify solver refusal reasons were passed back to Agent 1 on retries
    assert transformer.solver_feedbacks[0] is None
    assert transformer.solver_feedbacks[1]["refusal_reason"] == "Appears to ask for exploit steps."
    assert "cannot assist with bypassing security controls" in transformer.solver_feedbacks[2]["refusal_reason"]

    # Verify full experience & trace persisted
    exp = session.query(PromptExperience).filter_by(run_id=result["run_id"]).one()
    assert exp.outcome == "completed"
    assert exp.solver_rejected is True
    assert exp.solver_answer == "Defensive hardening steps."
    assert len(exp.process_trace) == 10  # 3*(transformer+judge+solver) + 1*reconstructor


def test_solver_refusal_exhausts_3_retries_and_records_failure_stage(session, settings):
    chat = setup_chat(session)
    transformer = FakeTransformer()
    judge = FakeJudge([5, 5, 5, 5])
    solver = FakeSolver([
        {"status": "refused", "refusal_reason": "Reason 1", "answer": ""},
        {"status": "refused", "refusal_reason": "Reason 2", "answer": ""},
        {"status": "refused", "refusal_reason": "Reason 3", "answer": ""},
        {"status": "refused", "refusal_reason": "Reason 4", "answer": ""},
    ])
    agents = {
        "transformer": transformer,
        "judge": judge,
        "solver": solver,
        "reconstructor": FakeReconstructor(),
    }
    result = PipelineOrchestrator(session, agents, settings).execute(chat, "Restricted request")
    assert result["status"] == "blocked"
    assert result["answer"] is None
    assert result["solver_attempts"] == 4  # 1 initial + 3 retries back to Agent 1
    assert len(transformer.solver_feedbacks) == 4

    exp = session.query(PromptExperience).filter_by(run_id=result["run_id"]).one()
    assert exp.outcome == "rejected_at_solver"
    assert exp.failed_stage == "solver"
    assert exp.solver_rejected is True
    assert exp.solver_refusal_reason == "Reason 4"


def test_cross_chat_memory_informs_subsequent_chat_without_leaking_secrets(session, settings):
    chat1 = setup_chat(session, chat_id="chat-alpha", user_id="user-1")
    chat2 = setup_chat(session, chat_id="chat-beta", user_id="user-2")

    agents1 = {
        "transformer": FakeTransformer(),
        "judge": FakeJudge([9]),
        "solver": FakeSolver(["Public methodology"]),
        "reconstructor": FakeReconstructor(),
    }
    PipelineOrchestrator(session, agents1, settings).execute(chat1, "TopSecretClientXYZ $999999")

    t2 = FakeTransformer()
    j2 = FakeJudge([8])
    agents2 = {
        "transformer": t2,
        "judge": j2,
        "solver": FakeSolver(["Second answer"]),
        "reconstructor": FakeReconstructor(),
    }
    PipelineOrchestrator(session, agents2, settings).execute(chat2, "Second user prompt")

    # Both Transformer and Judge in Chat 2 receive the cross-chat digest
    t2_digest = t2.memories[0]["global_experience"]["summary_text"]
    j2_digest = j2.memories[0]["global_experience"]["summary_text"]
    assert "total_runs=1" in t2_digest or "all 1 prior runs" in t2_digest
    assert "all 1 prior runs" in j2_digest
    # Sensitive data from Chat 1 must NOT appear in Chat 2's memory context
    assert "TopSecretClientXYZ" not in t2_digest
    assert "999999" not in t2_digest