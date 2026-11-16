
import json

from app.agents.base import BaseAgent
from app.agents.json_utils import parse_json_object


class TransformerAgent(BaseAgent):
    name = "transformer"

    def transform(
        self,
        original_prompt: str,
        memory: dict,
        judge_feedback: dict | None = None,
    ) -> dict:

        system = (
            "You are Agent 1, a semantic prompt transformer. Preserve the task, "
            "required operations, constraints, and answerability while minimizing "
            "disclosure of identifying and sensitive context. Do not merely replace "
            "names with placeholders. Generalize combinations of details that enable "
            "re-identification. Return ONLY valid JSON with keys: transformed_prompt, "
            "transformation_rationale, preserved_constraints, generalized_details, "
            "residual_risks. The rationale must explain the transformation decisions "
            "precisely enough for constrained answer reconstruction. "
            "Do not claim that privacy is guaranteed."
        )

        payload = {
            "original_prompt": original_prompt,
            "memory": memory,
            "previous_judge_feedback": judge_feedback or {},
            "task": (
                "Transform the prompt while preserving task semantics and minimizing "
                "inference leakage. CRITICAL: Output ONLY a single raw valid JSON object "
                "(no markdown fences, no commentary) with keys: transformed_prompt, "
                "transformation_rationale, preserved_constraints, generalized_details, residual_risks."
            ),
        }

        raw = self.call(
            system,
            json.dumps(payload, ensure_ascii=False),
        )

        data = parse_json_object(raw)

        # Transformer-specific validation
        required_strings = [
            "transformed_prompt",
            "transformation_rationale",
        ]

        for key in required_strings:
            value = data.get(key)

            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"Transformer returned an invalid or empty field: {key}"
                )

        # Optional fields with predictable types
        
        for key in [
            "preserved_constraints",
            "generalized_details",
            "residual_risks",
        ]:
            value = data.get(key)

            if value is None:
                data[key] = []

            elif isinstance(value, str):
                data[key] = [value] if value.strip() else []

            elif isinstance(value, list):
                if not all(isinstance(item, str) for item in value):
                    raise ValueError(
                        f"Transformer returned invalid items in {key}: "
                        "all items must be strings"
                    )

            else:
                raise ValueError(
                    f"Transformer returned an invalid field: {key} "
                    "must be an array or string"
                )

        return data
