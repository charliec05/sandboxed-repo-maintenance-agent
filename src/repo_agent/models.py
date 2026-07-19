from dataclasses import dataclass, field
from typing import Any, Dict, List, Protocol, Sequence


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: Dict[str, Any]


@dataclass(frozen=True)
class ModelTurn:
    tool_calls: Sequence[ToolCall] = field(default_factory=tuple)
    text: str = ""
    raw_items: Sequence[Dict[str, Any]] = field(default_factory=tuple)


class Model(Protocol):
    def complete(
        self,
        history: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        instructions: str,
    ) -> ModelTurn:
        ...

