import json
import re
from typing import Any


def parse_json_object(raw: str) -> dict[str, Any]:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Agent returned an empty response")

    text = raw.strip()

    # 1. Remove Qwen <think>...</think> blocks
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

    # 2. Check if <think> was opened and cut off before closing
    if "<think>" in text:
        raise ValueError(
            "Model ran out of max_tokens inside <think> block before outputting JSON."
        )

    # 3. Extract content inside ```json ... ``` fences anywhere in the text
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()

    decoder = json.JSONDecoder()

    # 4. Try each opening brace until a valid JSON object is found
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            data, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data

    print("\n--- DEBUG RAW MODEL OUTPUT (FAILED JSON PARSE) ---")
    print(raw[:2000])
    print("--------------------------------------------------\n")
    raise ValueError("Agent response did not contain a valid JSON object")