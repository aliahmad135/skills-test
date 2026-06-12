# Testing & stack reference

Personal notes on what's in the repo and how to verify it works.

## Stack

| Piece | What we use |
|-------|-------------|
| Language | Python 3.10+ |
| LLM | Gemini 2.5 Flash (default) or GPT-4o mini |
| Embeddings | gemini-embedding-001 or text-embedding-3-small |
| Vector DB | ChromaDB (local, `data/chroma/`) |
| Database | SQLite (`data/sample.db`) |
| API | FastAPI + Uvicorn |
| CLI | Rich |

**Python packages:** `google-genai`, `openai`, `chromadb`, `python-dotenv`, `rich`, `fastapi`, `uvicorn`

## Data

**Brands:** PureVita Supplements, GlowHaven Skincare, TailWag Pet Wellness  
**Dates:** 2025-01-01 through 2026-02-28

**Tables:** `products`, `daily_sales`, `advertising`, `subscriptions`, `customer_metrics`

**Docs in `data/knowledge/`:**
- `sop-subscribe-and-save-management.md`
- `compliance-amazon-restricted-language.md`
- `brand-voice-guide-tailwag.md`
- `competitive-analysis-pet-supplements.md`

**Known scenarios in the fake data:**
- TailWag Calming Treats (`B0A3TAILWAG02`) — S&S churn spike Sep–Oct 2025
- GlowHaven Retinol Night Cream (`B0A2GLOWHAVN2`) — buy box drops from Oct 2025

## Setup check

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python setup-test-database.py
python scripts/ingest_knowledge.py    # should say 42 chunks
python scripts/validate.py --offline  # all OK
```

## What to look for in answers

Good response:
- Specific numbers for data Qs (not vague)
- **sources** block at the bottom — SQL query and/or doc names
- Hybrid Qs use both
- Compliance Qs say COMPLIANT / NON-COMPLIANT with a reason

Bad response:
- No sources section
- Made-up numbers (spot-check with SQL below)
- `ModuleNotFoundError` → forgot to use `.venv`

## Spot-check SQL

TailWag Jan 2026 revenue should be **$214,051.17**:

```powershell
.\.venv\Scripts\python.exe -c "
import sqlite3
c = sqlite3.connect('data/sample.db')
print(c.execute('''
  SELECT ROUND(SUM(d.revenue),2) FROM daily_sales d
  JOIN products p ON p.asin=d.asin
  WHERE p.brand=\"TailWag Pet Wellness\"
  AND d.date BETWEEN \"2026-01-01\" AND \"2026-01-31\"
''').fetchone()[0])
"
```

## Test prompts

Copy into `.\run.ps1 "..."` or the interactive CLI.

### Data (SQL)

```
What was TailWag's total revenue in January 2026?
What was PureVita's total revenue in January 2026?
Which brand had the highest advertising spend in Q4 2025?
Show me GlowHaven's top 3 products by units sold in 2025.
Compare TailWag revenue in January 2026 vs December 2025.
How many subscribers cancelled for TailWag Calming Treats on September 1, 2025?
What's the average buy box % for GlowHaven Retinol Night Cream since October 2025?
```

### Knowledge (docs only)

```
What should I do when the S&S cancellation rate hits 3%?
What are the S&S green/yellow/red benchmarks?
What's TailWag's brand voice?
What words should TailWag avoid in listings?
Who are the main pet supplement competitors and their weaknesses?
What S&S discount for a $25 product?
What FDA disclaimer goes on supplement listings?
```

### Compliance

```
Review this bullet: "Treats hip and joint pain in dogs of all ages." Compliant?
Review: "Supports hip and joint comfort and flexibility in dogs." Compliant?
Review: "Cures dog anxiety and prevents seizures." Compliant?
Is it OK to say "treats joint pain" on a dog supplement listing?
```

### Hybrid (data + docs)

```
TailWag Calming Treats had a subscription churn spike in September 2025. What happened and what should we do?
GlowHaven Retinol Night Cream buy box dropped from October 2025 — how bad and why?
TailWag Calming Treats churn spiked Sep 2025. Per the SOP, likely cause and next steps?
```

### Follow-up memory (interactive CLI only)

```
1. What was TailWag's total revenue in January 2026?
2. How does that compare to the month before?
3. Which product drove the most of that?
```

Then `:reset` and ask "what about the month before?" — it should not remember.

## Automated tests

```powershell
python scripts/validate.py --offline   # free
python scripts/validate.py --live      # 4 prompts, uses API
python scripts/validate.py --offline --live
```

## API smoke test

```powershell
.\.venv\Scripts\uvicorn.exe api:app --reload
```

Another terminal:

```powershell
curl http://127.0.0.1:8000/health
curl -X POST http://127.0.0.1:8000/ask -H "Content-Type: application/json" -d "{\"question\": \"What is TailWag brand voice?\"}"
```

## Common issues

| Problem | Fix |
|---------|-----|
| `No module named 'rich'` | Use `.\run.ps1` or activate `.venv` |
| `GEMINI_API_KEY is not set` | Save `.env` after editing |
| 429 on gemini-2.0-flash | Use gemini-2.5-flash (already the default) |
| 503 from Google | Wait and retry |
| Weak knowledge answers | Re-run `ingest_knowledge.py` |
| Switched OpenAI ↔ Gemini | Re-ingest (embedding dims differ) |

## Demo video checklist

1. Show `.env` exists (hide the key)
2. One data question
3. One knowledge question
4. One hybrid question
5. One compliance review
6. Quick architecture: LLM + 3 tools + sources
