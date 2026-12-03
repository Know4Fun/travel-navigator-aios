from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from backend.agents.base import BaseAIOSAgent, extract_json_block
from backend.agents.prompts import INTENT_PARSER_SYSTEM_PROMPT
from backend.aios_runtime.blackboard import Blackboard
from backend.schemas.domain import (
    CommonsenseConstraints,
    ConstraintSpec,
    HardConstraints,
    ScoutCategory,
    SoftConstraints,
    TravelRequest,
)


def allocate_days(destinations: List[str], total_days: int) -> Dict[str, int]:
    """Allocate integer days cleanly across destination cities."""
    if not destinations:
        return {"北京": total_days}
    if len(destinations) == 1:
        return {destinations[0]: total_days}

    n = len(destinations)
    if total_days < n:
        # Take as many cities as days allow
        return {c: 1 for c in destinations[:total_days]}

    base = total_days // n
    rem = total_days % n
    alloc: Dict[str, int] = {}
    # Favor later/primary destination cities slightly if remainder exists (e.g., 5 days Datong+Beijing -> 2 + 3)
    for idx, city in enumerate(destinations):
        extra = 1 if idx >= n - rem else 0
        alloc[city] = base + extra
    return alloc


class IntentParserAgent(BaseAIOSAgent):
    """Parses TravelRequest into structured ConstraintSpec and computes Blackboard invalidations."""

    agent_name = "IntentParserAgent"

    async def parse_and_update(
        self,
        request: TravelRequest,
        blackboard: Blackboard,
        *,
        model_override: Optional[str] = None,
    ) -> Tuple[ConstraintSpec, Set[ScoutCategory], int]:
        prior_spec: Optional[ConstraintSpec] = blackboard.get_constraints()

        prior_context = ""
        if prior_spec is not None:
            prior_context = (
                "\n当前会话已有约束（若是追问修改，请仅修改用户新提及的字段，未提及的字段务必保留原值）：\n"
                + json.dumps(prior_spec.model_dump(), ensure_ascii=False)
            )

        filter_hints: List[str] = []
        if request.origin:
            filter_hints.append(f"出发地={request.origin}")
        if request.destination:
            filter_hints.append(f"目的地={request.destination}")
        if request.days:
            filter_hints.append(f"天数={request.days}")
        if request.budget_cny:
            filter_hints.append(f"总预算={request.budget_cny}元")
        if request.travelers:
            filter_hints.append(f"出行人数={request.travelers}人")
        if request.preferences:
            filter_hints.append(f"偏好标签={','.join(request.preferences)}")

        user_prompt = request.prompt
        if filter_hints:
            user_prompt += "\n[前端筛选器约束]: " + "；".join(filter_hints)
        if prior_context:
            user_prompt += prior_context

        model = model_override or self.runtime.settings.coordinator_model
        resp = await self.call_llm(
            messages=[
                {"role": "system", "content": INTENT_PARSER_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            model=model,
            json_mode=True,
            temperature=0.1,
        )
        parsed = extract_json_block(resp.response_message or "")

        spec = self._build_constraint_spec(request, parsed, prior_spec)
        affected_scouts = blackboard.invalidate_for_new_constraints(spec)
        blackboard.write(
            "constraints",
            spec,
            self.agent_name,
            detail=f"destinations={spec.hard.destinations}, days={spec.hard.days}, budget={spec.hard.total_budget_cny}",
        )
        return spec, affected_scouts, 0

    def _build_constraint_spec(
        self,
        request: TravelRequest,
        parsed: Dict[str, Any],
        prior: Optional[ConstraintSpec],
    ) -> ConstraintSpec:
        # Deterministic overrides from explicit UI filters + safe merging with prior follow-up
        origin = str(
            request.origin
            or parsed.get("origin")
            or (prior.hard.origin if prior else "上海")
        ).strip()

        raw_dests = parsed.get("destinations")
        if request.destination:
            destinations = [d.strip() for d in re.split(r"[,，、/+→\s]+", request.destination) if d.strip()]
        elif isinstance(raw_dests, list) and raw_dests:
            destinations = [str(d).strip() for d in raw_dests if str(d).strip()]
        elif prior:
            destinations = list(prior.hard.destinations)
        else:
            destinations = ["北京"]

        days = int(request.days or parsed.get("days") or (prior.hard.days if prior else 3))
        days = max(1, min(14, days))

        travelers = int(request.travelers or parsed.get("travelers") or (prior.hard.travelers if prior else 2))
        travelers = max(1, min(20, travelers))

        budget_raw = request.budget_cny or parsed.get("total_budget_cny") or (
            prior.hard.total_budget_cny if prior else 5000.0
        )
        budget = max(300.0, float(budget_raw))

        # Apply follow-up regex adjustments if live LLM missed numeric deltas in short follow-up prompts
        if prior is not None and not request.budget_cny:
            m_b = re.search(r"(?:预算|降到|改成|调整为|控制在)[^\d]{0,6}(\d{3,6})", request.prompt)
            if m_b:
                budget = max(300.0, float(m_b.group(1)))

        dietary = list(parsed.get("dietary_restrictions") or (prior.hard.dietary_restrictions if prior else []))
        for kw, val in [("不吃辣", "不辣"), ("不吃太辣", "不辣"), ("清淡", "不辣"), ("素食", "素食"), ("清真", "清真")]:
            if kw in request.prompt and val not in dietary:
                dietary.append(val)

        themes = list(parsed.get("themes") or (prior.soft.themes if prior else []))
        for pref in request.preferences:
            if pref not in themes:
                themes.append(pref)
        if not themes:
            themes = ["经典人文", "地道美食"]

        avoid = list(parsed.get("avoid") or (prior.soft.avoid if prior else []))
        pace = str(parsed.get("pace") or (prior.soft.pace if prior else "balanced"))
        if pace not in ("relaxed", "balanced", "intensive"):
            pace = "balanced"

        acc_tier = str(parsed.get("accommodation_tier") or "")
        if acc_tier not in ("economy", "comfort", "premium"):
            per_person_day = budget / max(days * travelers, 1)
            acc_tier = "economy" if per_person_day < 500 else ("premium" if per_person_day > 1600 else "comfort")

        alloc_raw = parsed.get("city_day_allocation")
        if (
            isinstance(alloc_raw, dict)
            and set(alloc_raw.keys()) == set(destinations)
            and sum(int(v) for v in alloc_raw.values()) == days
            and all(int(v) >= 1 for v in alloc_raw.values())
        ):
            city_alloc = {str(k): int(v) for k, v in alloc_raw.items()}
        else:
            city_alloc = allocate_days(destinations, days)

        return ConstraintSpec(
            raw_prompt=request.prompt if prior is None else f"{prior.raw_prompt} -> {request.prompt}",
            hard=HardConstraints(
                origin=origin,
                destinations=destinations,
                days=days,
                total_budget_cny=budget,
                travelers=travelers,
                dietary_restrictions=dietary,
                mobility_notes=list(parsed.get("mobility_notes") or []),
            ),
            soft=SoftConstraints(
                pace=pace,  # type: ignore[arg-type]
                themes=themes,
                avoid=avoid,
                accommodation_tier=acc_tier,  # type: ignore[arg-type]
                transport_preference=str(parsed.get("transport_preference") or "高铁优先"),
            ),
            commonsense=CommonsenseConstraints(
                max_attractions_per_day=2 if pace == "relaxed" else (4 if pace == "intensive" else 3),
            ),
            active_scouts=["attractions", "dining", "stays", "transport"],
            city_day_allocation=city_alloc,
        )
