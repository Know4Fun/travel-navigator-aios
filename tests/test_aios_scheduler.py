from __future__ import annotations

import pytest

from backend.aios_runtime.kernel import AIOSRuntime
from backend.aios_runtime.llm_providers import MockLLMProvider
from backend.aios_runtime.syscalls import SyscallEnvelope
from backend.config import Settings
from backend.orchestrator.engine import BlackboardOrchestrator
from backend.schemas.domain import TravelRequest


@pytest.mark.asyncio
async def test_concurrent_scheduler_beats_serial_by_over_20_percent() -> None:
    settings = Settings(llm_provider="mock", llm_api_key="")
    runtime = AIOSRuntime(settings, llm_provider=MockLLMProvider(simulated_delay_s=0.08))
    orchestrator = BlackboardOrchestrator(runtime)

    req = TravelRequest(prompt="两人去大理玩5天，预算8000元，喜欢自然风光和拍照")
    benchmark = await orchestrator.run_benchmark(req)

    assert benchmark.concurrent_total_ms < benchmark.serial_total_ms
    assert benchmark.time_reduction_pct >= 20.0
    assert benchmark.meets_competition_target is True


@pytest.mark.asyncio
async def test_cerebrum_compatible_syscall_envelope() -> None:
    settings = Settings(llm_provider="mock", llm_api_key="")
    runtime = AIOSRuntime(settings, llm_provider=MockLLMProvider())

    llm_res = await runtime.send_request(
        SyscallEnvelope(
            agent_name="IntentParserAgent",
            query_type="llm",
            payload={
                "messages": [{"role": "user", "content": "去北京玩3天，预算5000"}],
                "message_return_type": "json",
            },
        )
    )
    assert llm_res.response_message is not None

    tool_res = await runtime.send_request(
        SyscallEnvelope(
            agent_name="AttractionScout",
            query_type="tool",
            payload={"tool_name": "get_weather", "arguments": {"city": "北京", "days": 3}},
        )
    )
    assert "summary" in tool_res
    assert tool_res["provenance"]["provider"] == "curated_fallback"
