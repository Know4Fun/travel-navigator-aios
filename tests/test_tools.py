from __future__ import annotations

import pytest

from backend.aios_runtime.access_manager import AccessPolicyError
from backend.config import Settings
from backend.tools.base import ToolManager


@pytest.mark.asyncio
async def test_tools_fallback_and_attach_provenance() -> None:
    settings = Settings(llm_provider="mock", llm_api_key="")
    tm = ToolManager(settings=settings)

    w = await tm.execute("AttractionScout", "get_weather", {"city": "大理", "days": 3})
    assert w["provider"] == "curated_fallback"
    assert w["provenance"]["provider"] == "curated_fallback"

    poi = await tm.execute("FoodScout", "search_poi", {"city": "大同", "category": "dining"})
    assert len(poi["pois"]) >= 2
    assert "provenance" in poi

    route = await tm.execute(
        "TransportScout",
        "plan_route",
        {"origin_lat": 39.9042, "origin_lng": 116.4074, "dest_lat": 39.9990, "dest_lng": 116.2755},
    )
    assert route["distance_km"] > 0
    assert route["duration_minutes"] >= 5


@pytest.mark.asyncio
async def test_tool_manager_enforces_whitelist() -> None:
    settings = Settings(llm_provider="mock", llm_api_key="")
    tm = ToolManager(settings=settings)
    with pytest.raises(AccessPolicyError):
        await tm.execute("ItineraryNarrator", "web_search", {"query": "北京景点"})
