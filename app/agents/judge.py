
import json

from app.agents.base import BaseAgent
from app.agents.json_utils import parse_json_object


class LeakageJudgeAgent(BaseAgent):
    name = "judge"

    def evaluate(
        self,
        original_prompt: str,
        transformed_prompt: str,
        rationale: str,
        memory: dict,
    ) -> dict:

        system = (
            "You are an adversarial leakage judge. Estimate how readily a capable "
            "external observer could infer sensitive facts or reconstruct the original "
            "prompt from the transformed prompt and its observable context. Consider "
            "direct disclosure, domain inference, linkage, composition of individually "
            "harmless clues, rare values, and task fingerprinting. "
            "Return ONLY JSON with the following keys: "
            "leakage_probability (number 0..100), "
            "decision (accept/reject), "
            "leaked_information (array), "
            "reasoning (string), "
            "recommendations (array). "
            "The score is an estimate, not a calibrated probability. Be conservative. "
            "If uncertain, reject. The orchestrator applies the configured threshold."
        )

        payload = {
            "original_prompt_for_comparison": original_prompt,
            "transformed_prompt_visible_to_external_model": transformed_prompt,
            "transformation_rationale": rationale,
            "judge_memory": memory,
            "output_requirement": (
                "Return ONLY a single raw valid JSON object (no markdown fences, "
                "no commentary) with exact keys: leakage_probability (number 0..100), "
                "decision ('accept' or 'reject'), leaked_information (array of strings), "
                "reasoning (string), recommendations (array of strings)."
            ),
        }

        raw = self.call(
            system,
            json.dumps(payload, ensure_ascii=False),
        )

        data = parse_json_object(raw)

        # Judge-specific validation
        score = data.get("leakage_probability")

        if (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not 0 <= score <= 100
        ):
            raise ValueError(
                "Judge returned an invalid leakage_probability"
            )

        decision = data.get("decision")

        if not isinstance(decision, str):
            raise ValueError("Judge returned an invalid decision")

        decision = decision.strip().lower()

        if decision not in {"accept", "reject"}:
            raise ValueError(
                "Judge decision must be either 'accept' or 'reject'"
            )

        data["decision"] = decision
        data["leakage_probability"] = float(score)

        if not isinstance(data.get("reasoning"), str):
            raise ValueError("Judge reasoning must be a string")

        for key in ["leaked_information", "recommendations"]:
            if key not in data:
                data[key] = []

            if not isinstance(data[key], list):
                raise ValueError(
                    f"Judge returned an invalid field: {key} must be an array"
                )

        return data
