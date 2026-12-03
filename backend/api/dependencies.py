from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from backend.aios_runtime.kernel import AIOSRuntime
from backend.aios_runtime.llm_providers import BaseLLMProvider
from backend.config import Settings, get_settings
from backend.orchestrator.engine import BlackboardOrchestrator
from backend.storage.sqlite_store import SQLiteStore


@dataclass
class AppContainer:
    settings: Settings
    runtime: AIOSRuntime
    orchestrator: BlackboardOrchestrator
    store: SQLiteStore


def build_container(
    settings: Optional[Settings] = None,
    llm_provider: Optional[BaseLLMProvider] = None,
) -> AppContainer:
    cfg = settings or get_settings()
    runtime = AIOSRuntime(cfg, llm_provider=llm_provider)
    orchestrator = BlackboardOrchestrator(runtime)
    store = SQLiteStore(cfg.sqlite_db_path)
    return AppContainer(
        settings=cfg,
        runtime=runtime,
        orchestrator=orchestrator,
        store=store,
    )
