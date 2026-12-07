from __future__ import annotations

import asyncio
import json
import re
import time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from openai import AsyncOpenAI, BadRequestError, RateLimitError

from backend.aios_runtime.syscalls import LLMQuery, LLMResponse
from backend.config import Settings


class BaseLLMProvider(ABC):
    """Abstract LLM inference backend used by AIOS Kernel."""

    @abstractmethod
    async def chat(self, query: LLMQuery, agent_name: str) -> LLMResponse:
        ...


class OpenAICompatibleProvider(BaseLLMProvider):
    """DashScope / Bailian / Ollama / OpenAI compatible async chat provider."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = AsyncOpenAI(
            api_key=settings.llm_api_key or "ollama",
            base_url=settings.llm_base_url,
            timeout=90.0,
        )

    async def chat(self, query: LLMQuery, agent_name: str) -> LLMResponse:
        model = query.model or self.settings.specialist_model
        is_dashscope = "dashscope" in self.settings.llm_base_url.lower()
        supports_search = any(
            prefix in model.lower()
            for prefix in ("qwen-plus", "qwen-flash", "qwen-turbo", "qwen-max", "qwen3")
        )

        def _build_kwargs(target_model: str, allow_extras: bool) -> Dict[str, Any]:
            kw: Dict[str, Any] = {
                "model": target_model,
                "messages": query.messages,
                "temperature": query.temperature,
                "max_tokens": query.max_tokens,
            }
            if allow_extras:
                if query.message_return_type == "json":
                    kw["response_format"] = {"type": "json_object"}
                if is_dashscope and query.enable_search and supports_search:
                    kw["extra_body"] = {
                        "enable_search": True,
                        "search_options": {"enable_source": True},
                    }
            return kw

        start = time.monotonic()
        active_model = model
        completion = None
        last_err: Optional[Exception] = None

        for attempt in range(3):
            allow_extras = attempt == 0
            try:
                completion = await self.client.chat.completions.create(
                    **_build_kwargs(active_model, allow_extras=True)
                )
                break
            except BadRequestError as exc:
                last_err = exc
                completion = await self.client.chat.completions.create(
                    **_build_kwargs(active_model, allow_extras=False)
                )
                break
            except RateLimitError as exc:
                last_err = exc
                if is_dashscope and active_model == "qwen-turbo":
                    active_model = "qwen-flash"
                await asyncio.sleep(0.8 * (attempt + 1))
            except Exception as exc:
                last_err = exc
                if not allow_extras:
                    await asyncio.sleep(0.5)
                else:
                    try:
                        completion = await self.client.chat.completions.create(
                            **_build_kwargs(active_model, allow_extras=False)
                        )
                        break
                    except Exception as inner:
                        last_err = inner
                        await asyncio.sleep(0.5)

        if completion is None:
            raise RuntimeError(f"LLM request failed after retries: {last_err}")

        latency_ms = round((time.monotonic() - start) * 1000.0, 2)
        choice = completion.choices[0].message if completion.choices else None
        content = choice.content if choice else ""
        sources: List[Dict[str, Any]] = []
        raw_dump = completion.model_dump() if hasattr(completion, "model_dump") else {}
        search_info = raw_dump.get("search_info") or {}
        if isinstance(search_info, dict):
            for item in search_info.get("search_results", []) or []:
                if isinstance(item, dict):
                    sources.append(
                        {
                            "title": item.get("title", ""),
                            "url": item.get("url", ""),
                        }
                    )

        return LLMResponse(
            response_message=content or "",
            sources=sources,
            model_used=active_model,
            latency_ms=latency_ms,
            raw={"usage": raw_dump.get("usage")},
        )


class MockLLMProvider(BaseLLMProvider):
    """Deterministic offline LLM provider with configurable simulated latency for tests and benchmarks."""

    def __init__(self, simulated_delay_s: float = 0.0) -> None:
        self.simulated_delay_s = simulated_delay_s

    async def chat(self, query: LLMQuery, agent_name: str) -> LLMResponse:
        start = time.monotonic()
        if self.simulated_delay_s > 0:
            await asyncio.sleep(self.simulated_delay_s)

        user_msg = "\n".join(str(m.get("content", "")) for m in query.messages if m.get("role") == "user")
        system_msg = "\n".join(str(m.get("content", "")) for m in query.messages if m.get("role") == "system")

        if agent_name == "IntentParserAgent":
            payload = self._mock_intent_parse(user_msg)
        elif agent_name in ("AttractionScout", "FoodScout", "StayScout", "TransportScout"):
            payload = self._mock_scout_refinement(agent_name, user_msg)
        elif agent_name == "ExperienceCritic":
            payload = self._mock_critic(user_msg)
        elif agent_name == "ItineraryNarrator":
            payload = self._mock_narrator(user_msg, system_msg)
        else:
            payload = {"status": "ok"}

        content = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        latency_ms = round((time.monotonic() - start) * 1000.0, 2)
        return LLMResponse(
            response_message=content,
            model_used=query.model or "mock-qwen",
            latency_ms=latency_ms,
        )

    def _mock_intent_parse(self, prompt: str) -> Dict[str, Any]:
        # Only parse the current turn (strip appended prior context / filter hints separator if needed)
        current_turn = prompt.split("\n当前会话已有约束")[0]
        is_followup = "\n当前会话已有约束" in prompt

        cities_catalog = ["北京", "大同", "大理", "成都", "杭州", "上海", "西安", "三亚", "南京", "新加坡", "东京"]

        origin: Optional[str] = None
        m_origin = re.search(r"从([一-龥A-Za-z]{2,6}?)(?:出发|起飞|坐高铁|乘高铁|前往|去)", current_turn)
        if m_origin:
            origin = m_origin.group(1)
        elif not is_followup:
            origin = "上海"

        # Match cities sorted by appearance order in current_turn
        positions = []
        for c in cities_catalog:
            idx = current_turn.find(c)
            if idx != -1:
                if origin and c == origin and f"去{origin}" not in current_turn and f"到{origin}" not in current_turn:
                    continue
                positions.append((idx, c))
        positions.sort(key=lambda x: x[0])
        found_cities = [c for _, c in positions]
        destinations: Optional[List[str]] = found_cities if found_cities else (None if is_followup else ["北京"])

        start_date: Optional[str] = None
        m_start_date = re.search(r"20\d{2}-\d{2}-\d{2}", current_turn)
        if m_start_date:
            start_date = m_start_date.group(0)

        days: Optional[int] = None
        m_days = re.search(r"(\d+)\s*[天日]", current_turn)
        if m_days:
            days = max(1, min(14, int(m_days.group(1))))
        elif not is_followup:
            days = 3

        travelers: Optional[int] = None
        if "两人" in current_turn or "2人" in current_turn or "情侣" in current_turn:
            travelers = 2
        elif "一家三口" in current_turn or "三口" in current_turn or "3人" in current_turn:
            travelers = 3
        else:
            m_trav = re.search(r"(\d+)\s*[个位]?人", current_turn)
            if m_trav:
                travelers = max(1, int(m_trav.group(1)))
            elif not is_followup:
                travelers = 1

        budget: Optional[float] = None
        m_budget = re.search(r"(?:预算|降到|改成|调整为|控制在)[^\d]{0,6}(\d+(?:\.\d+)?)", current_turn)
        if not m_budget:
            m_budget = re.search(r"(\d{3,6})\s*(?:元|块|RMB|CNY)", current_turn, re.IGNORECASE)
        if m_budget:
            budget = float(m_budget.group(1))
            if "每人" in current_turn and travelers:
                budget *= travelers
        elif not is_followup:
            budget = 5000.0

        dietary: List[str] = []
        for kw, val in [("不吃辣", "不辣"), ("不吃太辣", "不辣"), ("清淡", "不辣"), ("素食", "素食"), ("清真", "清真")]:
            if kw in current_turn and val not in dietary:
                dietary.append(val)

        themes: List[str] = []
        for kw, tag in [
            ("拍照", "摄影打卡"),
            ("摄影", "摄影打卡"),
            ("历史", "历史古迹"),
            ("古迹", "历史古迹"),
            ("古建", "历史古迹"),
            ("自然", "自然风光"),
            ("美食", "地道美食"),
            ("亲子", "亲子休闲"),
        ]:
            if kw in current_turn and tag not in themes:
                themes.append(tag)
        if not themes and not is_followup:
            themes = ["经典人文", "本地美食"]

        avoid: List[str] = []
        if "人太多" in current_turn or "人挤" in current_turn or "小众" in current_turn:
            avoid.append("人流密集")

        res: Dict[str, Any] = {}
        if origin is not None:
            res["origin"] = origin
        if destinations is not None:
            res["destinations"] = destinations
        if days is not None:
            res["days"] = days
        if start_date is not None:
            res["start_date"] = start_date
        if budget is not None:
            res["total_budget_cny"] = budget
        if travelers is not None:
            res["travelers"] = travelers
        if dietary:
            res["dietary_restrictions"] = dietary
        if themes:
            res["themes"] = themes
        if avoid:
            res["avoid"] = avoid
        if not is_followup:
            res["pace"] = "relaxed" if ("休闲" in current_turn or "亲子" in current_turn) else "balanced"
            res["transport_preference"] = "高铁优先" if (days or 3) <= 5 else "高铁/航班兼顾"
        return res

    def _mock_scout_refinement(self, agent_name: str, user_msg: str) -> Dict[str, Any]:
        return {
            "agent": agent_name,
            "self_check_passed": True,
            "self_check_notes": ["已核对工具来源、营业时间与价格区间"],
            "highlights": ["结合实时检索与地图工具数据生成多档位候选"],
        }

    def _mock_critic(self, user_msg: str) -> Dict[str, Any]:
        return {
            "approved": True,
            "score": 91.5,
            "summary": "日程节奏均衡，景点动线顺畅，膳食与预算约束全部满足且每项附带工具来源。",
            "soft_tickets": [],
        }

    def _mock_narrator(self, user_msg: str, system_msg: str) -> Dict[str, Any]:
        return {
            "subtitle": "AIOS 共享黑板并发检索 · 神经符号约束求解 · 全程工具溯源",
            "executive_summary": "本方案经由 AIOS 多智能体黑板并行采集实时景点、餐饮、住宿与交通候选，并由符号求解器完成预算平衡与地理去回头路排程。",
            "tips": [
                "热门博物馆与世界遗产建议提前 3–7 天在官方小程序实名预约时段票。",
                "跨城高铁与接驳路段建议预留 40 分钟缓冲，出发前再核对当日天气预报。",
                "所有价格为当前市场参考区间，实际预订时请以平台实时挂牌为准。",
            ],
        }
