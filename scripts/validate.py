"""Smoke tests. Usage:
  python scripts/validate.py --offline   # no API calls
  python scripts/validate.py --live      # hits the LLM
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def check_imports():
    import analyst  # noqa: F401
    import api  # noqa: F401
    return True, "imports ok"


def check_config():
    from analyst.config import ConfigError, load_settings
    try:
        s = load_settings()
    except ConfigError as exc:
        return False, str(exc)
    return True, f"{s.provider} / {s.llm_model}"


def check_db():
    from analyst.config import DB_PATH
    from analyst.database import SQLTool

    if not DB_PATH.exists():
        return False, "run setup-test-database.py first"

    tool = SQLTool(DB_PATH)
    r = tool.run(
        "SELECT ROUND(SUM(d.revenue), 2) FROM daily_sales d "
        "JOIN products p ON p.asin = d.asin "
        "WHERE p.brand = 'TailWag Pet Wellness' "
        "AND d.date BETWEEN '2026-01-01' AND '2026-01-31'"
    )
    val = r.rows[0][0] if r.rows else None
    if val != 214051.17:
        return False, f"unexpected revenue: {val}"
    return True, f"TailWag Jan 2026 = ${val:,.2f}"


def check_sql_guard():
    from analyst.config import DB_PATH
    from analyst.database import SQLTool, SQLToolError
    try:
        SQLTool(DB_PATH).run("DELETE FROM products")
        return False, "DELETE should be blocked"
    except SQLToolError:
        return True, "read-only enforced"


def check_compliance():
    from analyst.compliance import scan_text
    bad = scan_text("Treats joint pain")
    good = scan_text("Supports joint comfort")
    if bad.is_compliant or not good.is_compliant:
        return False, "scanner logic broken"
    return True, "compliance ok"


def check_index():
    from analyst.config import CHROMA_DIR, CHROMA_COLLECTION, KNOWLEDGE_DIR
    from analyst.knowledge.chunker import chunk_markdown

    files = list(KNOWLEDGE_DIR.glob("*.md"))
    n = sum(len(chunk_markdown(f.read_text(encoding="utf-8"), f.name)) for f in files)
    if n != 42:
        return False, f"expected 42 chunks, got {n}"
    if not CHROMA_DIR.exists():
        return False, "run ingest_knowledge.py"

    import chromadb
    from chromadb.config import Settings as ChromaSettings

    client = chromadb.PersistentClient(
        path=str(CHROMA_DIR),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    count = client.get_collection(CHROMA_COLLECTION).count()
    if count != 42:
        return False, f"chroma has {count} chunks, re-ingest"
    return True, f"{count} chunks indexed"


def run_offline():
    checks = [
        ("imports", check_imports),
        ("config", check_config),
        ("database", check_db),
        ("sql guard", check_sql_guard),
        ("compliance", check_compliance),
        ("knowledge index", check_index),
    ]
    print("\nOffline checks\n")
    ok = True
    for name, fn in checks:
        passed, msg = fn()
        print(f"  {'OK' if passed else 'FAIL'}  {name}: {msg}")
        ok = ok and passed
    print()
    return ok


LIVE_PROMPTS = [
    ("data", "What was TailWag's total revenue in January 2026?", {"sql"}),
    ("knowledge", "What should I do when S&S cancellation rate hits 3%?", {"knowledge"}),
    ("compliance", 'Review: "Treats hip and joint pain in dogs." Compliant?', {"compliance"}),
    ("hybrid", "TailWag Calming Treats churn spiked in September 2025 — what happened and what do we do?", {"sql", "knowledge"}),
]


def _looks_ok(resp, need):
    has_sql = bool(resp.sql_queries)
    has_kb = bool(resp.knowledge_sources)
    has_cmp = bool(resp.compliance_reports)
    problems = []
    if "sql" in need and not has_sql:
        problems.append("no sql")
    if "knowledge" in need and not has_kb:
        problems.append("no docs")
    if "compliance" in need and not has_cmp:
        problems.append("no compliance scan")
    return not problems, ", ".join(problems) or "sources look good"


def run_live():
    from analyst.agent import AnalystAgent
    from analyst.config import load_settings
    from analyst.llm import LLMError

    print("\nLive checks (uses API)\n")
    agent = AnalystAgent(load_settings())
    ok = True
    for kind, prompt, need in LIVE_PROMPTS:
        print(f"  [{kind}] {prompt[:60]}...")
        try:
            resp = agent.ask(prompt)
            passed, msg = _looks_ok(resp, need)
            print(f"        {'OK' if passed else 'WARN'}  {msg}")
            ok = ok and passed
        except LLMError as exc:
            print(f"        FAIL  {exc}")
            ok = False
        time.sleep(2)
    print()
    return ok


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--offline", action="store_true")
    p.add_argument("--live", action="store_true")
    args = p.parse_args()
    if not args.offline and not args.live:
        args.offline = True

    ok = True
    if args.offline:
        ok = run_offline() and ok
    if args.live:
        ok = run_live() and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
