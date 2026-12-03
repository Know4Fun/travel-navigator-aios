from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, List, Optional, Tuple

from backend.schemas.domain import ExecutionMode
from backend.schemas.telemetry import AgentRunMetric


@dataclass
class ScheduledTask:
    """Unit of work scheduled by the AIOS AgentScheduler."""

    agent_name: str
    layer: str  # "intent" | "scout" | "solver" | "critic" | "narrator"
    priority: int  # Higher executes first on critical path
    coro_factory: Callable[[], Awaitable[Tuple[object, int, str]]]
    model_used: str = ""
    revision_round: int = 0


class AgentScheduler:
    """AIOS AgentScheduler supporting concurrent (critical-path) and serial modes."""

    def __init__(self, max_concurrency: int = 4) -> None:
        self.max_concurrency = max(1, max_concurrency)

    async def execute_batch(
        self,
        tasks: List[ScheduledTask],
        mode: ExecutionMode,
        run_origin_monotonic: float,
    ) -> Tuple[List[object], List[AgentRunMetric]]:
        if not tasks:
            return [], []

        # Critical-path priority ordering (higher priority scheduled first)
        ordered = sorted(tasks, key=lambda t: t.priority, reverse=True)

        if mode == "serial":
            results: List[object] = []
            metrics: List[AgentRunMetric] = []
            for task in ordered:
                res, metric = await self._run_single(task, run_origin_monotonic)
                results.append(res)
                metrics.append(metric)
            return results, metrics

        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def _guarded(t: ScheduledTask) -> Tuple[object, AgentRunMetric]:
            async with semaphore:
                return await self._run_single(t, run_origin_monotonic)

        pairs = await asyncio.gather(*[_guarded(t) for t in ordered])
        return [p[0] for p in pairs], [p[1] for p in pairs]

    async def _run_single(
        self,
        task: ScheduledTask,
        run_origin_monotonic: float,
    ) -> Tuple[object, AgentRunMetric]:
        start = time.monotonic()
        start_ms = round((start - run_origin_monotonic) * 1000.0, 2)
        result_obj, tool_calls, note = await task.coro_factory()
        end = time.monotonic()
        end_ms = round((end - run_origin_monotonic) * 1000.0, 2)
        duration_ms = round((end - start) * 1000.0, 2)

        metric = AgentRunMetric(
            agent_name=task.agent_name,
            layer=task.layer,  # type: ignore[arg-type]
            status="completed",
            model_used=task.model_used,
            start_ms=start_ms,
            end_ms=end_ms,
            duration_ms=duration_ms,
            cache_hit=False,
            tool_calls=tool_calls,
            revision_round=task.revision_round,
            note=note,
        )
        return result_obj, metric
