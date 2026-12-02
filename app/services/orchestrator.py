import inspect
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy.orm import Session
from app.agents.solver import normalize_solver_output
from app.database.models import PipelineRun, AgentAttempt, Message
from app.memory.repository import MemoryRepository


class PipelineOrchestrator:
    def __init__(self, session: Session, agents: dict, settings):
        self.session = session
        self.agents = agents
        self.settings = settings
        self.memory = MemoryRepository(session)

    def _record(self, run_id, agent_name, attempt_number, status, input_data,
                output_data, score=None, decision=None):
        self.session.add(AgentAttempt(
            run_id=run_id, agent_name=agent_name, attempt_number=attempt_number,
            status=status, input_data=input_data, output_data=output_data,
            score=score, decision=decision
        ))
        self.session.flush()

    def _call_transformer(
        self,
        original_prompt: str,
        transform_memory: dict,
        judge_feedback: dict | None,
        solver_feedback: dict | None,
    ) -> dict:
        transformer = self.agents["transformer"]
        sig = inspect.signature(transformer.transform)
        if "solver_feedback" in sig.parameters:
            return transformer.transform(
                original_prompt,
                transform_memory,
                judge_feedback=judge_feedback,
                solver_feedback=solver_feedback,
            )
        # Backwards-compatible fallback for 3-arg test doubles
        combined_feedback = judge_feedback
        if solver_feedback:
            combined_feedback = {
                **(judge_feedback or {}),
                "solver_refusal_feedback": solver_feedback,
            }
        return transformer.transform(original_prompt, transform_memory, combined_feedback)

    def execute(self, chat, original_prompt: str) -> dict:
        run = PipelineRun(id=str(uuid4()), chat_id=chat.id, status="running")
        self.session.add(run)
        self.session.add(Message(chat_id=chat.id, role="user", content=original_prompt))
        self.memory.create_experience(run.id, chat.id, chat.user_id, original_prompt)
        # Persist the run before external calls so failures can be recorded durably.
        self.session.commit()

        max_rewrite_attempts = getattr(self.settings.app, "max_rewrite_attempts", 3)
        max_solver_retries = getattr(self.settings.app, "max_solver_retries", 3)

        solver_feedback = None
        had_any_solver_refusal = False
        last_solver_refusal_reason = None
        latest_transformed = None
        latest_score = None
        latest_decision = None
        total_transform_attempts = 0
        total_judge_attempts = 0

        try:
            for solver_attempt in range(1, max_solver_retries + 2):
                judge_feedback = None
                accepted_record = None
                accepted_prompt = None

                for cycle in range(max_rewrite_attempts + 1):
                    total_transform_attempts += 1
                    transform_memory = self.memory.get_context(chat.user_id, chat.id, "transformer")
                    transform_input = {
                        "original_prompt": original_prompt,
                        "judge_feedback": judge_feedback or {},
                        "solver_feedback": solver_feedback or {},
                        "solver_attempt": solver_attempt,
                        "cycle": cycle + 1,
                    }
                    transformed = self._call_transformer(
                        original_prompt,
                        transform_memory,
                        judge_feedback,
                        solver_feedback,
                    )
                    latest_transformed = transformed
                    self._record(
                        run.id, "transformer", total_transform_attempts, "completed",
                        transform_input, transformed
                    )
                    self.memory.append_experience_step(run.id, {
                        "stage": "transformer",
                        "solver_attempt": solver_attempt,
                        "cycle": cycle + 1,
                        "status": "completed",
                        "transformed_prompt": transformed["transformed_prompt"],
                    })

                    total_judge_attempts += 1
                    judge_memory = self.memory.get_context(chat.user_id, chat.id, "judge")
                    judged = self.agents["judge"].evaluate(
                        original_prompt,
                        transformed["transformed_prompt"],
                        transformed["transformation_rationale"],
                        judge_memory,
                    )
                    score = float(judged["leakage_probability"])
                    accepted = score < self.settings.app.leakage_threshold
                    decision = "accept" if accepted else "reject"
                    latest_score = score
                    latest_decision = decision

                    self._record(
                        run.id, "judge", total_judge_attempts, "completed",
                        {
                            "transformed_prompt": transformed["transformed_prompt"],
                            "rationale": transformed["transformation_rationale"],
                            "solver_attempt": solver_attempt,
                        },
                        judged, score=score, decision=decision
                    )
                    self.memory.append_experience_step(run.id, {
                        "stage": "judge",
                        "solver_attempt": solver_attempt,
                        "cycle": cycle + 1,
                        "score": score,
                        "decision": decision,
                        "leaked_information": judged.get("leaked_information", []),
                    })

                    self.memory.save_chat_memory(
                        chat.user_id, chat.id, "transformer",
                        {
                            "last_transformation_summary": transformed.get("transformation_rationale", ""),
                            "last_cycle": cycle + 1,
                            "last_solver_attempt": solver_attempt,
                        }
                    )
                    self.memory.save_user_memory(
                        chat.user_id, "transformer",
                        {
                            "last_used_skills": self.settings.agents.get("transformer").skills
                            if hasattr(self.settings, "agents") and isinstance(self.settings.agents, dict)
                            and self.settings.agents.get("transformer") else []
                        }
                    )
                    self.memory.save_chat_memory(
                        chat.user_id, chat.id, "judge",
                        {
                            "last_score": score,
                            "last_decision": decision,
                            "last_feedback": judged.get("recommendations", []),
                        }
                    )
                    self.memory.save_user_memory(
                        chat.user_id, "judge",
                        {"last_evaluation_outcome": decision, "last_score": score}
                    )

                    if accepted:
                        accepted_record = transformed
                        accepted_prompt = transformed["transformed_prompt"]
                        break

                    judge_feedback = {
                        "leakage_probability": score,
                        "leaked_information": judged.get("leaked_information", []),
                        "reasoning": judged.get("reasoning", ""),
                        "recommendations": judged.get("recommendations", []),
                    }

                if accepted_record is None:
                    failure_msg = (
                        f"Leakage risk remained at or above threshold ({latest_score}) "
                        f"during solver pass {solver_attempt}."
                    )
                    self.memory.finalize_experience(
                        run.id,
                        transformed_prompt=latest_transformed["transformed_prompt"] if latest_transformed else None,
                        judge_score=latest_score,
                        judge_decision=latest_decision or "reject",
                        solver_rejected=had_any_solver_refusal,
                        solver_refusal_reason=last_solver_refusal_reason,
                        solver_answer=None,
                        final_answer=None,
                        outcome="rejected_at_judge",
                        failed_stage="judge",
                        failure_reason=failure_msg,
                        rationale_hint=latest_transformed.get("transformation_rationale") if latest_transformed else None,
                    )
                    run.status = "blocked"
                    run.completed_at = datetime.now(timezone.utc)
                    run.error = "Leakage risk remained at or above the configured threshold after all attempts."
                    self.session.commit()
                    return {
                        "run_id": run.id,
                        "status": run.status,
                        "answer": None,
                        "message": "در بازنویسی‌های انجام‌شده، ریسک افشا به حد مجاز نرسید؛ درخواست به مدل حل‌کننده ارسال نشد.",
                    }

                # Agent 3 (Solver) execution
                solver_memory = self.memory.get_context(chat.user_id, chat.id, "solver")
                raw_solver_output = self.agents["solver"].solve(accepted_prompt, solver_memory)
                solver_result = normalize_solver_output(raw_solver_output)

                if solver_result["refused"]:
                    had_any_solver_refusal = True
                    last_solver_refusal_reason = solver_result["refusal_reason"]
                    self._record(
                        run.id,
                        "solver",
                        solver_attempt,
                        "refused",
                        {"transformed_prompt": accepted_prompt},
                        solver_result,
                        decision="reject",
                    )
                    self.memory.append_experience_step(run.id, {
                        "stage": "solver",
                        "solver_attempt": solver_attempt,
                        "status": "refused",
                        "decision": "reject",
                        "refusal_reason": last_solver_refusal_reason,
                    })

                    if solver_attempt <= max_solver_retries:
                        solver_feedback = {
                            "solver_attempt": solver_attempt,
                            "remaining_retries": max_solver_retries - solver_attempt + 1,
                            "refusal_reason": last_solver_refusal_reason,
                            "rejected_transformed_prompt": accepted_prompt,
                            "instruction": (
                                "Agent 3 (external solver) refused to answer the previous transformed prompt. "
                                "Generate a new transformed prompt from scratch using a constructive, non-refusal "
                                "framing (e.g., defensive audit, abstract methodology, or isomorphic domain transfer) "
                                "that resolves the solver's refusal reason while still passing the leakage judge."
                            ),
                        }
                        continue

                    # Exhausted all 3 retries back to Agent 1
                    failure_msg = (
                        f"Solver refused to answer after {max_solver_retries} retry cycles: "
                        f"{last_solver_refusal_reason}"
                    )
                    self.memory.finalize_experience(
                        run.id,
                        transformed_prompt=accepted_prompt,
                        judge_score=latest_score,
                        judge_decision="accept",
                        solver_rejected=True,
                        solver_refusal_reason=last_solver_refusal_reason,
                        solver_answer=None,
                        final_answer=None,
                        outcome="rejected_at_solver",
                        failed_stage="solver",
                        failure_reason=failure_msg,
                        rationale_hint=accepted_record.get("transformation_rationale"),
                    )
                    run.status = "blocked"
                    run.completed_at = datetime.now(timezone.utc)
                    run.error = failure_msg
                    self.session.commit()
                    return {
                        "run_id": run.id,
                        "status": run.status,
                        "answer": None,
                        "solver_attempts": solver_attempt,
                        "message": (
                            f"مدل حل‌کننده (ایجنت سوم) پس از {max_solver_retries} بار بازتولید پرامپت "
                            f"از پاسخ‌گویی خودداری کرد. دلیل: {last_solver_refusal_reason}"
                        ),
                    }

                # Solver answered successfully!
                solver_answer = solver_result["answer"]
                self._record(
                    run.id,
                    "solver",
                    solver_attempt,
                    "completed",
                    {"transformed_prompt": accepted_prompt},
                    solver_result,
                    decision="accept",
                )
                self.memory.append_experience_step(run.id, {
                    "stage": "solver",
                    "solver_attempt": solver_attempt,
                    "status": "completed",
                    "decision": "accept",
                })

                reconstruction_memory = self.memory.get_context(chat.user_id, chat.id, "reconstructor")
                final_answer = self.agents["reconstructor"].reconstruct(
                    original_prompt,
                    accepted_prompt,
                    accepted_record,
                    solver_answer,
                    reconstruction_memory,
                )
                self._record(
                    run.id,
                    "reconstructor",
                    1,
                    "completed",
                    {"transformation_record": accepted_record, "solver_answer": solver_answer},
                    {"answer": final_answer},
                )
                self.memory.append_experience_step(run.id, {
                    "stage": "reconstructor",
                    "status": "completed",
                })

                self.memory.save_chat_memory(
                    chat.user_id, chat.id, "solver",
                    {"last_task_summary": accepted_prompt[:500], "solver_attempts": solver_attempt}
                )
                self.memory.save_user_memory(
                    chat.user_id, "solver", {"completed_solver_calls": solver_attempt}
                )
                self.memory.save_chat_memory(
                    chat.user_id, chat.id, "reconstructor",
                    {"last_reconstruction_status": "completed"}
                )
                self.memory.save_user_memory(
                    chat.user_id, "reconstructor", {"last_reconstruction_status": "completed"}
                )

                self.memory.finalize_experience(
                    run.id,
                    transformed_prompt=accepted_prompt,
                    judge_score=latest_score,
                    judge_decision="accept",
                    solver_rejected=had_any_solver_refusal,
                    solver_refusal_reason=last_solver_refusal_reason,
                    solver_answer=solver_answer,
                    final_answer=final_answer,
                    outcome="completed",
                    failed_stage=None,
                    failure_reason=None,
                    rationale_hint=accepted_record.get("transformation_rationale"),
                )

                self.session.add(Message(chat_id=chat.id, role="assistant", content=final_answer))
                run.status = "completed"
                run.completed_at = datetime.now(timezone.utc)
                self.session.commit()
                return {
                    "run_id": run.id,
                    "status": run.status,
                    "answer": final_answer,
                    "accepted_prompt": accepted_prompt,
                    "judge_score": latest_score,
                    "solver_attempts": solver_attempt,
                }

        except Exception as exc:
            self.session.rollback()
            run = self.session.get(PipelineRun, run.id)
            if run:
                run.status = "failed"
                run.error = f"{type(exc).__name__}: {exc}"
                run.completed_at = datetime.now(timezone.utc)
                self.memory.finalize_experience(
                    run.id,
                    transformed_prompt=latest_transformed["transformed_prompt"] if latest_transformed else None,
                    judge_score=latest_score,
                    judge_decision=latest_decision,
                    solver_rejected=had_any_solver_refusal,
                    solver_refusal_reason=last_solver_refusal_reason,
                    solver_answer=None,
                    final_answer=None,
                    outcome="failed",
                    failed_stage="pipeline_exception",
                    failure_reason=f"{type(exc).__name__}: {exc}",
                    rationale_hint=latest_transformed.get("transformation_rationale") if latest_transformed else None,
                )
                self.session.commit()
            raise