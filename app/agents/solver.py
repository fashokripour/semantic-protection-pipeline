from app.agents.base import BaseAgent


class SolverAgent(BaseAgent):
    name = "solver"

    def solve(self, transformed_prompt: str, memory: dict) -> str:
        system = (
            "You are the external task-solving agent. Answer the supplied task accurately. "
            "Do not ask for or infer private organizational identities. Work only with the "
            "information in the transformed prompt and the minimal context provided."
        )
        # Deliberately do not pass the original prompt or transformation rationale to this agent.
        return self.call(system, transformed_prompt)
