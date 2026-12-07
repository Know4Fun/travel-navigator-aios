from __future__ import annotations

import pytest

from backend.aios_runtime.kernel import AIOSRuntime
from backend.aios_runtime.llm_providers import MockLLMProvider
from backend.config import Settings
from backend.orchestrator.engine import BlackboardOrchestrator
from backend.schemas.domain import TravelRequest


@pytest.mark.asyncio
async def test_e2e_datong_beijing_plan_and_multiturn_cache() -> None:
    settings = Settings(llm_provider="mock", llm_api_key="", max_negotiation_rounds=5)
    runtime = AIOSRuntime(settings, llm_provider=MockLLMProvider())
    orch = BlackboardOrchestrator(runtime)

    req1 = TravelRequest(
        prompt="我们两个人想去大同和北京玩5天4晚，从上海出发，出发日期2026-12-10，总预算7500元，喜欢历史古迹和拍照，不吃太辣",
        execution_mode="concurrent",
    )
    itinerary1, tel1, bb = await orch.run(req1)

    assert len(itinerary1.solved_plan.days) == 5
    assert itinerary1.solved_plan.feasible is True
    assert itinerary1.solved_plan.budget_ledger.estimated_total_cny <= 7500.0
    assert len(itinerary1.solved_plan.waypoints) >= 6
    assert len(tel1.bidirectional_pairs) >= 3
    assert tel1.cache_hits == 0

    # Turn 2: Modify dietary preference -> only dining resampled, other 3 partitions cached!
    req2 = TravelRequest(prompt="餐饮全部改为素食", execution_mode="concurrent")
    itinerary2, tel2, _ = await orch.run(req2, blackboard=bb)

    assert tel2.cache_hits >= 2
    assert any(p.state == "cached" for p in tel2.partitions)
    assert len(itinerary2.solved_plan.days) == 5
    for d in itinerary2.solved_plan.days:
        for s in d.slots:
            if s.activity_type == "用餐":
                assert "烤鸭" not in s.title and "羊肉" not in s.title


@pytest.mark.asyncio
async def test_tight_budget_negotiation_and_impossible_budget_degradation() -> None:
    settings = Settings(llm_provider="mock", llm_api_key="", max_negotiation_rounds=5)
    runtime = AIOSRuntime(settings, llm_provider=MockLLMProvider())
    orch = BlackboardOrchestrator(runtime)

    # Tight budget triggers hard ConflictTicket -> StayScout resampling -> converges
    tight_req = TravelRequest(
        prompt="两人从上海去北京玩3天，总预算3200元，喜欢历史古迹",
        execution_mode="concurrent",
    )
    it_tight, tel_tight, _ = await orch.run(tight_req)
    assert it_tight.solved_plan.budget_ledger.estimated_total_cny <= 3200.0
    assert tel_tight.negotiation_rounds >= 1

    # Impossible budget hits 5-round cap and degrades cleanly with UnverifiedNotice
    bad_req = TravelRequest(
        prompt="两人从上海去大同和北京玩5天，总预算450元",
        execution_mode="concurrent",
    )
    it_bad, tel_bad, _ = await orch.run(bad_req)
    assert tel_bad.degraded is True
    assert tel_bad.negotiation_rounds == 5
    assert len(it_bad.unverified_notices) >= 1
