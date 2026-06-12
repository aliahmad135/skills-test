import json
from dataclasses import dataclass, field
from datetime import date

from .compliance import ComplianceReport, scan_text
from .config import CHROMA_COLLECTION, CHROMA_DIR, DB_PATH, KNOWLEDGE_DIR, Settings
from .database import SQLResult, SQLTool, SQLToolError
from .knowledge import KnowledgeBase, RetrievedChunk
from .llm import LLMClient, tool_call_ref
from .prompts import build_system_prompt

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "query_database",
            "description": (
                "Run a read-only SQLite SELECT against the warehouse. "
                "Use for sales, ads, subscriptions, customers, trends."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {"type": "string", "description": "Single SELECT/WITH statement."},
                },
                "required": ["sql"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": (
                "Search SOPs, compliance guide, brand voice, competitive docs."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "k": {"type": "integer", "description": "Chunks to retrieve (default 4)."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_compliance",
            "description": "Scan listing copy for prohibited disease claims / verbs.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "Exact copy to review."},
                },
                "required": ["text"],
            },
        },
    },
]


@dataclass
class AgentResponse:
    answer: str
    sql_queries: list[SQLResult] = field(default_factory=list)
    knowledge_sources: list[RetrievedChunk] = field(default_factory=list)
    compliance_reports: list[ComplianceReport] = field(default_factory=list)


class AnalystAgent:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._llm = LLMClient(settings)
        self._sql = SQLTool(DB_PATH, row_limit=settings.sql_row_limit)
        self._kb = KnowledgeBase(self._llm, CHROMA_DIR, CHROMA_COLLECTION)

        docs = sorted(p.name for p in KNOWLEDGE_DIR.glob("*.md"))
        prompt = build_system_prompt(
            schema=self._sql.describe_schema(),
            sample_values=self._sql.sample_values(),
            knowledge_docs=docs,
            today=date.today(),
        )
        self._messages: list[dict] = [{"role": "system", "content": prompt}]

    @property
    def knowledge_base(self) -> KnowledgeBase:
        return self._kb

    def reset(self) -> None:
        self._messages = self._messages[:1]

    def ask(self, question: str) -> AgentResponse:
        response = AgentResponse(answer="")
        self._messages.append({"role": "user", "content": question})

        for _ in range(self._settings.max_tool_iterations):
            message = self._llm.chat(self._messages, tools=TOOLS)
            self._messages.append(self._serialize_assistant(message))

            if not message.tool_calls:
                response.answer = (message.content or "").strip()
                break

            for call in message.tool_calls:
                result = self._dispatch_tool(tool_call_ref(call), response)
                self._messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": result}
                )
        else:
            response.answer = (
                "Couldn't finish within the step limit — try a narrower question."
            )

        self._trim_history()
        return response

    def _dispatch_tool(self, call, response: AgentResponse) -> str:
        try:
            args = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError:
            return "ERROR: invalid JSON in tool arguments."

        name = call.function.name
        if name == "query_database":
            return self._run_sql(args.get("sql", ""), response)
        if name == "search_knowledge":
            return self._search(args.get("query", ""), int(args.get("k", 4) or 4), response)
        if name == "check_compliance":
            return self._check_copy(args.get("text", ""), response)
        return f"ERROR: unknown tool '{name}'"

    def _run_sql(self, sql: str, response: AgentResponse) -> str:
        try:
            result = self._sql.run(sql)
        except SQLToolError as exc:
            return f"{exc}\nFix the SQL and try again."
        response.sql_queries.append(result)
        return f"Query OK ({result.row_count} rows).\n{result.to_markdown()}"

    def _search(self, query: str, k: int, response: AgentResponse) -> str:
        if not query.strip():
            return "ERROR: empty search query."
        try:
            hits = self._kb.search(query, k=max(1, min(k, 8)))
        except Exception as exc:
            return f"ERROR during knowledge search: {exc}"
        if not hits:
            return "No chunks found. Run: python scripts/ingest_knowledge.py"

        seen = {(s.source, s.section) for s in response.knowledge_sources}
        for hit in hits:
            if (hit.source, hit.section) not in seen:
                response.knowledge_sources.append(hit)
                seen.add((hit.source, hit.section))

        blocks = [f"[Source: {h.source} — {h.section}]\n{h.text}" for h in hits]
        return "\n\n---\n\n".join(blocks)

    def _check_copy(self, text: str, response: AgentResponse) -> str:
        if not text.strip():
            return "ERROR: no text to review."
        report = scan_text(text)
        response.compliance_reports.append(report)
        return report.to_summary()

    def _serialize_assistant(self, message) -> dict:
        out: dict = {"role": "assistant", "content": message.content}
        if message.tool_calls:
            out["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": tc.arguments},
                }
                for tc in message.tool_calls
            ]
        return out

    def _trim_history(self, max_messages: int = 24) -> None:
        if len(self._messages) <= max_messages:
            return
        system, rest = self._messages[0], self._messages[1:]
        rest = rest[-(max_messages - 1) :]
        # don't leave a tool message without its matching assistant turn
        while rest and rest[0].get("role") == "tool":
            rest.pop(0)
        self._messages = [system] + rest
