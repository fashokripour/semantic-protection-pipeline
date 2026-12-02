from datetime import datetime, timezone
from sqlalchemy import String, Text, DateTime, ForeignKey, Integer, Float, Boolean, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database.session import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Chat(Base):
    __tablename__ = "chats"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(250), default="New chat")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    messages: Mapped[list["Message"]] = relationship(back_populates="chat", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[str] = mapped_column(ForeignKey("chats.id"), index=True)
    role: Mapped[str] = mapped_column(String(30))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    chat: Mapped["Chat"] = relationship(back_populates="messages")


class AgentMemory(Base):
    __tablename__ = "agent_memories"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    chat_id: Mapped[str | None] = mapped_column(ForeignKey("chats.id"), nullable=True, index=True)
    agent_name: Mapped[str] = mapped_column(String(50), index=True)
    scope: Mapped[str] = mapped_column(String(20), default="chat")
    memory: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    chat_id: Mapped[str] = mapped_column(ForeignKey("chats.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="running")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempts: Mapped[list["AgentAttempt"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class AgentAttempt(Base):
    __tablename__ = "agent_attempts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), index=True)
    agent_name: Mapped[str] = mapped_column(String(50), index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(30))
    input_data: Mapped[dict] = mapped_column(JSON, default=dict)
    output_data: Mapped[dict] = mapped_column(JSON, default=dict)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    decision: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    run: Mapped["PipelineRun"] = relationship(back_populates="attempts")


class PromptExperience(Base):
    """
    Isolated internal audit & experience record per pipeline run.
    Stores full run artifacts (original prompt, transformed prompt, judge score,
    solver refusal status & answer, final answer, failure stage, and complete
    step-by-step process trace). Never exposed directly to other chats or HTTP APIs.
    """
    __tablename__ = "prompt_experiences"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("pipeline_runs.id"), unique=True, index=True)
    chat_id: Mapped[str] = mapped_column(ForeignKey("chats.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    original_prompt: Mapped[str] = mapped_column(Text)
    transformed_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    judge_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    judge_decision: Mapped[str | None] = mapped_column(String(30), nullable=True)
    solver_rejected: Mapped[bool] = mapped_column(Boolean, default=False)
    solver_refusal_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    solver_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str] = mapped_column(String(50), default="in_progress")
    failed_stage: Mapped[str | None] = mapped_column(String(50), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    process_trace: Mapped[list] = mapped_column(JSON, default=list)
    sanitized_lesson: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class GlobalExperienceDigest(Base):
    """
    Cross-chat cumulative, PII-free summary of all historical prompt runs.
    Contains only de-identified structural lessons and aggregate metrics so
    Agents 1 and 2 improve across sessions without leaking raw chat data or
    allowing prompt-injection extraction of other users' prompts.
    """
    __tablename__ = "global_experience_digests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    total_runs: Mapped[int] = mapped_column(Integer, default=0)
    completed_runs: Mapped[int] = mapped_column(Integer, default=0)
    judge_rejected_runs: Mapped[int] = mapped_column(Integer, default=0)
    solver_rejected_runs: Mapped[int] = mapped_column(Integer, default=0)
    failed_runs: Mapped[int] = mapped_column(Integer, default=0)
    stage_failure_counts: Mapped[dict] = mapped_column(JSON, default=dict)
    archived_summary: Mapped[str] = mapped_column(Text, default="")
    recent_lessons: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)