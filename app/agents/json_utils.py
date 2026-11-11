
import json
from typing import Any


def parse_json_object(raw: str) -> dict[str, Any]:
    """
    Extract the first valid JSON object from an agent response.

    Supports:
    - Plain JSON
    - JSON wrapped in Markdown code fences
    - Explanatory text before or after the JSON object
    """
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Agent returned an empty response")

    text = raw.strip()

    # Remove Markdown code fences when present.
    if text.startswith("```"):
        lines = text.splitlines()

        if lines and lines[0].startswith("```"):
            lines = lines[1:]

        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]

        text = "\n".join(lines).strip()

    decoder = json.JSONDecoder()

    # Try each opening brace until a valid JSON object is found.
    for index, char in enumerate(text):
        if char != "{":
            continue

        try:
            data, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue

        if isinstance(data, dict):
            return data

    raise ValueError("Agent response did not contain a valid JSON object")
