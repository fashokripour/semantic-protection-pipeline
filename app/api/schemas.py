from pydantic import BaseModel, Field


class CreateChatRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=128)
    title: str = Field(default="New chat", max_length=250)


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


class MessageResponse(BaseModel):
    role: str
    content: str


class ChatResponse(BaseModel):
    id: str
    user_id: str
    title: str
    messages: list[MessageResponse] = []


class RunResponse(BaseModel):
    run_id: str
    status: str
    answer: str | None = None
    message: str | None = None
    accepted_prompt: str | None = None
    judge_score: float | None = None
    solver_attempts: int | None = None