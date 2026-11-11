import json
from app.agents.base import BaseAgent


class ReconstructorAgent(BaseAgent):
    name = "reconstructor"

    def reconstruct(self, original_prompt: str, transformed_prompt: str,
                    transformation_record: dict, solver_answer: str, memory: dict) -> str:
        system = (
            "You are Agent 4, a constrained semantic reconstructor. Re-express the solver's answer "
            "for the original task using ONLY the mapping and constraints explicitly recorded by "
            "Agent 1. Do not add facts, numbers, causes, recommendations, or company-specific details "
            "that are not supported by the solver answer or transformation record. Do not invent "
            "missing values. If a mapping is ambiguous or the solver answer lacks required information, "
            "state the limitation explicitly instead of guessing. Preserve caveats and uncertainty. "
            "Do not solve the task again or creatively improve the answer."
        )
        payload = {
            "original_prompt": original_prompt,
            "transformed_prompt": transformed_prompt,
            "agent1_transformation_record": transformation_record,
            "solver_answer": solver_answer,
            "reconstruction_memory": memory,
            "instruction": "Perform strict, evidence-bound reconstruction.",
        }
        return self.call(system, json.dumps(payload, ensure_ascii=False))
