from __future__ import annotations

import time
from typing import Any, Callable, Coroutine, Dict, List

from backend.aios_runtime.access_manager import AccessManager
from backend.config import Settings
from backend.schemas.domain import ProvenanceRecord, utc_now_iso

ToolFn = Callable[[Dict[str, Any]], Coroutine[Any, Any, Dict[str, Any]]]


class ToolManager:
    """AIOS ToolManager executing whitelisted real-world tools with provenance stamping."""

    def __init__(
        self,
        settings: Settings,
        access_manager: Optional[AccessManager] = None,
    ) -> None:
        self.settings = settings
        self.access_manager = access_manager or AccessManager()
        self._registry: Dict[str, ToolFn] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        from backend.tools.geo_routing import plan_route_tool, search_poi_tool
        from backend.tools.weather import get_weather_tool
        from backend.tools.web_search import web_search_tool

        self.register("web_search", lambda args: web_search_tool(args, self.settings))
        self.register("get_weather", lambda args: get_weather_tool(args, self.settings))
        self.register("search_poi", lambda args: search_poi_tool(args, self.settings))
        self.register("plan_route", lambda args: plan_route_tool(args, self.settings))

    def register(self, name: str, fn: ToolFn) -> None:
        self._registry[name] = fn

    def list_tools(self) -> List[str]:
        return sorted(self._registry.keys())

    async def execute(
        self,
        agent_name: str,
        tool_name: str,
        arguments: Dict[str, Any],
    ) -> Dict[str, Any]:
        self.access_manager.check_tool_access(agent_name, tool_name)
        if tool_name not in self._registry:
            raise KeyError(f"Unknown AIOS tool: {tool_name}")

        start = time.monotonic()
        raw = await self._registry[tool_name](arguments)
        latency_ms = round((time.monotonic() - start) * 1000.0, 2)

        result = dict(raw)
        if "provenance" not in result:
            result["provenance"] = ProvenanceRecord(
                provider=str(result.get("provider", "curated_fallback")),
                source_title=str(result.get("source_title", tool_name)),
                source_url=result.get("source_url"),
                fetched_at=utc_now_iso(),
            ).model_dump()
        result["tool_latency_ms"] = latency_ms
        return result
