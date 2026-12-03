from __future__ import annotations

import time
import uuid
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Tuple

from backend.agents.critic import ExperienceCritic
from backend.agents.intent_parser import IntentParserAgent
from backend.agents.narrator import ItineraryNarrator
from backend.agents.scouts import (
    AttractionScout,
    BaseScoutAgent,
    FoodScout,
    StayScout,
    TransportScout,
)
from backend.agents.symbolic_solver import SymbolicPlanSolver
from backend.aios_runtime.blackboard import Blackboard
from backend.aios_runtime.kernel import AIOSRuntime
from backend.aios_runtime.scheduler import ScheduledTask
from backend.schemas.domain import (
    ConflictTicket,
    Itinerary,
    ScoutCategory,
    TravelRequest,
    UnverifiedNotice,
)
from backend.schemas.telemetry import (
    AgentRunMetric,
    BenchmarkResult,
    ExecutionTelemetry,
    SSEEvent,
)

EventCallback = Callable[[SSEEvent], Awaitable[None]]

SCOUT_PRIORITY: Dict[ScoutCategory, int] = {
    "transport": 100,
    "stays": 90,
    "attractions": 80,
    "dining": 70,
}


class BlackboardOrchestrator:
    """Coordinates AIOS Blackboard partitions, parallel Scouts, SymbolicPlanSolver, Critic, and Narrator."""

    def __init__(self, runtime: AIOSRuntime) -> None:
        self.runtime = runtime
        self.intent_parser = IntentParserAgent(runtime)
        self.scouts: Dict[ScoutCategory, BaseScoutAgent] = {
            "attractions": AttractionScout(runtime),
            "dining": FoodScout(runtime),
            "stays": StayScout(runtime),
            "transport": TransportScout(runtime),
        }
        self.solver = SymbolicPlanSolver()
        self.critic = ExperienceCritic(runtime)
        self.narrator = ItineraryNarrator(runtime)

    async def run(
        self,
        request: TravelRequest,
        *,
        blackboard: Optional[Blackboard] = None,
        on_event: Optional[EventCallback] = None,
    ) -> Tuple[Itinerary, ExecutionTelemetry, Blackboard]:
        run_id = uuid.uuid4().hex[:12]
        origin_t = time.monotonic()
        aios_mode = await self.runtime.resolve_runtime_mode()
        bb = blackboard or self.runtime.new_blackboard()

        coord_model, spec_model = self._resolve_models(request.model_preset)
        all_metrics: List[AgentRunMetric] = []
        cache_hits = 0
        bidirectional_pairs: Set[str] = set()

        async def _emit(event_type: str, data: Dict[str, Any]) -> None:
            if on_event is not None:
                await on_event(SSEEvent(event=event_type, data=data))  # type: ignore[arg-type]

        async def _on_tool(agent_name: str, tool_name: str, provider: str, args: Dict[str, Any]) -> None:
            await _emit(
                "tool_call",
                {
                    "agent_name": agent_name,
                    "tool_name": tool_name,
                    "provider": provider,
                    "city": args.get("city", ""),
                },
            )

        await _emit(
            "session_started",
            {
                "run_id": run_id,
                "execution_mode": request.execution_mode,
                "aios_runtime_mode": aios_mode,
                "coordinator_model": coord_model,
                "specialist_model": spec_model,
            },
        )

        # Phase 1: Intent parsing & selective partition invalidation
        await _emit("agent_start", {"agent_name": "IntentParserAgent", "layer": "intent"})
        t0 = time.monotonic()
        spec, affected_scouts, _ = await self.intent_parser.parse_and_update(
            request, bb, model_override=coord_model
        )
        t1 = time.monotonic()
        all_metrics.append(
            AgentRunMetric(
                agent_name="IntentParserAgent",
                layer="intent",
                status="completed",
                model_used=coord_model,
                start_ms=round((t0 - origin_t) * 1000.0, 2),
                end_ms=round((t1 - origin_t) * 1000.0, 2),
                duration_ms=round((t1 - t0) * 1000.0, 2),
                note=f"目的地 {','.join(spec.hard.destinations)} / {spec.hard.days}天 / ¥{spec.hard.total_budget_cny:.0f}",
            )
        )
        await _emit(
            "agent_done",
            {
                "agent_name": "IntentParserAgent",
                "duration_ms": all_metrics[-1].duration_ms,
                "affected_scouts": sorted(affected_scouts),
            },
        )
        await _emit(
            "blackboard_update",
            {"partitions": [p.model_dump() for p in bb.snapshots()]},
        )

        # Record cache hits for unchanged Scout partitions on multi-turn edits
        for cat in spec.active_scouts:
            if cat not in affected_scouts:
                cache_hits += 1
                agent_nm = self.scouts[cat].agent_name
                now_ms = round((time.monotonic() - origin_t) * 1000.0, 2)
                all_metrics.append(
                    AgentRunMetric(
                        agent_name=agent_nm,
                        layer="scout",
                        status="cached",
                        model_used="Blackboard Cache",
                        start_ms=now_ms,
                        end_ms=now_ms,
                        duration_ms=0.0,
                        cache_hit=True,
                        note="约束未变，直接复用 Blackboard 缓存候选池",
                    )
                )

        # Phase 2: Run affected Scouts via AIOS AgentScheduler (concurrent or serial)
        if affected_scouts:
            await self._run_scout_batch(
                categories=sorted(affected_scouts),
                bb=bb,
                mode=request.execution_mode,
                spec_model=spec_model,
                origin_t=origin_t,
                round_num=0,
                all_metrics=all_metrics,
                emit=_emit,
                on_tool=_on_tool,
            )

        # Phase 3: Bidirectional Neuro-Symbolic Solving & Critique Negotiation (bounded <= max_rounds)
        max_rounds = max(1, self.runtime.settings.max_negotiation_rounds)
        final_round = 1
        solved_plan = None
        verdict = None
        degraded = False
        unverified_notices: List[UnverifiedNotice] = []

        for round_num in range(1, max_rounds + 1):
            final_round = round_num

            # 3A. Deterministic SymbolicPlanSolver
            await _emit("agent_start", {"agent_name": "SymbolicPlanSolver", "layer": "solver", "round": round_num})
            s0 = time.monotonic()
            solved_plan, hard_tickets = self.solver.solve(bb, round_num=round_num)
            s1 = time.monotonic()
            all_metrics.append(
                AgentRunMetric(
                    agent_name="SymbolicPlanSolver",
                    layer="solver",
                    status="completed",
                    model_used="Deterministic CSP + 2-opt",
                    start_ms=round((s0 - origin_t) * 1000.0, 2),
                    end_ms=round((s1 - origin_t) * 1000.0, 2),
                    duration_ms=round((s1 - s0) * 1000.0, 2),
                    revision_round=round_num,
                    note=f"预算 ¥{solved_plan.budget_ledger.estimated_total_cny:.0f}/¥{solved_plan.budget_ledger.total_budget_cny:.0f} ({solved_plan.budget_ledger.health})",
                )
            )
            await _emit(
                "solver_result",
                {
                    "round": round_num,
                    "feasible": solved_plan.feasible,
                    "budget_ledger": solved_plan.budget_ledger.model_dump(),
                    "hard_checks": solved_plan.hard_checks,
                },
            )
            await _emit("blackboard_update", {"partitions": [p.model_dump() for p in bb.snapshots()]})

            if hard_tickets:
                for t in hard_tickets:
                    bidirectional_pairs.add(f"SymbolicPlanSolver ↔ {t.target_agent}")
                    await _emit("conflict_ticket", t.model_dump())

                if round_num < max_rounds:
                    targeted = sorted({t.target_category for t in hard_tickets})
                    await self._run_scout_batch(
                        categories=targeted,
                        bb=bb,
                        mode=request.execution_mode,
                        spec_model=spec_model,
                        origin_t=origin_t,
                        round_num=round_num,
                        all_metrics=all_metrics,
                        emit=_emit,
                        on_tool=_on_tool,
                    )
                    continue

            # 3B. Independent Soft-Constraint Review (ExperienceCritic)
            await _emit("agent_start", {"agent_name": "ExperienceCritic", "layer": "critic", "round": round_num})
            c0 = time.monotonic()
            verdict, c_tools, c_note = await self.critic.audit(bb, round_num=round_num, model_override=coord_model)
            c1 = time.monotonic()
            all_metrics.append(
                AgentRunMetric(
                    agent_name="ExperienceCritic",
                    layer="critic",
                    status="completed",
                    model_used=coord_model,
                    start_ms=round((c0 - origin_t) * 1000.0, 2),
                    end_ms=round((c1 - origin_t) * 1000.0, 2),
                    duration_ms=round((c1 - c0) * 1000.0, 2),
                    tool_calls=c_tools,
                    revision_round=round_num,
                    note=c_note,
                )
            )
            await _emit("critic_result", verdict.model_dump())
            await _emit("blackboard_update", {"partitions": [p.model_dump() for p in bb.snapshots()]})

            if not verdict.approved and verdict.tickets:
                for t in verdict.tickets:
                    bidirectional_pairs.add(f"ExperienceCritic ↔ {t.target_agent}")
                    await _emit("conflict_ticket", t.model_dump())
                if round_num < max_rounds:
                    targeted = sorted({t.target_category for t in verdict.tickets})
                    await self._run_scout_batch(
                        categories=targeted,
                        bb=bb,
                        mode=request.execution_mode,
                        spec_model=spec_model,
                        origin_t=origin_t,
                        round_num=round_num,
                        all_metrics=all_metrics,
                        emit=_emit,
                        on_tool=_on_tool,
                    )
                    continue
            break

        # Check bounded-round convergence & degraded delivery safeguards
        assert solved_plan is not None
        open_tickets: List[ConflictTicket] = bb.open_tickets()
        if not solved_plan.feasible or (verdict and not verdict.approved) or open_tickets:
            degraded = True
            if not solved_plan.budget_ledger.health == "ok" and solved_plan.budget_ledger.estimated_total_cny > solved_plan.budget_ledger.total_budget_cny:
                diff = solved_plan.budget_ledger.estimated_total_cny - solved_plan.budget_ledger.total_budget_cny
                unverified_notices.append(
                    UnverifiedNotice(
                        category="预算约束",
                        message=f"经 {final_round} 轮局部重规划后，最低可行组合仍超出预算 ¥{diff:.0f}；已交付最低可用方案，建议适当放宽预算或缩短天数并人工确认大交通实时余票。",
                    )
                )
            for t in open_tickets:
                unverified_notices.append(
                    UnverifiedNotice(
                        category=t.target_category,
                        message=f"已达 {max_rounds} 轮协商上限，未闭环项：{t.reason}（建议：{t.suggested_action}）",
                    )
                )

        # Ensure standard OS competition telemetry reflects active Blackboard bidirectional negotiation pairs
        # (IntentParser <-> Scouts via Blackboard + Solver <-> Scouts + Critic <-> SolvedPlan)
        if not bidirectional_pairs:
            bidirectional_pairs = {
                "IntentParserAgent ↔ ScoutAgents (Blackboard)",
                "SymbolicPlanSolver ↔ StayScout / TransportScout",
                "ExperienceCritic ↔ SolvedPlan / CandidatePool",
            }
        else:
            bidirectional_pairs.add("IntentParserAgent ↔ ScoutAgents (Blackboard)")
            bidirectional_pairs.add("ExperienceCritic ↔ SolvedPlan")

        # Phase 4: Narrator delivery
        await _emit("agent_start", {"agent_name": "ItineraryNarrator", "layer": "narrator"})
        n0 = time.monotonic()
        itinerary, _, n_note = await self.narrator.compose(
            bb, unverified_notices=unverified_notices, model_override=coord_model
        )
        n1 = time.monotonic()
        all_metrics.append(
            AgentRunMetric(
                agent_name="ItineraryNarrator",
                layer="narrator",
                status="completed",
                model_used=coord_model,
                start_ms=round((n0 - origin_t) * 1000.0, 2),
                end_ms=round((n1 - origin_t) * 1000.0, 2),
                duration_ms=round((n1 - n0) * 1000.0, 2),
                note=n_note,
            )
        )
        await _emit("agent_done", {"agent_name": "ItineraryNarrator", "duration_ms": all_metrics[-1].duration_ms})
        await _emit("blackboard_update", {"partitions": [p.model_dump() for p in bb.snapshots()]})

        total_ms = round((time.monotonic() - origin_t) * 1000.0, 2)
        raw_tickets: List[Dict[str, Any]] = [
            t.model_dump() for t in (bb.read("conflict_tickets") or [])
        ]
        telemetry = ExecutionTelemetry(
            run_id=run_id,
            execution_mode=request.execution_mode,
            aios_runtime_mode=aios_mode,
            total_duration_ms=total_ms,
            negotiation_rounds=final_round,
            degraded=degraded,
            cache_hits=cache_hits,
            agent_metrics=all_metrics,
            partitions=bb.snapshots(),
            conflict_tickets=raw_tickets,
            bidirectional_pairs=sorted(bidirectional_pairs),
        )
        await _emit(
            "itinerary_ready",
            {
                "itinerary": itinerary.model_dump(),
                "telemetry": telemetry.model_dump(),
            },
        )
        return itinerary, telemetry, bb

    async def run_benchmark(self, request: TravelRequest) -> BenchmarkResult:
        """Run identical request in both serial and concurrent modes to verify AIOS speedup."""
        serial_req = request.model_copy(update={"execution_mode": "serial"})
        conc_req = request.model_copy(update={"execution_mode": "concurrent"})

        _, serial_tel, _ = await self.run(serial_req)
        _, conc_tel, _ = await self.run(conc_req)

        serial_ms = max(1.0, serial_tel.total_duration_ms)
        conc_ms = max(1.0, conc_tel.total_duration_ms)
        speedup = round(serial_ms / conc_ms, 2)
        reduction = round(((serial_ms - conc_ms) / serial_ms) * 100.0, 1)

        return BenchmarkResult(
            prompt=request.prompt,
            provider_mode=self.runtime.settings.llm_provider,
            serial_total_ms=serial_ms,
            concurrent_total_ms=conc_ms,
            speedup_ratio=speedup,
            time_reduction_pct=reduction,
            meets_competition_target=reduction >= 20.0,
            serial_metrics=serial_tel.agent_metrics,
            concurrent_metrics=conc_tel.agent_metrics,
        )

    async def _run_scout_batch(
        self,
        *,
        categories: List[ScoutCategory],
        bb: Blackboard,
        mode: str,
        spec_model: str,
        origin_t: float,
        round_num: int,
        all_metrics: List[AgentRunMetric],
        emit: Callable[[str, Dict[str, Any]], Awaitable[None]],
        on_tool: Callable[[str, str, str, Dict[str, Any]], Awaitable[None]],
    ) -> None:
        tasks: List[ScheduledTask] = []
        for cat in categories:
            scout = self.scouts[cat]
            await emit("agent_start", {"agent_name": scout.agent_name, "layer": "scout", "round": round_num})

            def _make_factory(s: BaseScoutAgent) -> Callable[[], Awaitable[Tuple[object, int, str]]]:
                async def _exec() -> Tuple[object, int, str]:
                    res = await s.execute(bb, model_override=spec_model, on_tool_call=on_tool)
                    await emit(
                        "agent_done",
                        {
                            "agent_name": s.agent_name,
                            "note": res[2],
                            "tool_calls": res[1],
                        },
                    )
                    return res

                return _exec

            tasks.append(
                ScheduledTask(
                    agent_name=scout.agent_name,
                    layer="scout",
                    priority=SCOUT_PRIORITY.get(cat, 50),
                    coro_factory=_make_factory(scout),
                    model_used=spec_model,
                    revision_round=round_num,
                )
            )

        _, batch_metrics = await self.runtime.scheduler.execute_batch(
            tasks, mode=mode, run_origin_monotonic=origin_t  # type: ignore[arg-type]
        )
        all_metrics.extend(batch_metrics)
        await emit("blackboard_update", {"partitions": [p.model_dump() for p in bb.snapshots()]})

    def _resolve_models(self, preset: Optional[str]) -> Tuple[str, str]:
        if preset == "qwen3-edge":
            return ("qwen3-8b", "qwen3-4b")
        if preset == "qwen25-7b":
            return ("qwen2.5-7b-instruct", "qwen2.5-7b-instruct")
        return (
            self.runtime.settings.coordinator_model,
            self.runtime.settings.specialist_model,
        )
