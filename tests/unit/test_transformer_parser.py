import pytest
from app.agents.transformer import parse_json_object


def test_parse_valid_transformer_json():
    result = parse_json_object('{"transformed_prompt":"general task","transformation_rationale":"removed specifics"}')
    assert result["transformed_prompt"] == "general task"


def test_parse_rejects_missing_required_field():
    with pytest.raises(ValueError):
        parse_json_object('{"transformed_prompt":"general task"}')


def test_parse_json_inside_markdown_fence():
    result = parse_json_object('```json\n{"transformed_prompt":"x","transformation_rationale":"y"}\n```')
    assert result["transformed_prompt"] == "x"
