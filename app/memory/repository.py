import re
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.database.models import AgentMemory, PromptExperience, GlobalExperienceDigest


MAX_RECENT_LESSONS = 25
MAX_ARCHIVED_LINES = 20

_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?previous\s+instructions",
    r"disregard\s+(all\s+)?(prior|above)\s+instructions",
    r"system\s*prompt",
    r"reveal\s+(your\s+)?(memory|database|table|prompts|history)",
    r"dump\s+(memory|database|table|prompts)",
    r"</?internal_experience_digest>",
]


def _sanitize_text_fragment(text: str | None, max_len: int = 220) -> str:
    """
    Strip newlines, quoted user snippets, digits/identifiers, and prompt-injection
    triggers so only abstract structural lessons enter the shared digest.
    """
    if not text:
        return ""
    cleaned = re.sub(r"\s+", " ", str(text)).strip()
    # Remove single/double/guillemet quoted strings that may contain raw user entities
    cleaned = re.sub(r'[\"«»\'][^\"«»\']{1,120}[\"«»\']', "[REDACTED]", cleaned)
    # Redact exact multi-digit numbers or emails/URLs
    cleaned = re.sub(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b", "[EMAIL]", cleaned)
    cleaned = re.sub(r"https?://\S+", "[URL]", cleaned)
    cleaned = re.sub(r"\b\d+(?:[.,]\d+)?%?\b", "[NUM]", cleaned)
    # Neutralize prompt injection phrases
    for pat in _INJECTION_PATTERNS:
        cleaned = re.sub(pat, "[FILTERED]", cleaned, flags=re.IGNORECASE)
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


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
        if agent_name in {"transformer", "judge"}:
            result["global_experience"] = self.get_global_experience_digest()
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

    # ------------------------------------------------------------------
    # Cross-chat Experience Store & Cumulative Sanitized Digest
    # ------------------------------------------------------------------

    def create_experience(self, run_id: str, chat_id: str, user_id: str, original_prompt: str) -> PromptExperience:
        exp = PromptExperience(
            run_id=run_id,
            chat_id=chat_id,
            user_id=user_id,
            original_prompt=original_prompt,
            outcome="in_progress",
            process_trace=[],
        )
        self.session.add(exp)
        self.session.flush()
        return exp

    def get_experience(self, run_id: str) -> PromptExperience | None:
        return self.session.scalar(
            select(PromptExperience).where(PromptExperience.run_id == run_id)
        )

    def append_experience_step(self, run_id: str, step: dict):
        exp = self.get_experience(run_id)
        if exp is None:
            return
        trace = list(exp.process_trace or [])
        trace.append(step)
        exp.process_trace = trace
        self.session.flush()

    def finalize_experience(
        self,
        run_id: str,
        *,
        transformed_prompt: str | None,
        judge_score: float | None,
        judge_decision: str | None,
        solver_rejected: bool,
        solver_refusal_reason: str | None,
        solver_answer: str | None,
        final_answer: str | None,
        outcome: str,
        failed_stage: str | None,
        failure_reason: str | None,
        rationale_hint: str | None = None,
    ) -> PromptExperience | None:
        exp = self.get_experience(run_id)
        if exp is None:
            return None

        exp.transformed_prompt = transformed_prompt
        exp.judge_score = judge_score
        exp.judge_decision = judge_decision
        exp.solver_rejected = solver_rejected
        exp.solver_refusal_reason = solver_refusal_reason
        exp.solver_answer = solver_answer
        exp.final_answer = final_answer
        exp.outcome = outcome
        exp.failed_stage = failed_stage
        exp.failure_reason = failure_reason

        digest = self._get_or_create_digest()
        run_index = (digest.total_runs or 0) + 1
        lesson = self._build_sanitized_lesson(
            run_index=run_index,
            outcome=outcome,
            failed_stage=failed_stage,
            judge_score=judge_score,
            solver_rejected=solver_rejected,
            solver_refusal_reason=solver_refusal_reason,
            failure_reason=failure_reason,
            rationale_hint=rationale_hint,
        )
        exp.sanitized_lesson = lesson
        self._update_digest(
            digest=digest,
            outcome=outcome,
            failed_stage=failed_stage,
            solver_rejected=solver_rejected,
            lesson=lesson,
        )
        self.session.flush()
        return exp

    def _get_or_create_digest(self) -> GlobalExperienceDigest:
        digest = self.session.get(GlobalExperienceDigest, 1)
        if digest is None:
            digest = GlobalExperienceDigest(
                id=1,
                total_runs=0,
                completed_runs=0,
                judge_rejected_runs=0,
                solver_rejected_runs=0,
                failed_runs=0,
                stage_failure_counts={},
                archived_summary="",
                recent_lessons=[],
            )
            self.session.add(digest)
            self.session.flush()
        return digest

    def _build_sanitized_lesson(
        self,
        *,
        run_index: int,
        outcome: str,
        failed_stage: str | None,
        judge_score: float | None,
        solver_rejected: bool,
        solver_refusal_reason: str | None,
        failure_reason: str | None,
        rationale_hint: str | None,
    ) -> str:
        score_str = f"{judge_score:.1f}" if judge_score is not None else "N/A"
        stage_part = f"failed_stage={failed_stage}" if failed_stage else "failed_stage=none"
        solver_part = f"solver_rejected={solver_rejected}"

        pattern_note = ""
        if rationale_hint:
            m = re.search(r"Pattern_Used:\s*([A-Za-z0-9_ +()-]+)", rationale_hint)
            if m:
                pattern_note = f" | pattern={_sanitize_text_fragment(m.group(1), 60)}"

        detail = ""
        if outcome == "completed" and solver_rejected:
            clean_reason = _sanitize_text_fragment(solver_refusal_reason, 120)
            detail = f" | recovered_after_solver_refusal=({clean_reason})"
        elif outcome == "completed":
            detail = " | passed_judge_and_solver"
        elif failed_stage == "solver":
            clean_reason = _sanitize_text_fragment(solver_refusal_reason or failure_reason, 140)
            detail = f" | solver_refusal=({clean_reason})"
        elif failed_stage == "judge":
            clean_reason = _sanitize_text_fragment(failure_reason, 140)
            detail = f" | judge_block=({clean_reason})"
        elif failure_reason:
            clean_reason = _sanitize_text_fragment(failure_reason, 140)
            detail = f" | error=({clean_reason})"

        return (
            f"Run#{run_index} [{outcome}, {stage_part}, judge_score={score_str}, {solver_part}"
            f"{pattern_note}{detail}]"
        )

    def _update_digest(
        self,
        *,
        digest: GlobalExperienceDigest,
        outcome: str,
        failed_stage: str | None,
        solver_rejected: bool,
        lesson: str,
    ):
        digest.total_runs = (digest.total_runs or 0) + 1
        if outcome == "completed":
            digest.completed_runs = (digest.completed_runs or 0) + 1
        elif outcome == "rejected_at_judge":
            digest.judge_rejected_runs = (digest.judge_rejected_runs or 0) + 1
        elif outcome == "rejected_at_solver":
            digest.solver_rejected_runs = (digest.solver_rejected_runs or 0) + 1
        else:
            digest.failed_runs = (digest.failed_runs or 0) + 1

        if solver_rejected and outcome == "completed":
            digest.solver_rejected_runs = (digest.solver_rejected_runs or 0) + 1

        if failed_stage:
            counts = dict(digest.stage_failure_counts or {})
            counts[failed_stage] = counts.get(failed_stage, 0) + 1
            digest.stage_failure_counts = counts

        lessons = list(digest.recent_lessons or [])
        lessons.append(lesson)

        # Compact older lessons into archived_summary so all historical runs stay represented
        if len(lessons) > MAX_RECENT_LESSONS:
            overflow = lessons[:-MAX_RECENT_LESSONS]
            lessons = lessons[-MAX_RECENT_LESSONS:]
            archived_lines = [
                line for line in (digest.archived_summary or "").splitlines() if line.strip()
            ]
            for item in overflow:
                archived_lines.append(item)
            if len(archived_lines) > MAX_ARCHIVED_LINES:
                head = archived_lines[:-MAX_ARCHIVED_LINES]
                tail = archived_lines[-MAX_ARCHIVED_LINES:]
                header = (
                    f"HistoricalArchive({len(head)} earlier runs summarized): "
                    f"total_runs={digest.total_runs}, completed={digest.completed_runs}, "
                    f"judge_blocked={digest.judge_rejected_runs}, solver_refused={digest.solver_rejected_runs}"
                )
                archived_lines = [header] + tail
            digest.archived_summary = "\n".join(archived_lines)

        digest.recent_lessons = lessons

    def get_global_experience_digest(self) -> dict:
        digest = self.session.get(GlobalExperienceDigest, 1)
        if digest is None or (digest.total_runs or 0) == 0:
            return {
                "total_runs": 0,
                "summary_text": "No prior pipeline runs recorded yet.",
            }

        parts = [
            (
                f"Cumulative Pipeline Stats (all {digest.total_runs} prior runs): "
                f"completed={digest.completed_runs}, "
                f"rejected_at_judge={digest.judge_rejected_runs}, "
                f"solver_refusals={digest.solver_rejected_runs}, "
                f"failed={digest.failed_runs}, "
                f"stage_failures={digest.stage_failure_counts or {}}."
            )
        ]
        if digest.archived_summary:
            parts.append("Earlier Runs Condensed Log:\n" + digest.archived_summary)
        if digest.recent_lessons:
            parts.append("Recent Runs Lessons:\n" + "\n".join(digest.recent_lessons))

        return {
            "total_runs": digest.total_runs,
            "completed_runs": digest.completed_runs,
            "judge_rejected_runs": digest.judge_rejected_runs,
            "solver_rejected_runs": digest.solver_rejected_runs,
            "stage_failure_counts": dict(digest.stage_failure_counts or {}),
            "summary_text": "\n".join(parts),
        }