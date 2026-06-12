import json
import time
import uuid
from abc import ABC, abstractmethod
from types import SimpleNamespace
from typing import Any, Iterable

from .config import Settings
from .llm_types import ChatMessage, ChatToolCall, LLMError


class BaseLLMProvider(ABC):
    def __init__(self, settings: Settings, max_retries: int = 3) -> None:
        self._settings = settings
        self._max_retries = max_retries

    @property
    def model(self) -> str:
        return self._settings.llm_model

    @abstractmethod
    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
    ) -> ChatMessage: ...

    @abstractmethod
    def embed(self, texts: Iterable[str]) -> list[list[float]]: ...


class OpenAIProvider(BaseLLMProvider):
    def __init__(self, settings: Settings, max_retries: int = 3) -> None:
        super().__init__(settings, max_retries)
        from openai import OpenAI

        self._client = OpenAI(api_key=settings.api_key, timeout=60.0)

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
    ) -> ChatMessage:
        from openai import APIConnectionError, APIError, APITimeoutError, RateLimitError

        retryable = (APIConnectionError, APITimeoutError, RateLimitError)
        kwargs: dict[str, Any] = {
            "model": self._settings.llm_model,
            "messages": messages,
            "temperature": temperature,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        raw = self._retry(lambda: self._client.chat.completions.create(**kwargs), retryable, "OpenAI")
        msg = raw.choices[0].message
        calls = [
            ChatToolCall(id=tc.id, name=tc.function.name, arguments=tc.function.arguments or "{}")
            for tc in (msg.tool_calls or [])
        ]
        return ChatMessage(content=msg.content, tool_calls=calls)

    def embed(self, texts: Iterable[str]) -> list[list[float]]:
        from openai import APIConnectionError, APITimeoutError, RateLimitError

        batch = list(texts)
        if not batch:
            return []
        resp = self._retry(
            lambda: self._client.embeddings.create(
                model=self._settings.embedding_model, input=batch
            ),
            (APIConnectionError, APITimeoutError, RateLimitError),
            "OpenAI",
        )
        return [item.embedding for item in resp.data]

    def _retry(self, call, retryable: tuple, label: str):
        last = None
        for attempt in range(self._max_retries):
            try:
                return call()
            except retryable as exc:
                last = exc
                if attempt < self._max_retries - 1:
                    time.sleep(2**attempt)
            except Exception as exc:
                from openai import APIError
                if isinstance(exc, APIError):
                    raise LLMError(f"{label} API error: {exc}") from exc
                raise
        raise LLMError(f"{label} failed after {self._max_retries} tries: {last}")


class GeminiProvider(BaseLLMProvider):
    def __init__(self, settings: Settings, max_retries: int = 3) -> None:
        super().__init__(settings, max_retries)
        from google import genai

        self._client = genai.Client(api_key=settings.api_key)

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.0,
    ) -> ChatMessage:
        from google.genai import types

        system = next((m.get("content") for m in messages if m.get("role") == "system"), None)
        config = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system,
            tools=self._to_gemini_tools(tools) if tools else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        resp = self._retry(
            lambda: self._client.models.generate_content(
                model=self._settings.llm_model,
                contents=self._to_gemini_contents(messages),
                config=config,
            )
        )
        return self._parse(resp)

    def embed(self, texts: Iterable[str]) -> list[list[float]]:
        batch = list(texts)
        if not batch:
            return []
        resp = self._retry(
            lambda: self._client.models.embed_content(
                model=self._settings.embedding_model, contents=batch
            )
        )
        return [e.values for e in (getattr(resp, "embeddings", None) or [])]

    def _to_gemini_tools(self, openai_tools: list[dict[str, Any]]) -> list[Any]:
        from google.genai import types

        decls = []
        for tool in openai_tools:
            fn = tool.get("function", {})
            decls.append(
                types.FunctionDeclaration(
                    name=fn["name"],
                    description=fn.get("description", ""),
                    parameters_json_schema=fn.get("parameters", {}),
                )
            )
        return [types.Tool(function_declarations=decls)]

    def _to_gemini_contents(self, messages: list[dict[str, Any]]) -> list[Any]:
        from google.genai import types

        out: list[Any] = []
        i = 0
        while i < len(messages):
            msg = messages[i]
            role = msg.get("role")

            if role == "system":
                i += 1
                continue
            if role == "user":
                out.append(
                    types.Content(
                        role="user",
                        parts=[types.Part.from_text(text=msg.get("content", ""))],
                    )
                )
                i += 1
                continue
            if role == "assistant":
                parts = []
                if msg.get("content"):
                    parts.append(types.Part.from_text(text=msg["content"]))
                tool_calls = msg.get("tool_calls") or []
                for tc in tool_calls:
                    fn = tc.get("function", {})
                    parts.append(
                        types.Part(
                            function_call=types.FunctionCall(
                                name=fn["name"],
                                args=json.loads(fn.get("arguments") or "{}"),
                            )
                        )
                    )
                if parts:
                    out.append(types.Content(role="model", parts=parts))
                i += 1

                if tool_calls:
                    id_to_name = {tc["id"]: tc["function"]["name"] for tc in tool_calls}
                    tool_parts = []
                    while i < len(messages) and messages[i].get("role") == "tool":
                        tid = messages[i].get("tool_call_id", "")
                        tool_parts.append(
                            types.Part.from_function_response(
                                name=id_to_name.get(tid, "unknown"),
                                response={"result": messages[i].get("content", "")},
                            )
                        )
                        i += 1
                    if tool_parts:
                        out.append(types.Content(role="tool", parts=tool_parts))
                continue
            i += 1
        return out

    def _parse(self, response) -> ChatMessage:
        calls: list[ChatToolCall] = []
        text_bits: list[str] = []

        candidate = (response.candidates or [None])[0]
        for part in getattr(getattr(candidate, "content", None), "parts", None) or []:
            if getattr(part, "text", None):
                text_bits.append(part.text)
            fc = getattr(part, "function_call", None)
            if fc:
                calls.append(
                    ChatToolCall(
                        id=getattr(fc, "id", None) or str(uuid.uuid4()),
                        name=getattr(fc, "name", "unknown"),
                        arguments=json.dumps(getattr(fc, "args", None) or {}),
                    )
                )

        if not calls:
            for fc in response.function_calls or []:
                call = getattr(fc, "function_call", fc)
                calls.append(
                    ChatToolCall(
                        id=getattr(fc, "id", None) or str(uuid.uuid4()),
                        name=getattr(call, "name", None) or getattr(fc, "name", "unknown"),
                        arguments=json.dumps(getattr(call, "args", None) or getattr(fc, "args", {}) or {}),
                    )
                )

        return ChatMessage(
            content="\n".join(text_bits) if text_bits else None,
            tool_calls=calls,
        )

    def _retry(self, call):
        last = None
        for attempt in range(self._max_retries):
            try:
                return call()
            except (ConnectionError, TimeoutError, OSError) as exc:
                last = exc
                if attempt < self._max_retries - 1:
                    time.sleep(2**attempt)
            except Exception as exc:
                err = str(exc).lower()
                if any(x in err for x in ("429", "503", "rate", "resource_exhausted", "unavailable")):
                    last = exc
                    if attempt < self._max_retries - 1:
                        time.sleep(2**attempt)
                    continue
                raise LLMError(f"Gemini API error: {exc}") from exc
        raise LLMError(f"Gemini failed after {self._max_retries} tries: {last}")


def create_provider(settings: Settings) -> BaseLLMProvider:
    if settings.provider == "gemini":
        return GeminiProvider(settings)
    return OpenAIProvider(settings)


def tool_call_ref(call: ChatToolCall) -> SimpleNamespace:
    return SimpleNamespace(
        id=call.id,
        function=SimpleNamespace(name=call.name, arguments=call.arguments),
    )
