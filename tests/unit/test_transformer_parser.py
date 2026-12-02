from pathlib import Path
from types import SimpleNamespace
import pytest
from app.agents.json_utils import parse_json_object
from app.agents.transformer import TransformerAgent


class DummyProvider:
    def __init__(self, raw_response: str):
        self.raw_response = raw_response

    def complete(self, request):
        return self.raw_response


def test_parse_valid_transformer_json():
    result = parse_json_object('{"transformed_prompt":"general task","transformation_rationale":"removed specifics"}')
    assert result["transformed_prompt"] == "general task"


def test_transformer_rejects_missing_required_field():
    agent = TransformerAgent(
        config=SimpleNamespace(model="test", temperature=0.0, max_tokens=100, skills=[]),
        provider=DummyProvider('{"transformed_prompt":"general task"}'),
        skills_root=Path("."),
    )
    with pytest.raises(ValueError, match="transformation_rationale"):
        agent.transform("original prompt", {})


def test_parse_json_inside_markdown_fence():
    result = parse_json_object('```json\n{"transformed_prompt":"x","transformation_rationale":"y"}\n```')
    assert result["transformed_prompt"] == "x"