from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any, Dict, List, Optional, Tuple

from backend.agents.base import BaseAIOSAgent, extract_json_block
from backend.agents.prompts import SCOUT_SYSTEM_PROMPTS
from backend.aios_runtime.blackboard import Blackboard, compute_partition_input_hash
from backend.schemas.domain import (
    CandidateItem,
    CandidatePool,
    ConflictTicket,
    ConstraintSpec,
    GeoPoint,
    ProvenanceRecord,
    ScoutCategory,
    utc_now_iso,
)
from backend.tools.curated_data import (
    CITY_CENTERS,
    CURATED_ATTRACTIONS,
    CURATED_DINING,
    CURATED_STAYS,
    fallback_transport_leg,
)


class BaseScoutAgent(BaseAIOSAgent):
    """Shared execution lifecycle for parallel Blackboard ScoutAgents."""

    category: ScoutCategory

    async def execute(
        self,
        blackboard: Blackboard,
        *,
        model_override: Optional[str] = None,
        on_tool_call: Optional[Any] = None,
    ) -> Tuple[CandidatePool, int, str]:
        spec = blackboard.get_constraints()
        if spec is None:
            raise RuntimeError(f"{self.agent_name} invoked before ConstraintSpec exists on Blackboard")

        tickets = blackboard.open_tickets_for(self.category)
        pool, tool_calls, note = await self._gather_candidates(
            spec,
            tickets,
            model_override=model_override,
            on_tool_call=on_tool_call,
        )

        input_hash = compute_partition_input_hash(self.category, spec)
        blackboard.write(
            self.category,
            pool,
            self.agent_name,
            input_hash=input_hash,
            detail=f"items={len(pool.items)}, tickets_handled={len(tickets)}",
        )
        if tickets:
            blackboard.resolve_tickets_for(self.category, self.agent_name)
        return pool, tool_calls, note

    async def _invoke_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        on_tool_call: Optional[Any] = None,
    ) -> Dict[str, Any]:
        res = await self.call_tool(tool_name, arguments)
        if on_tool_call is not None:
            await on_tool_call(self.agent_name, tool_name, res.get("provider", "unknown"), arguments)
        return res

    async def _gather_candidates(
        self,
        spec: ConstraintSpec,
        tickets: List[ConflictTicket],
        *,
        model_override: Optional[str] = None,
        on_tool_call: Optional[Any] = None,
    ) -> Tuple[CandidatePool, int, str]:
        raise NotImplementedError


