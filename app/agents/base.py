from pathlib import Path
from app.providers.base import ModelRequest


class BaseAgent:
    name = "base"

    def __init__(self, config, provider, skills_root: Path):
        self.config = config
        self.provider = provider
        self.skills_root = skills_root

    def load_skills(self) -> str:
        chunks = []
        for skill_name in self.config.skills:
            path = self.skills_root / self.name / f"{skill_name}.md"
            if path.exists():
                chunks.append(f"## Skill: {skill_name}\n{path.read_text(encoding='utf-8')}")
        return "\n\n".join(chunks)

    def call(self, system_prompt: str, user_prompt: str) -> str:
        skill_text = self.load_skills()
        if skill_text:
            system_prompt += "\n\n# Available skills\n" + skill_text
        return self.provider.complete(ModelRequest(
            model=self.config.model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=self.config.temperature,
            max_tokens=self.config.max_tokens,
        ))
