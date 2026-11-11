import os
from dotenv import load_dotenv
from app.providers.base import LLMProvider, ModelRequest

load_dotenv()


class OpenAICompatibleProvider(LLMProvider):
    def __init__(self, base_url: str, api_key_env: str, timeout_seconds: int = 90):
        from openai import OpenAI
        api_key = os.getenv(api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key environment variable: {api_key_env}")
        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=timeout_seconds,
        )

    def complete(self, request: ModelRequest) -> str:
        response = self.client.chat.completions.create(
            model=request.model,
            messages=[
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            temperature=request.temperature,
            max_tokens=request.max_tokens,
        )
        content = response.choices[0].message.content
        if not content:
            raise RuntimeError("Provider returned an empty response")
        return content