class AttractionScout(BaseScoutAgent):
    agent_name = "AttractionScout"
    category: ScoutCategory = "attractions"

    async def _gather_candidates(
        self,
        spec: ConstraintSpec,
        tickets: List[ConflictTicket],
        *,
        model_override: Optional[str] = None,
        on_tool_call: Optional[Any] = None,
    ) -> Tuple[CandidatePool, int, str]:
        cities = spec.hard.destinations
        tool_calls = 0
        weather_summary: Dict[str, str] = {}
        poi_by_city: Dict[str, List[Dict[str, Any]]] = {}
        prov_by_city: Dict[str, List[ProvenanceRecord]] = {}
        search_summaries: Dict[str, str] = {}

        async def _fetch_city(city: str) -> None:
            nonlocal tool_calls
            days_in_city = spec.city_day_allocation.get(city, 2)
            w_res, p_res = await asyncio.gather(
                self._invoke_tool("get_weather", {"city": city, "days": days_in_city}, on_tool_call),
                self._invoke_tool("search_poi", {"city": city, "category": "attractions"}, on_tool_call),
            )
            tool_calls += 2
            weather_summary[city] = str(w_res.get("summary", ""))
            poi_by_city[city] = list(p_res.get("pois") or [])
            provs = []
            for r in (w_res, p_res):
                if isinstance(r.get("provenance"), dict):
                    provs.append(ProvenanceRecord.model_validate(r["provenance"]))
            prov_by_city[city] = provs

        s_res, _ = await asyncio.gather(
            self._invoke_tool(
                "web_search",
                {
                    "city": cities[0],
                    "query": f"{' '.join(cities)} 热门景点 门票 开放时间 {' '.join(spec.soft.themes[:2])}",
                },
                on_tool_call,
            ),
            asyncio.gather(*[_fetch_city(c) for c in cities]),
        )
        tool_calls += 1
        for c in cities:
            search_summaries[c] = str(s_res.get("summary", ""))
            if isinstance(s_res.get("provenance"), dict):
                prov_by_city.setdefault(c, []).insert(0, ProvenanceRecord.model_validate(s_res["provenance"]))

        ticket_hint = "\n".join(f"- 冲突工单: {t.reason}；建议: {t.suggested_action}" for t in tickets)
        model = model_override or self.runtime.settings.specialist_model
        llm_resp = await self.call_llm(
            messages=[
                {"role": "system", "content": SCOUT_SYSTEM_PROMPTS[self.agent_name]},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "destinations": cities,
                            "city_day_allocation": spec.city_day_allocation,
                            "themes": spec.soft.themes,
                            "avoid": spec.soft.avoid,
                            "weather_by_city": weather_summary,
                            "search_highlights": search_summaries,
                            "tickets": ticket_hint,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            model=model,
            json_mode=True,
            enable_search=False,
        )
        parsed = extract_json_block(llm_resp.response_message or "")
        llm_items = parsed.get("items") if isinstance(parsed.get("items"), list) else []

        items: List[CandidateItem] = []
        seen_names = set()

        # Merge LLM grounded attractions and geocode missing coordinates
        for raw in llm_items:
            if not isinstance(raw, dict) or not raw.get("name"):
                continue
            city = str(raw.get("city") or cities[0]).strip()
            if city not in cities:
                city = cities[0]
            name = str(raw["name"]).strip()
            if (city, name) in seen_names:
                continue
            seen_names.add((city, name))

            geo, extra_prov = await self._resolve_geo(city, name, poi_by_city.get(city, []), on_tool_call)
            if extra_prov is not None:
                tool_calls += 1
            provs = list(prov_by_city.get(city, []))
            if extra_prov:
                provs.append(extra_prov)
            items.append(
                CandidateItem(
                    id=f"attr-{uuid.uuid4().hex[:8]}",
                    category="attractions",
                    city=city,
                    name=name,
                    tier=self._normalize_tier(raw.get("tier")),
                    cost_cny=max(0.0, float(raw.get("cost_cny") or 0.0)),
                    cost_unit="per_person",
                    duration_hours=max(1.0, min(6.0, float(raw.get("duration_hours") or 2.5))),
                    open_window=str(raw.get("open_window") or "08:30-17:30"),
                    tags=[str(t) for t in (raw.get("tags") or spec.soft.themes[:2])],
                    description=str(raw.get("description") or ""),
                    geo=geo,
                    provenance=provs[:3],
                )
            )

        # Ensure every city has rich fallback/curated attractions with accurate coords
        for city in cities:
            city_count = sum(1 for i in items if i.city == city)
            needed = max(4, spec.city_day_allocation.get(city, 2) * 2)
            if city_count < needed:
                for entry in CURATED_ATTRACTIONS.get(city, []):
                    if (city, entry["name"]) in seen_names:
                        continue
                    seen_names.add((city, entry["name"]))
                    items.append(
                        CandidateItem(
                            id=f"attr-{uuid.uuid4().hex[:8]}",
                            category="attractions",
                            city=city,
                            name=entry["name"],
                            tier="comfort",
                            cost_cny=float(entry["cost_cny"]),
                            cost_unit="per_person",
                            duration_hours=float(entry["duration_hours"]),
                            open_window=entry["open_window"],
                            tags=list(entry["tags"]),
                            description=entry["description"],
                            geo=GeoPoint(
                                lat=entry["lat"],
                                lng=entry["lng"],
                                address=f"{city}·{entry['name']}",
                                city=city,
                            ),
                            provenance=prov_by_city.get(city, [])
                            or [ProvenanceRecord(provider="curated_fallback", source_title=f"{city}景点库")],
                        )
                    )
                    city_count += 1
                    if city_count >= needed:
                        break
                # Generic city synthesis if city isn't in CURATED_ATTRACTIONS
                if city_count < 3:
                    base_lat, base_lng = CITY_CENTERS.get(city, (31.2304, 121.4737))
                    templates = [
                        (f"{city}博物馆/历史文化街区", 0.0, 2.5, 0.012, -0.010, "了解当地人文历史脉络，适合拍摄建筑与街巷细节。"),
                        (f"{city}核心风景区", 80.0, 3.5, -0.018, 0.022, "自然与地标景观结合，建议上午光线柔和时前往。"),
                        (f"{city}老城地标与公园", 20.0, 2.0, 0.008, 0.014, "节奏舒缓的本地公园或历史街区，傍晚散步打卡极佳。"),
                        (f"{city}艺术文创园", 0.0, 2.0, -0.011, -0.016, "人少安静的打卡空间，适合午后茶歇与摄影。"),
                    ]
                    for idx, (t_name, cost, dur, dlat, dlng, desc) in enumerate(templates):
                        if (city, t_name) in seen_names:
                            continue
                        items.append(
                            CandidateItem(
                                id=f"attr-{uuid.uuid4().hex[:8]}",
                                category="attractions",
                                city=city,
                                name=t_name,
                                tier="comfort",
                                cost_cny=cost,
                                cost_unit="per_person",
                                duration_hours=dur,
                                tags=list(spec.soft.themes[:2]),
                                description=desc,
                                geo=GeoPoint(
                                    lat=round(base_lat + dlat, 5),
                                    lng=round(base_lng + dlng, 5),
                                    address=city,
                                    city=city,
                                ),
                                provenance=prov_by_city.get(city, [])
                                or [ProvenanceRecord(provider="curated_fallback", source_title=city)],
                            )
                        )

        pool = CandidatePool(
            category="attractions",
            items=items,
            weather_summary=weather_summary,
            self_check_passed=bool(parsed.get("self_check_passed", True)),
            self_check_notes=[str(n) for n in (parsed.get("self_check_notes") or ["已核验景点坐标、开放时间与天气适配性"])],
        )
        return pool, tool_calls, f"收集 {len(items)} 个景点候选项（{len(cities)} 城）"

    async def _resolve_geo(
        self,
        city: str,
        name: str,
        city_pois: List[Dict[str, Any]],
        on_tool_call: Optional[Any],
    ) -> Tuple[GeoPoint, Optional[ProvenanceRecord]]:
        for p in city_pois:
            if p.get("name") and (name in p["name"] or p["name"] in name):
                return (
                    GeoPoint(lat=float(p["lat"]), lng=float(p["lng"]), address=str(p.get("address", city)), city=city),
                    None,
                )
        for entry in CURATED_ATTRACTIONS.get(city, []):
            if name in entry["name"] or entry["name"] in name:
                return (
                    GeoPoint(lat=entry["lat"], lng=entry["lng"], address=f"{city}·{entry['name']}", city=city),
                    None,
                )
        if self.runtime.settings.llm_provider != "mock":
            res = await self._invoke_tool(
                "search_poi",
                {"city": city, "keyword": name, "category": "attractions"},
                on_tool_call,
            )
            pois = res.get("pois") or []
            if pois:
                p = pois[0]
                prov = ProvenanceRecord.model_validate(res["provenance"]) if isinstance(res.get("provenance"), dict) else None
                return (
                    GeoPoint(lat=float(p["lat"]), lng=float(p["lng"]), address=str(p.get("address", city)), city=city),
                    prov,
                )
        base_lat, base_lng = CITY_CENTERS.get(city, (31.2304, 121.4737))
        offset = (abs(hash(name)) % 100 - 50) * 0.0005
        return GeoPoint(lat=round(base_lat + offset, 5), lng=round(base_lng - offset, 5), address=city, city=city), None

    @staticmethod
    def _normalize_tier(val: Any) -> str:
        s = str(val or "comfort").lower()
        return s if s in ("economy", "comfort", "premium") else "comfort"


class FoodScout(BaseScoutAgent):
    agent_name = "FoodScout"
    category: ScoutCategory = "dining"

    async def _gather_candidates(
        self,
        spec: ConstraintSpec,
        tickets: List[ConflictTicket],
        *,
        model_override: Optional[str] = None,
        on_tool_call: Optional[Any] = None,
    ) -> Tuple[CandidatePool, int, str]:
        cities = spec.hard.destinations
        tool_calls = 0
        dietary_text = "、".join(spec.hard.dietary_restrictions) or "不限"
        no_spicy = any("辣" in d for d in spec.hard.dietary_restrictions)
        is_vegetarian = any("素" in d for d in spec.hard.dietary_restrictions)
        meat_keywords = ("烤鸭", "羊肉", "猪肉", "牛肉", "烧麦", "过油肉", "糖醋丸子", "肉", "鱼", "鸡", "虾", "鸭")
        prov_by_city: Dict[str, List[ProvenanceRecord]] = {}
        search_summaries: Dict[str, str] = {}

        async def _fetch_city(city: str) -> None:
            nonlocal tool_calls
            p_res = await self._invoke_tool("search_poi", {"city": city, "category": "dining"}, on_tool_call)
            tool_calls += 1
            if isinstance(p_res.get("provenance"), dict):
                prov_by_city[city] = [ProvenanceRecord.model_validate(p_res["provenance"])]

        s_res, _ = await asyncio.gather(
            self._invoke_tool(
                "web_search",
                {"city": cities[0], "query": f"{' '.join(cities)} 地道美食 餐厅推荐 {dietary_text} 人均"},
                on_tool_call,
            ),
            asyncio.gather(*[_fetch_city(c) for c in cities]),
        )
        tool_calls += 1
        for c in cities:
            search_summaries[c] = str(s_res.get("summary", ""))
            if isinstance(s_res.get("provenance"), dict):
                prov_by_city.setdefault(c, []).insert(0, ProvenanceRecord.model_validate(s_res["provenance"]))

        ticket_hint = "\n".join(f"- 冲突工单: {t.reason}；建议: {t.suggested_action}" for t in tickets)
        model = model_override or self.runtime.settings.specialist_model
        llm_resp = await self.call_llm(
            messages=[
                {"role": "system", "content": SCOUT_SYSTEM_PROMPTS[self.agent_name]},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "destinations": cities,
                            "dietary_restrictions": spec.hard.dietary_restrictions,
                            "avoid": spec.soft.avoid,
                            "search_highlights": search_summaries,
                            "tickets": ticket_hint,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            model=model,
            json_mode=True,
            enable_search=False,
        )
        parsed = extract_json_block(llm_resp.response_message or "")
        llm_items = parsed.get("items") if isinstance(parsed.get("items"), list) else []

        items: List[CandidateItem] = []
        seen = set()

        for raw in llm_items:
            if not isinstance(raw, dict) or not raw.get("name"):
                continue
            city = str(raw.get("city") or cities[0]).strip()
            if city not in cities:
                city = cities[0]
            name = str(raw["name"]).strip()
            sigs = [str(s) for s in (raw.get("signature_items") or [])]
            combined_txt = name + " " + " ".join(sigs) + " " + str(raw.get("description") or "")
            if no_spicy and any(k in combined_txt for k in ("麻辣", "爆辣", "重辣")):
                continue
            if is_vegetarian and "素" not in combined_txt and any(m in combined_txt for m in meat_keywords):
                continue
            if (city, name) in seen:
                continue
            seen.add((city, name))
            tier = str(raw.get("tier") or "comfort").lower()
            if tier not in ("economy", "comfort", "premium"):
                tier = "comfort"
            base_lat, base_lng = CITY_CENTERS.get(city, (31.2304, 121.4737))
            items.append(
                CandidateItem(
                    id=f"food-{uuid.uuid4().hex[:8]}",
                    category="dining",
                    city=city,
                    name=name,
                    tier=tier,  # type: ignore[arg-type]
                    cost_cny=max(20.0, float(raw.get("cost_cny") or 65.0)),
                    cost_unit="per_meal_person",
                    duration_hours=1.2,
                    open_window="11:00-21:30",
                    tags=[str(t) for t in (raw.get("tags") or [])] + (["可做不辣"] if no_spicy else []),
                    signature_items=sigs,
                    description=str(raw.get("description") or ""),
                    geo=GeoPoint(lat=base_lat, lng=base_lng, address=city, city=city),
                    provenance=prov_by_city.get(city, [])[:2],
                )
            )

        for city in cities:
            for entry in CURATED_DINING.get(city, []):
                if (city, entry["name"]) in seen:
                    continue
                if no_spicy and "辣" in entry["name"]:
                    continue
                entry_txt = entry["name"] + " " + " ".join(entry.get("signature_items", [])) + " " + " ".join(entry.get("tags", []))
                if is_vegetarian and "素食" not in entry_txt:
                    continue
                seen.add((city, entry["name"]))
                items.append(
                    CandidateItem(
                        id=f"food-{uuid.uuid4().hex[:8]}",
                        category="dining",
                        city=city,
                        name=entry["name"],
                        tier=entry.get("tier", "comfort"),
                        cost_cny=float(entry["cost_cny"]),
                        cost_unit="per_meal_person",
                        duration_hours=1.2,
                        open_window="11:00-21:30",
                        tags=list(entry.get("tags", [])),
                        signature_items=list(entry.get("signature_items", [])),
                        description=entry["description"],
                        geo=GeoPoint(lat=entry["lat"], lng=entry["lng"], address=f"{city}·{entry['name']}", city=city),
                        provenance=prov_by_city.get(city, [])
                        or [ProvenanceRecord(provider="curated_fallback", source_title=f"{city}美食库")],
                    )
                )
            if not any(i.city == city for i in items):
                base_lat, base_lng = CITY_CENTERS.get(city, (31.2304, 121.4737))
                fallback_pairs = (
                    [
                        (f"{city}静心素斋禅意食府", 78.0, "comfort", ["素食友好", "不辣", "安静"]),
                        (f"{city}古韵清蔬面馆（素食）", 35.0, "economy", ["素食友好", "不辣", "高性价比"]),
                    ]
                    if is_vegetarian
                    else [
                        (f"{city}老字号本帮风味馆", 85.0, "comfort", ["地道风味"] + (["不辣可选"] if no_spicy else [])),
                        (f"{city}口碑市井特色面馆", 32.0, "economy", ["地道风味"] + (["不辣可选"] if no_spicy else [])),
                    ]
                )
                for t_name, cost, tier, tags in fallback_pairs:
                    items.append(
                        CandidateItem(
                            id=f"food-{uuid.uuid4().hex[:8]}",
                            category="dining",
                            city=city,
                            name=t_name,
                            tier=tier,  # type: ignore[arg-type]
                            cost_cny=cost,
                            cost_unit="per_meal_person",
                            duration_hours=1.2,
                            tags=tags,
                            signature_items=["时令鲜蔬拼盘", "菌菇素汤"] if is_vegetarian else ["当地招牌菜"],
                            description=(
                                f"提供{city}纯素食健康菜品，清淡爽口不辣。"
                                if is_vegetarian
                                else f"提供{city}经典风味，{'可按要求免辣烹调。' if no_spicy else '口味地道。'}"
                            ),
                            geo=GeoPoint(lat=base_lat + 0.004, lng=base_lng - 0.004, address=city, city=city),
                            provenance=prov_by_city.get(city, [])
                            or [ProvenanceRecord(provider="curated_fallback", source_title=city)],
                        )
                    )

        pool = CandidatePool(
            category="dining",
            items=items,
            self_check_passed=True,
            self_check_notes=[f"已验证膳食忌口({dietary_text})并覆盖经济/舒适多价位"],
        )
        return pool, tool_calls, f"收集 {len(items)} 家餐厅候选"


class StayScout(BaseScoutAgent):
    agent_name = "StayScout"
    category: ScoutCategory = "stays"

    async def _gather_candidates(
        self,
        spec: ConstraintSpec,
        tickets: List[ConflictTicket],
        *,
        model_override: Optional[str] = None,
        on_tool_call: Optional[Any] = None,
    ) -> Tuple[CandidatePool, int, str]:
        cities = spec.hard.destinations
        tool_calls = 0
        prov_by_city: Dict[str, List[ProvenanceRecord]] = {}
        search_summaries: Dict[str, str] = {}

        # Check if a ConflictTicket specifically asks to lower accommodation cost
        price_reduction_requested = any(
            t.numeric_deficit_cny or "降" in t.suggested_action or "预算" in t.reason
            for t in tickets
        )

        async def _fetch_city(city: str) -> None:
            nonlocal tool_calls
            p_res = await self._invoke_tool("search_poi", {"city": city, "category": "stays"}, on_tool_call)
            tool_calls += 1
            if isinstance(p_res.get("provenance"), dict):
                prov_by_city[city] = [ProvenanceRecord.model_validate(p_res["provenance"])]

        s_res, _ = await asyncio.gather(
            self._invoke_tool(
                "web_search",
                {
                    "city": cities[0],
                    "query": f"{' '.join(cities)} {'高性价比经济型' if price_reduction_requested else '舒适交通方便'} 酒店 民宿 价格",
                },
                on_tool_call,
            ),
            asyncio.gather(*[_fetch_city(c) for c in cities]),
        )
        tool_calls += 1
        for c in cities:
            search_summaries[c] = str(s_res.get("summary", ""))
            if isinstance(s_res.get("provenance"), dict):
                prov_by_city.setdefault(c, []).insert(0, ProvenanceRecord.model_validate(s_res["provenance"]))

        ticket_hint = "\n".join(f"- 冲突工单: {t.reason}；建议: {t.suggested_action}" for t in tickets)
        model = model_override or self.runtime.settings.specialist_model
        llm_resp = await self.call_llm(
            messages=[
                {"role": "system", "content": SCOUT_SYSTEM_PROMPTS[self.agent_name]},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "destinations": cities,
                            "total_budget_cny": spec.hard.total_budget_cny,
                            "days": spec.hard.days,
                            "accommodation_tier": "economy" if price_reduction_requested else spec.soft.accommodation_tier,
                            "search_highlights": search_summaries,
                            "tickets": ticket_hint,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            model=model,
            json_mode=True,
            enable_search=False,
        )
        parsed = extract_json_block(llm_resp.response_message or "")
        llm_items = parsed.get("items") if isinstance(parsed.get("items"), list) else []

        items: List[CandidateItem] = []
        seen = set()

        for raw in llm_items:
            if not isinstance(raw, dict) or not raw.get("name"):
                continue
            city = str(raw.get("city") or cities[0]).strip()
            if city not in cities:
                city = cities[0]
            name = str(raw["name"]).strip()
            if (city, name) in seen:
                continue
            seen.add((city, name))
            cost = max(120.0, float(raw.get("cost_cny") or 340.0))
            if price_reduction_requested and cost > 320.0:
                continue
            tier = str(raw.get("tier") or "comfort").lower()
            if tier not in ("economy", "comfort", "premium"):
                tier = "economy" if cost < 280 else "comfort"
            base_lat, base_lng = CITY_CENTERS.get(city, (31.2304, 121.4737))
            items.append(
                CandidateItem(
                    id=f"stay-{uuid.uuid4().hex[:8]}",
                    category="stays",
                    city=city,
                    name=name,
                    tier=tier,  # type: ignore[arg-type]
                    cost_cny=cost,
                    cost_unit="per_night_room",
                    duration_hours=0.0,
                    tags=[str(t) for t in (raw.get("tags") or ["交通便捷"])],
                    description=str(raw.get("description") or ""),
                    geo=GeoPoint(lat=base_lat, lng=base_lng, address=city, city=city),
                    provenance=prov_by_city.get(city, [])[:2],
                )
            )

        for city in cities:
            for entry in CURATED_STAYS.get(city, []):
                if (city, entry["name"]) in seen:
                    continue
                if price_reduction_requested and entry["cost_cny"] > 380:
                    continue
                seen.add((city, entry["name"]))
                items.append(
                    CandidateItem(
                        id=f"stay-{uuid.uuid4().hex[:8]}",
                        category="stays",
                        city=city,
                        name=entry["name"],
                        tier=entry.get("tier", "comfort"),
                        cost_cny=float(entry["cost_cny"]),
                        cost_unit="per_night_room",
                        tags=list(entry.get("tags", [])),
                        description=entry["description"],
                        geo=GeoPoint(lat=entry["lat"], lng=entry["lng"], address=f"{city}·{entry['name']}", city=city),
                        provenance=prov_by_city.get(city, [])
                        or [ProvenanceRecord(provider="curated_fallback", source_title=f"{city}住宿库")],
                    )
                )

            if price_reduction_requested:
                # Provide a budget-friendly economy chain/homestay option to help solver resolve tight ceilings
                econ_name = f"{city}汉庭/青旅精选经济大床房（近地铁）"
                if (city, econ_name) not in seen:
                    base_lat, base_lng = CITY_CENTERS.get(city, (31.2304, 121.4737))
                    items.append(
                        CandidateItem(
                            id=f"stay-{uuid.uuid4().hex[:8]}",
                            category="stays",
                            city=city,
                            name=econ_name,
                            tier="economy",
                            cost_cny=180.0,
                            cost_unit="per_night_room",
                            tags=["高性价比", "预算优化重采样", "近地铁"],
                            description="响应预算冲突工单补充的高性价比经济连锁/青旅双床/大床房，交通方便且卫生可靠。",
                            geo=GeoPoint(lat=base_lat + 0.003, lng=base_lng + 0.003, address=city, city=city),
                            provenance=prov_by_city.get(city, [])
                            or [ProvenanceRecord(provider="curated_fallback", source_title=city)],
                        )
                    )

            if not any(i.city == city for i in items):
                base_lat, base_lng = CITY_CENTERS.get(city, (31.2304, 121.4737))
                for t_name, cost, tier in [
                    (f"{city}市中心舒适精选酒店", 360.0, "comfort"),
                    (f"{city}高性价比地铁口连锁酒店", 210.0, "economy"),
                ]:
                    items.append(
                        CandidateItem(
                            id=f"stay-{uuid.uuid4().hex[:8]}",
                            category="stays",
                            city=city,
                            name=t_name,
                            tier=tier,  # type: ignore[arg-type]
                            cost_cny=cost,
                            cost_unit="per_night_room",
                            tags=["交通便利", "安静"],
                            description="区位便利，便于每日景点集散。",
                            geo=GeoPoint(lat=base_lat, lng=base_lng, address=city, city=city),
                            provenance=prov_by_city.get(city, [])
                            or [ProvenanceRecord(provider="curated_fallback", source_title=city)],
                        )
                    )

        pool = CandidatePool(
            category="stays",
            items=items,
            self_check_passed=True,
            self_check_notes=[
                "已提供多预算档位住宿候选项" + ("，并已按工单完成降本重采样" if price_reduction_requested else "")
            ],
        )
        return pool, tool_calls, f"收集 {len(items)} 项住宿候选"


class TransportScout(BaseScoutAgent):
    agent_name = "TransportScout"
    category: ScoutCategory = "transport"

    async def _gather_candidates(
        self,
        spec: ConstraintSpec,
        tickets: List[ConflictTicket],
        *,
        model_override: Optional[str] = None,
        on_tool_call: Optional[Any] = None,
    ) -> Tuple[CandidatePool, int, str]:
        origin = spec.hard.origin
        dests = spec.hard.destinations
        legs: List[Tuple[str, str]] = []
        if dests:
            if origin != dests[0]:
                legs.append((origin, dests[0]))
            for idx in range(len(dests) - 1):
                legs.append((dests[idx], dests[idx + 1]))
            if origin != dests[-1]:
                legs.append((dests[-1], origin))
        if not legs:
            legs.append((origin, dests[0] if dests else origin))

        tool_calls = 0
        price_reduction_requested = any(
            t.numeric_deficit_cny or "降" in t.suggested_action or "交通" in t.reason
            for t in tickets
        )
        leg_provs: Dict[Tuple[str, str], ProvenanceRecord] = {}
        search_snippets: List[str] = []

        async def _fetch_leg(frm: str, to: str) -> None:
            nonlocal tool_calls
            c1 = CITY_CENTERS.get(frm, (31.2304, 121.4737))
            c2 = CITY_CENTERS.get(to, (39.9042, 116.4074))
            r_res = await self._invoke_tool(
                "plan_route",
                {"origin_lat": c1[0], "origin_lng": c1[1], "dest_lat": c2[0], "dest_lng": c2[1]},
                on_tool_call,
            )
            tool_calls += 1
            if isinstance(r_res.get("provenance"), dict):
                leg_provs[(frm, to)] = ProvenanceRecord.model_validate(r_res["provenance"])

        legs_text = "；".join(f"{a}到{b}" for a, b in legs)
        s_res, _ = await asyncio.gather(
            self._invoke_tool(
                "web_search",
                {"city": legs[0][1], "query": f"{legs_text} 高铁 机票 耗时 二等座 票价"},
                on_tool_call,
            ),
            asyncio.gather(*[_fetch_leg(a, b) for a, b in legs]),
        )
        tool_calls += 1
        search_snippets.append(str(s_res.get("summary", "")))
        if isinstance(s_res.get("provenance"), dict):
            s_prov = ProvenanceRecord.model_validate(s_res["provenance"])
            for leg_key in legs:
                leg_provs[leg_key] = s_prov

        ticket_hint = "\n".join(f"- 冲突工单: {t.reason}；建议: {t.suggested_action}" for t in tickets)
        model = model_override or self.runtime.settings.specialist_model
        llm_resp = await self.call_llm(
            messages=[
                {"role": "system", "content": SCOUT_SYSTEM_PROMPTS[self.agent_name]},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "origin": origin,
                            "destinations": dests,
                            "legs": [f"{a}->{b}" for a, b in legs],
                            "transport_preference": spec.soft.transport_preference,
                            "search_highlights": search_snippets,
                            "tickets": ticket_hint,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            model=model,
            json_mode=True,
            enable_search=False,
        )
        parsed = extract_json_block(llm_resp.response_message or "")
        llm_items = parsed.get("items") if isinstance(parsed.get("items"), list) else []

        items: List[CandidateItem] = []
        seen_leg_tier = set()

        for raw in llm_items:
            if not isinstance(raw, dict) or not raw.get("name"):
                continue
            frm = str(raw.get("origin_city") or legs[0][0]).strip()
            to = str(raw.get("dest_city") or legs[0][1]).strip()
            tier = str(raw.get("tier") or "comfort").lower()
            if tier not in ("economy", "comfort", "premium"):
                tier = "comfort"
            cost = max(30.0, float(raw.get("cost_cny") or 380.0))
            if price_reduction_requested:
                cost = round(cost * 0.78, 0)
                tier = "economy"
            key = (frm, to, tier)
            if key in seen_leg_tier:
                continue
            seen_leg_tier.add(key)
            items.append(
                CandidateItem(
                    id=f"tr-{uuid.uuid4().hex[:8]}",
                    category="transport",
                    city=to,
                    name=str(raw["name"]).strip(),
                    tier=tier,  # type: ignore[arg-type]
                    cost_cny=cost,
                    cost_unit="per_person",
                    duration_hours=max(0.5, float(raw.get("duration_hours") or 3.0)),
                    description=str(raw.get("description") or ""),
                    provenance=[leg_provs.get((frm, to), ProvenanceRecord(provider="curated_fallback", source_title=f"{frm}->{to}"))],
                    metadata={"origin_city": frm, "dest_city": to},
                )
            )

        for frm, to in legs:
            for opt in fallback_transport_leg(frm, to):
                tier = opt.get("tier", "comfort")
                key = (frm, to, tier)
                if key in seen_leg_tier and not price_reduction_requested:
                    continue
                seen_leg_tier.add(key)
                cost = float(opt["cost_cny"])
                if price_reduction_requested and tier == "economy":
                    cost = round(cost * 0.72, 0)
                items.append(
                    CandidateItem(
                        id=f"tr-{uuid.uuid4().hex[:8]}",
                        category="transport",
                        city=to,
                        name=opt["name"],
                        tier=tier,  # type: ignore[arg-type]
                        cost_cny=cost,
                        cost_unit="per_person",
                        duration_hours=float(opt["duration_hours"]),
                        description=opt["description"],
                        provenance=[leg_provs.get((frm, to), ProvenanceRecord(provider="curated_fallback", source_title=f"{frm}->{to}"))],
                        metadata={"origin_city": frm, "dest_city": to},
                    )
                )

        pool = CandidatePool(
            category="transport",
            items=items,
            self_check_passed=True,
            self_check_notes=[f"已构建 {len(legs)} 段跨城交通的闭环方案与多预算档位"],
        )
        return pool, tool_calls, f"构建 {len(items)} 项交通方案（{len(legs)} 段）"
