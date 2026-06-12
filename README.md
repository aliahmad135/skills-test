# Agentic Analyst

Ask questions in plain English — get answers pulled from a SQLite sales database and markdown knowledge docs (SOPs, compliance, brand voice, competitive notes).

Built for the Stonecutter skills test: data questions, knowledge questions, hybrid questions, and compliance reviews, all through one CLI/API.

See [TESTING.md](TESTING.md) for stack details and test prompts.

## Quick start

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

copy .env.example .env
# add GEMINI_API_KEY (free: https://aistudio.google.com/apikey)

python setup-test-database.py
python scripts/ingest_knowledge.py

.\run.ps1                  # interactive CLI
.\run.ps1 "your question"  # one-shot
```

On Windows, use the venv python — system `python` won't have the deps installed.

## How it works

The LLM gets three tools and picks what it needs:

- **query_database** — read-only SQLite (sales, ads, subscriptions)
- **search_knowledge** — ChromaDB vector search over the markdown docs
- **check_compliance** — regex scan for restricted Amazon listing language

No separate "router" — hybrid questions just call multiple tools in one turn.

Default models (Gemini): `gemini-2.5-flash` + `gemini-embedding-001`. OpenAI also works — set `ANALYST_LLM_PROVIDER=openai` in `.env`.

## API

```powershell
.\.venv\Scripts\uvicorn.exe api:app --reload
```

```bash
curl http://127.0.0.1:8000/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "What was TailWag revenue in January 2026?"}'
```

Docs at http://127.0.0.1:8000/docs. Pass `session_id` for follow-up context.

## Config (.env)

| Variable | Notes |
|----------|-------|
| `ANALYST_LLM_PROVIDER` | `gemini` or `openai` |
| `GEMINI_API_KEY` | Google AI Studio key |
| `OPENAI_API_KEY` | if using OpenAI |
| `ANALYST_LLM_MODEL` | override chat model |
| `ANALYST_EMBEDDING_MODEL` | override embedding model |

Re-run `ingest_knowledge.py` if you switch providers (different embedding sizes).

## Validation

```powershell
.\.venv\Scripts\python.exe scripts/validate.py --offline
.\.venv\Scripts\python.exe scripts/validate.py --live
```

## Layout

```
analyst/           core package (agent, sql, rag, compliance)
cli.py             CLI
api.py             FastAPI
scripts/           ingest + validate
data/knowledge/    source markdown (committed)
data/sample.db     generated — not committed
data/chroma/       generated — not committed
setup-test-database.py
```
