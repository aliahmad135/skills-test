import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analyst.config import CHROMA_COLLECTION, CHROMA_DIR, KNOWLEDGE_DIR, ConfigError, load_settings
from analyst.knowledge import KnowledgeBase
from analyst.llm import LLMClient


def main() -> int:
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 1

    print(f"{settings.provider} / {settings.embedding_model}")
    llm = LLMClient(settings)
    kb = KnowledgeBase(llm, CHROMA_DIR, CHROMA_COLLECTION)

    try:
        n = kb.ingest_directory(KNOWLEDGE_DIR)
    except Exception as exc:
        print(f"Failed: {exc}", file=sys.stderr)
        return 1

    print(f"Indexed {n} chunks → {CHROMA_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
