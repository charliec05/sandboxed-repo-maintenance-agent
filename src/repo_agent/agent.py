import json
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from .audit import AuditLog
from .models import Model
from .tools import ToolRegistry


@dataclass(frozen=True)
class AgentBudget:
    max_turns: int = 12
    max_tool_calls: int = 24
    max_wall_seconds: float = 180.0


@dataclass(frozen=True)
class AgentResult:
    status: str
    message: str
    turns: int
    tool_calls: int
    elapsed_ms: int


Approval = Callable[[str, Dict[str, Any]], bool]


class Agent:
    def __init__(
        self,
        model: Model,
        tools: ToolRegistry,
        approval: Optional[Approval] = None,
        audit: Optional[AuditLog] = None,
        budget: AgentBudget = AgentBudget(),
    ) -> None:
        self.model = model
        self.tools = tools
        self.approval = approval or (lambda _name, _arguments: False)
        self.audit = audit or AuditLog()
        self.budget = budget

    def run(self, task: str) -> AgentResult:
        started = time.monotonic()
        history = [{"role": "user", "content": task}]  # type: List[Dict[str, Any]]
        tool_call_count = 0
        instructions = (
            "You are a repository maintenance agent. Inspect before editing, make the smallest correct change, "
            "run tests, and summarize verified results. Never claim a command passed unless its tool output says so."
        )
        self.audit.record("run_started", task=task, budget=self.budget.__dict__)

        for turn_number in range(1, self.budget.max_turns + 1):
            if time.monotonic() - started > self.budget.max_wall_seconds:
                return self._finish("budget_exhausted", "wall-clock budget exhausted", turn_number - 1, tool_call_count, started)

            turn = self.model.complete(history, self.tools.definitions, instructions)
            self.audit.record(
                "model_turn",
                turn=turn_number,
                tool_calls=[call.name for call in turn.tool_calls],
                has_text=bool(turn.text),
            )
            history.extend(turn.raw_items)

            if not turn.tool_calls:
                if turn.text:
                    return self._finish("completed", turn.text, turn_number, tool_call_count, started)
                return self._finish("model_error", "model returned no text or tool calls", turn_number, tool_call_count, started)

            for call in turn.tool_calls:
                tool_call_count += 1
                if tool_call_count > self.budget.max_tool_calls:
                    return self._finish("budget_exhausted", "tool-call budget exhausted", turn_number, tool_call_count - 1, started)

                approved = True
                if self.tools.is_mutating(call.name):
                    approved = self.approval(call.name, call.arguments)
                if not approved:
                    output = {"ok": False, "error": "approval_required"}
                    self.audit.record(
                        "tool_rejected",
                        call_id=call.call_id,
                        tool=call.name,
                        arguments=call.arguments,
                    )
                else:
                    try:
                        result = self.tools.invoke(call.name, call.arguments)
                        output = {"ok": True, "result": result}
                        self.audit.record(
                            "tool_completed",
                            call_id=call.call_id,
                            tool=call.name,
                            arguments=call.arguments,
                            result=result,
                        )
                    except Exception as error:
                        output = {"ok": False, "error": type(error).__name__, "message": str(error)}
                        self.audit.record(
                            "tool_failed",
                            call_id=call.call_id,
                            tool=call.name,
                            arguments=call.arguments,
                            error=output,
                        )
                history.append(
                    {
                        "type": "function_call_output",
                        "call_id": call.call_id,
                        "output": json.dumps(output, sort_keys=True),
                    }
                )

        return self._finish("budget_exhausted", "turn budget exhausted", self.budget.max_turns, tool_call_count, started)

    def _finish(self, status: str, message: str, turns: int, tool_calls: int, started: float) -> AgentResult:
        elapsed_ms = round((time.monotonic() - started) * 1000)
        result = AgentResult(status, message, turns, tool_calls, elapsed_ms)
        self.audit.record("run_finished", **result.__dict__)
        return result

