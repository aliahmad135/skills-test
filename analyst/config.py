import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "sample.db"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"
CHROMA_DIR = DATA_DIR / "chroma"
CHROMA_COLLECTION = "knowledge_base"

SUPPORTED_PROVIDERS = ("openai", "gemini")

DEFAULTS = {
    "openai": {
        "llm_model": "gpt-4o-mini",
        "embedding_model": "text-embedding-3-small",
    },
    "gemini": {
        "llm_model": "gemini-2.5-flash",
        "embedding_model": "gemini-embedding-001",
    },
}


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    provider: str
    api_key: str
    llm_model: str
    embedding_model: str
    max_tool_iterations: int = 6
    sql_row_limit: int = 200


def _resolve_provider() -> str:
    explicit = os.getenv("ANALYST_LLM_PROVIDER", "").strip().lower()
    if explicit:
        if explicit not in SUPPORTED_PROVIDERS:
            raise ConfigError(
                f"ANALYST_LLM_PROVIDER must be openai or gemini, got '{explicit}'"
            )
        return explicit

    has_openai = bool(os.getenv("OPENAI_API_KEY", "").strip())
    has_gemini = bool(os.getenv("GEMINI_API_KEY", "").strip())
    if has_gemini and not has_openai:
        return "gemini"
    if has_openai and not has_gemini:
        return "openai"
    if has_gemini:
        return "gemini"
    return "gemini"


def load_settings(require_api_key: bool = True) -> Settings:
    provider = _resolve_provider()
    env_key = "GEMINI_API_KEY" if provider == "gemini" else "OPENAI_API_KEY"
    api_key = os.getenv(env_key, "").strip()
    defaults = DEFAULTS[provider]

    if require_api_key and not api_key:
        other = "OPENAI_API_KEY" if provider == "gemini" else "GEMINI_API_KEY"
        raise ConfigError(
            f"{env_key} is not set (provider={provider}). "
            f"Copy .env.example to .env and add your key.\n"
            f"Gemini: https://aistudio.google.com/apikey\n"
            f"OpenAI: https://platform.openai.com/api-keys\n"
            f"Or set ANALYST_LLM_PROVIDER and {other}."
        )

    return Settings(
        provider=provider,
        api_key=api_key,
        llm_model=os.getenv("ANALYST_LLM_MODEL", defaults["llm_model"]).strip(),
        embedding_model=os.getenv(
            "ANALYST_EMBEDDING_MODEL", defaults["embedding_model"]
        ).strip(),
    )
