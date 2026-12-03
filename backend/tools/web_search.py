from __future__ import annotations

from typing import Any, Dict, List

import httpx
from openai import AsyncOpenAI

from backend.config import Settings
from backend.schemas.domain import ProvenanceRecord, utc_now_iso
from backend.tools.curated_data import CURATED_ATTRACTIONS, CURATED_DINING, CURATED_STAYS


async def web_search_tool(arguments: Dict[str, Any], settings: Settings) -> Dict[str, Any]:
    """Tiered live web search: DashScope native enable_search -> Tavily -> curated KB."""
    query = str(arguments.get("query", "")).strip()
    city = str(arguments.get("city", "")).strip()
    allow_live = bool(arguments.get("allow_live", settings.llm_provider != "mock"))

    if not query:
        return {"query": query, "summary": "", "results": [], "provider": "curated_fallback"}

    # Tier 1: DashScope native search using QWEN_API_KEY / DASHSCOPE_API_KEY
    if allow_live and settings.enable_web_search and settings.llm_api_key and "dashscope" in settings.llm_base_url.lower():
        try:
            client = AsyncOpenAI(
                api_key=settings.llm_api_key,
                base_url=settings.llm_base_url,
                timeout=25.0,
            )
            completion = await client.chat.completions.create(
                model=settings.specialist_model,
                messages=[
                    {
                        "role": "system",
                        "content": "你是实时旅行信息检索助手。请基于联网检索结果返回精炼、真实的客观信息（营业时间、票价、口碑店名、交通提示），不超过250字。",
                    },
                    {"role": "user", "content": query},
                ],
                temperature=0.2,
                max_tokens=450,
                extra_body={
                    "enable_search": True,
                    "search_options": {"enable_source": True},
                },
            )
            content = completion.choices[0].message.content if completion.choices else ""
            raw = completion.model_dump() if hasattr(completion, "model_dump") else {}
            search_info = raw.get("search_info") or {}
            citations: List[Dict[str, Any]] = []
            if isinstance(search_info, dict):
                for item in (search_info.get("search_results") or [])[:5]:
                    if isinstance(item, dict):
                        citations.append(
                            {
                                "title": item.get("title", ""),
                                "url": item.get("url", ""),
                            }
                        )
            first_url = citations[0]["url"] if citations else None
            first_title = citations[0]["title"] if citations else f"DashScope 联网检索: {query[:36]}"
            return {
                "query": query,
                "summary": content or "",
                "results": citations,
                "provider": "dashscope_search",
                "source_title": first_title,
                "source_url": first_url,
                "provenance": ProvenanceRecord(
                    provider="dashscope_search",
                    source_title=first_title,
                    source_url=first_url,
                    fetched_at=utc_now_iso(),
                    confidence=0.92,
                ).model_dump(),
            }
        except Exception:
            pass

    # Tier 2: Optional Tavily search
    if allow_live and settings.tavily_api_key:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": settings.tavily_api_key,
                        "query": query,
                        "max_results": 5,
                        "include_answer": True,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
            results = [
                {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")}
                for r in (data.get("results") or [])[:5]
            ]
            first_url = results[0]["url"] if results else None
            return {
                "query": query,
                "summary": data.get("answer") or " ".join(r["snippet"] for r in results[:2]),
                "results": results,
                "provider": "tavily",
                "provenance": ProvenanceRecord(
                    provider="tavily",
                    source_title=results[0]["title"] if results else query,
                    source_url=first_url,
                    fetched_at=utc_now_iso(),
                    confidence=0.9,
                ).model_dump(),
            }
        except Exception:
            pass

    # Tier 3: Curated knowledge fallback
    snippets: List[str] = []
    for store in (CURATED_ATTRACTIONS, CURATED_DINING, CURATED_STAYS):
        if city and city in store:
            for item in store[city][:3]:
                snippets.append(f"{item['name']}（参考¥{item['cost_cny']}）：{item['description']}")
    summary = "；".join(snippets[:4]) if snippets else f"基于精选旅行知识库匹配「{query}」的常规旅游信息。"
    return {
        "query": query,
        "summary": summary,
        "results": [{"title": f"{city or '精选'}旅行知识条目", "snippet": summary}],
        "provider": "curated_fallback",
        "provenance": ProvenanceRecord(
            provider="curated_fallback",
            source_title=f"内置精选城市库 ({city or '通用'})",
            fetched_at=utc_now_iso(),
            confidence=0.78,
        ).model_dump(),
    }
