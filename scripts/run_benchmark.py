#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.aios_runtime.kernel import AIOSRuntime  # noqa: E402
from backend.aios_runtime.llm_providers import MockLLMProvider  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.orchestrator.engine import BlackboardOrchestrator  # noqa: E402
from backend.schemas.domain import TravelRequest  # noqa: E402


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run AIOS Serial vs Concurrent travel-planning benchmark."
    )
    parser.add_argument(
        "--mode",
        choices=["mock", "live"],
        default="mock",
        help="Use deterministic MockLLMProvider or live DashScope/OpenAI API.",
    )
    parser.add_argument(
        "--prompt",
        default="我们两个人想去大理玩5天，预算每人5000元，喜欢拍照和自然风光，不想去人太多的地方，想吃地道特色菜且找安静一点的地方吃。",
        help="Travel request prompt.",
    )
    parser.add_argument(
        "--output-json",
        default="",
        help="Optional path to save full benchmark JSON.",
    )
    args = parser.parse_args()

    settings = get_settings()
    if args.mode == "mock":
        settings = settings.model_copy(update={"llm_provider": "mock"})
        runtime = AIOSRuntime(settings, llm_provider=MockLLMProvider(simulated_delay_s=0.35))
    else:
        if not settings.llm_api_key:
            raise SystemExit("Live benchmark requires DASHSCOPE_API_KEY or QWEN_API_KEY in env/.env.")
        runtime = AIOSRuntime(settings)

    orchestrator = BlackboardOrchestrator(runtime)
    req = TravelRequest(prompt=args.prompt)

    print(f"=== Running AIOS Benchmark ({args.mode}) ===")
    print(f"Prompt: {args.prompt}\n")

    result = await orchestrator.run_benchmark(req)
    print(f"Provider Mode     : {result.provider_mode}")
    print(f"Serial Total (ms) : {result.serial_total_ms:.2f}")
    print(f"Concurrent (ms)   : {result.concurrent_total_ms:.2f}")
    print(f"Speedup Ratio     : {result.speedup_ratio:.2f}x")
    print(f"Time Reduction    : {result.time_reduction_pct:.1f}%")
    print(f"Meets >=20% Target: {result.meets_competition_target}")

    if args.output_json:
        out_path = Path(args.output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(result.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nSaved JSON report to {out_path}")

    if not result.meets_competition_target:
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
