---
status: accepted
---

# Tiered Zero-Key Tool Routing with Optional Commercial Upgrades

Original competition documents referenced Bing Search API v7 (now deprecated) and AMap SDK, while local setups often only hold a DashScope (`QWEN_API_KEY`) key. We decided to route AIOS `ToolManager` calls through a tiered fallback chain: `web_search` uses DashScope OpenAI-compatible native search (`extra_body={"enable_search": True}`) with optional `TAVILY_API_KEY`; `get_weather` uses free zero-key Open-Meteo (upgrading to AMap weather for Chinese cities when `AMAP_API_KEY` is present); `search_poi` and `plan_route` prefer `AMAP_API_KEY` when configured, falling back to free OpenStreetMap Nominatim + OSRM and finally to a built-in curated city POI/coordinate dataset.

## Considered Options

- **Commercial APIs only (AMap + Tavily/Bing)**: Highest domestic POI fidelity, but fails out-of-the-box for any user without multiple paid keys.
- **Offline mock dataset only**: Predictable latency, but loses live real-world grounding and weakens hallucination reduction.

## Consequences

- Every tool call records its actual `source` provider and `fetched_at` timestamp inside the returned **EvidenceBundle** for auditing and **ReviewGate** verification.
- End-to-end live planning and map rendering work immediately using only `QWEN_API_KEY`, while tests can force deterministic offline fixtures without network access.
