from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class ModelRequest:
    model: str
    system_prompt: str
    user_prompt: str
    temperature: float = 0.0
    max_tokens: int = 3000


class LLMProvider(ABC):
    @abstractmethod
    def complete(self, request: ModelRequest) -> str:
        raise NotImplementedError
