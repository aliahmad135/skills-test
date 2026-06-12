from typing import Any, Iterable

from .config import Settings
from .llm_types import ChatMessage, LLMError
from .providers import create_provider, tool_call_ref

__all__ = ["LLMClient", "LLMError", "ChatMessage", "tool_call_ref"]


class LLMClient:
    def __init__(self, settings: Settings, max_retries: int = 3) -> None:
        self._settings = settings
        self._provider = create_provider(settings)

    @property
    def model(self) -> str:
        return self._provider.model

    @property
    def provider(self) -> str:
        return self._settings.provider

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
    ) -> ChatMessage:
        return self._provider.chat(messages, tools=tools, temperature=temperature)

    def embed(self, texts: Iterable[str]) -> list[list[float]]:
        return self._provider.embed(texts)
