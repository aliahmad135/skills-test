"""REST API. Start: uvicorn api:app --reload"""

from contextlib import asynccontextmanager
from threading import Lock

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from analyst.agent import AnalystAgent
from analyst.config import ConfigError, Settings, load_settings
from analyst.database import SQLToolError
from analyst.llm import LLMError

_sessions: dict[str, AnalystAgent] = {}
_lock = Lock()
_settings: Settings | None = None


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _settings
    try:
        _settings = load_settings()
        _get_agent("default")
    except (ConfigError, SQLToolError) as exc:
        raise RuntimeError(f"Startup failed: {exc}") from exc
    yield
    _sessions.clear()


app = FastAPI(title="Analyst API", version="1.0", lifespan=lifespan)


def _get_agent(session_id: str) -> AnalystAgent:
    assert _settings is not None
    with _lock:
        if session_id not in _sessions:
            _sessions[session_id] = AnalystAgent(_settings)
        return _sessions[session_id]


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1)
    session_id: str = "default"


class SourceModel(BaseModel):
    sql_queries: list[str]
    knowledge: list[str]
    compliance_flags: list[str]


class AskResponse(BaseModel):
    answer: str
    sources: SourceModel


@app.get("/health")
def health():
    agent = _get_agent("default")
    return {
        "status": "ok",
        "provider": _settings.provider,
        "knowledge_indexed": not agent.knowledge_base.is_empty,
    }


@app.post("/reset")
def reset(session_id: str = "default"):
    _get_agent(session_id).reset()
    return {"status": "reset", "session_id": session_id}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest) -> AskResponse:
    agent = _get_agent(req.session_id)
    try:
        resp = agent.ask(req.question)
    except (LLMError, SQLToolError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return AskResponse(
        answer=resp.answer,
        sources=SourceModel(
            sql_queries=[" ".join(q.sql.split()) for q in resp.sql_queries],
            knowledge=[f"{s.source} > {s.section}" for s in resp.knowledge_sources],
            compliance_flags=[f.matched for r in resp.compliance_reports for f in r.findings],
        ),
    )
