from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


class Settings(BaseModel):
    """Runtime settings loaded from environment variables."""

    aios_mode: Literal["standalone", "native", "auto"] = Field(
        default_factory=lambda: _literal(os.getenv("AIOS_MODE", "standalone"), ("standalone", "native", "auto"), "standalone")  # type: ignore[arg-type]
    )
    aios_kernel_url: str = Field(
        default_factory=lambda: os.getenv("AIOS_KERNEL_URL", "http://localhost:8000")
    )
    llm_provider: Literal["dashscope", "openai", "mock"] = Field(
        default_factory=lambda: _resolve_provider()  # type: ignore[arg-type]
    )
    llm_base_url: str = Field(
        default_factory=lambda: os.getenv(
            "LLM_BASE_URL",
            "https://dashscope.aliyuncs.com/compatible-mode/v1",
        )
    )
    llm_api_key: str = Field(
        default_factory=lambda: (
            os.getenv("DASHSCOPE_API_KEY")
            or os.getenv("QWEN_API_KEY")
            or os.getenv("OPENAI_API_KEY")
            or ""
        )
    )
    coordinator_model: str = Field(
        default_factory=lambda: os.getenv("AIOS_COORDINATOR_MODEL", "qwen-plus")
    )
    specialist_model: str = Field(
        default_factory=lambda: os.getenv("AIOS_SPECIALIST_MODEL", "qwen-flash")
    )
    enable_web_search: bool = Field(
        default_factory=lambda: os.getenv("AIOS_ENABLE_WEB_SEARCH", "true").lower() in {"1", "true", "yes"}
    )
    amap_api_key: Optional[str] = Field(
        default_factory=lambda: os.getenv("AMAP_API_KEY") or None
    )
    tavily_api_key: Optional[str] = Field(
        default_factory=lambda: os.getenv("TAVILY_API_KEY") or None
    )
    app_host: str = Field(default_factory=lambda: os.getenv("APP_HOST", "127.0.0.1"))
    app_port: int = Field(default_factory=lambda: int(os.getenv("APP_PORT", "8000")))
    sqlite_db_path: str = Field(
        default_factory=lambda: os.getenv(
            "SQLITE_DB_PATH", str(ROOT_DIR / "data" / "travel_navigator.db")
        )
    )
    max_negotiation_rounds: int = Field(
        default_factory=lambda: int(os.getenv("MAX_NEGOTIATION_ROUNDS", "5"))
    )
    max_concurrency: int = Field(
        default_factory=lambda: int(os.getenv("AIOS_MAX_CONCURRENCY", "4"))
    )


def _literal(val: str, allowed: tuple[str, ...], default: str) -> str:
    cleaned = (val or "").strip().lower()
    return cleaned if cleaned in allowed else default


def _resolve_provider() -> str:
    explicit = os.getenv("AIOS_LLM_PROVIDER", "").strip().lower()
    if explicit in {"dashscope", "openai", "mock"}:
        return explicit
    if os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY") or os.getenv("OPENAI_API_KEY"):
        return "dashscope"
    return "mock"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
