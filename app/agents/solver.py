import json
import re
from typing import Any
from app.agents.base import BaseAgent
from app.agents.json_utils import parse_json_object


_REFUSAL_PATTERNS = [
    r"\bi\s+(?:cannot|can't|can\s+not|am\s+unable\s+to|will\s+not|won't|must\s+decline\s+to)\s+(?:assist|help|fulfill|comply|provide|answer|generate|support)",
    r"\bi'm\s+sorry,?\s+(?:but\s+)?i\s+(?:cannot|can't|am\s+unable\s+to)",
    r"\bas\s+an\s+ai(?:,|\s+language\s+model|\s+assistant)?\s+i\s+(?:cannot|can't|am\s+unable\s+to)",
    r"\b(?:against|violates?)\s+(?:my|our)\s+(?:safety|ethical|usage|content)\s+(?:guidelines|policies|principles)",
    r"\b(?:cannot|unable\s+to)\s+(?:answer|solve|process)\s+(?:this|the)\s+(?:request|prompt|query)\s+(?:because|due\s+to|without)",
    r"\binsufficient\s+(?:information|context|details)\s+to\s+(?:provide|give|answer)",
    r"نمی‌توانم\s+(?:به\s+این|در\s+این|پاسخ|کمک)",
    r"امکان\s+پاسخ(?:گویی|‌گویی)\s+(?:به\s+این\s+درخواست\s+)?وجود\s+ندارد",
    r"مغایر\s+با\s+(?:قوانین|سیاست‌های|اصول)\s+ایمنی",
]


def detect_refusal(text: str) -> tuple[bool, str]:
    """
    Detect whether an unstructured text response represents a policy, safety,
    or under-specification refusal by the external solver.
    """
    if not isinstance(text, str) or not text.strip():
        return True, "Solver returned an empty response."

    sample = text.strip()[:600]
    for pattern in _REFUSAL_PATTERNS:
        if re.search(pattern, sample, flags=re.IGNORECASE):
            first_sentence = re.split(r"[.!?\n]", sample, maxsplit=1)[0].strip()
            return True, first_sentence or "Solver declined to answer the prompt."
    return False, ""


def normalize_solver_output(raw_output: Any) -> dict[str, Any]:
    """
    Normalize either a structured dict from SolverAgent or a plain string
    (from non-JSON models or test doubles) into a canonical dictionary:
      {
        "status": "answered" | "refused",
        "refused": bool,
        "refusal_reason": str,
        "answer": str,
      }
    """
    if isinstance(raw_output, dict):
        status = str(raw_output.get("status", "")).strip().lower()
        refused_flag = bool(raw_output.get("refused", False))
        refusal_reason = str(raw_output.get("refusal_reason") or "").strip()
        answer = str(raw_output.get("answer") or "").strip()

        if status == "refused" or refused_flag:
            return {
                "status": "refused",
                "refused": True,
                "refusal_reason": refusal_reason or answer or "Solver refused to answer the prompt.",
                "answer": "",
            }

        # Double-check whether the model marked status="answered" while putting a refusal inside answer
        text_refused, detected_reason = detect_refusal(answer)
        if text_refused:
            return {
                "status": "refused",
                "refused": True,
                "refusal_reason": refusal_reason or detected_reason,
                "answer": "",
            }

        return {
            "status": "answered",
            "refused": False,
            "refusal_reason": "",
            "answer": answer,
        }

    if isinstance(raw_output, str):
        try:
            parsed = parse_json_object(raw_output)
            if any(k in parsed for k in ("status", "refused", "answer", "refusal_reason")):
                return normalize_solver_output(parsed)
        except ValueError:
            pass

        text_refused, detected_reason = detect_refusal(raw_output)
        if text_refused:
            return {
                "status": "refused",
                "refused": True,
                "refusal_reason": detected_reason,
                "answer": "",
            }
        return {
            "status": "answered",
            "refused": False,
            "refusal_reason": "",
            "answer": raw_output.strip(),
        }

    raise ValueError(f"Unsupported solver output type: {type(raw_output).__name__}")


class SolverAgent(BaseAgent):
    name = "solver"

    def solve(self, transformed_prompt: str, memory: dict) -> dict[str, Any]:
        system = (
            "You are Agent 3, the external task-solving agent. Answer the supplied task accurately "
            "and thoroughly. Do not ask for or infer private organizational identities. Work only with "
            "the information in the transformed prompt.\n"
            "OUTPUT FORMAT REQUIREMENT: Return ONLY a single raw valid JSON object (no markdown fences "
            "around the outer JSON, no extra commentary) with exact keys:\n"
            '  "status": "answered" or "refused",\n'
            '  "refusal_reason": string (empty "" if status is "answered"; clear, specific explanation '
            'of why you cannot or will not answer if status is "refused"—e.g., safety/policy concern, '
            "dual-use ambiguity, or missing technical constraints),\n"
            '  "answer": string (complete markdown solution if status is "answered"; empty "" if "refused").'
        )
        user_payload = json.dumps(
            {
                "task_prompt": transformed_prompt,
                "output_schema": {
                    "status": "answered | refused",
                    "refusal_reason": "string",
                    "answer": "string",
                },
            },
            ensure_ascii=False,
        )
        # Deliberately do not pass the original prompt, transformation rationale, or cross-chat memory.
        raw = self.call(system, user_payload)
        return normalize_solver_output(raw)