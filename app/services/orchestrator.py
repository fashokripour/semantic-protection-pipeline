from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy.orm import Session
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

    def execute(self, chat, original_prompt: str) -> dict:
        run = PipelineRun(id=str(uuid4()), chat_id=chat.id, status="running")
        self.session.add(run)
        self.session.add(Message(chat_id=chat.id, role="user", content=original_prompt))
        # Persist the run before external calls so failures can be recorded durably.
        self.session.commit()

        judge_feedback = None
        accepted_record = None
        accepted_prompt = None
        max_retries = self.settings.app.max_rewrite_attempts

        try:
            for cycle in range(max_retries + 1):
                transform_memory = self.memory.get_context(chat.user_id, chat.id, "transformer")
                transform_input = {
                    "original_prompt": original_prompt,
                    "judge_feedback": judge_feedback or {},
                    "cycle": cycle + 1,
                }
                transformed = self.agents["transformer"].transform(
                    original_prompt, transform_memory, judge_feedback
                )
                self._record(
                    run.id, "transformer", cycle + 1, "completed", transform_input,
                    transformed
                )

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
                self._record(
                    run.id, "judge", cycle + 1, "completed",
                    {"transformed_prompt": transformed["transformed_prompt"],
                     "rationale": transformed["transformation_rationale"]},
                    judged, score=score, decision=decision
                )

                self.memory.save_chat_memory(
                    chat.user_id, chat.id, "transformer",
                    {"last_transformation_summary": transformed.get("transformation_rationale", ""),
                     "last_cycle": cycle + 1}
                )
                self.memory.save_user_memory(
                    chat.user_id, "transformer",
                    {"last_used_skills": self.settings.agents.get("transformer").skills
                     if hasattr(self.settings, "agents") and isinstance(self.settings.agents, dict)
                     and self.settings.agents.get("transformer") else []}
                )
                self.memory.save_chat_memory(
                    chat.user_id, chat.id, "judge",
                    {"last_score": score, "last_decision": decision,
                     "last_feedback": judged.get("recommendations", [])}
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
                run.status = "blocked"
                run.completed_at = datetime.now(timezone.utc)
                run.error = "Leakage risk remained at or above the configured threshold after all attempts."
                self.session.commit()
                return {"run_id": run.id, "status": run.status, "answer": None,
                        "message": "در بازنویسی‌های انجام‌شده، ریسک افشا به حد مجاز نرسید؛ درخواست به مدل حل‌کننده ارسال نشد."}

            solver_memory = self.memory.get_context(chat.user_id, chat.id, "solver")
            solver_answer = self.agents["solver"].solve(accepted_prompt, solver_memory)
            self._record(run.id, "solver", 1, "completed",
                         {"transformed_prompt": accepted_prompt}, {"answer": solver_answer})

            reconstruction_memory = self.memory.get_context(chat.user_id, chat.id, "reconstructor")
            final_answer = self.agents["reconstructor"].reconstruct(
                original_prompt, accepted_prompt, accepted_record, solver_answer,
                reconstruction_memory
            )
            self._record(run.id, "reconstructor", 1, "completed",
                         {"transformation_record": accepted_record, "solver_answer": solver_answer},
                         {"answer": final_answer})

            self.memory.save_chat_memory(
                chat.user_id, chat.id, "solver",
                {"last_task_summary": accepted_prompt[:500]}
            )
            self.memory.save_user_memory(
                chat.user_id, "solver", {"completed_solver_calls": 1}
            )
            self.memory.save_chat_memory(
                chat.user_id, chat.id, "reconstructor",
                {"last_reconstruction_status": "completed"}
            )
            self.memory.save_user_memory(
                chat.user_id, "reconstructor", {"last_reconstruction_status": "completed"}
            )
            self.session.add(Message(chat_id=chat.id, role="assistant", content=final_answer))
            run.status = "completed"
            run.completed_at = datetime.now(timezone.utc)
            self.session.commit()
            return {"run_id": run.id, "status": run.status, "answer": final_answer,
                    "accepted_prompt": accepted_prompt, "judge_score": score}

        except Exception as exc:
            self.session.rollback()
            run = self.session.get(PipelineRun, run.id)
            if run:
                run.status = "failed"
                run.error = f"{type(exc).__name__}: {exc}"
                run.completed_at = datetime.now(timezone.utc)
                self.session.commit()
            raise
