from dataclasses import dataclass, field
from typing import Any


class LLMError(RuntimeError):
    pass


@dataclass
class ChatToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class ChatMessage:
    content: str | None
    tool_calls: list[ChatToolCall] = field(default_factory=list)


@dataclass
class ToolCallRef:
    id: str
    function: Any
