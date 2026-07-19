from typing import List

from .models import ModelTurn


class ScriptedModel:
    def __init__(self, turns: List[ModelTurn]) -> None:
        self.turns = list(turns)
        self.requests = []

    def complete(self, history, tools, instructions):
        self.requests.append({"history": list(history), "tools": tools, "instructions": instructions})
        if not self.turns:
            raise RuntimeError("scripted model has no remaining turns")
        return self.turns.pop(0)

