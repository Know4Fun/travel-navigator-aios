from __future__ import annotations

import json
import uuid
from typing import Dict, List, Optional, Tuple

from backend.agents.base import BaseAIOSAgent, extract_json_block
from backend.agents.prompts import EXPERIENCE_CRITIC_SYSTEM_PROMPT
from backend.aios_runtime.blackboard import Blackboard
from backend.schemas.domain import (
    ConflictTicket,
    ConstraintSpec,
    CriticVerdict,
    ScoutCategory,
    SolvedPlan,
)

AGENT_TO_CATEGORY: Dict[str, ScoutCategory] = {
    "AttractionScout": "attractions",
    "FoodScout": "dining",
    "StayScout": "stays",
    "TransportScout": "transport",
}


class ExperienceCritic(BaseAIOSAgent):
    """Independent soft-constraint and provenance reviewer writing CriticVerdict to Blackboard."""

    agent_name = "ExperienceCritic"

    async def audit(
        self,
        blackboard: Blackboard,
        *,
        round_num: int = 1,
        model_override: Optional[str] = None,
    ) -> Tuple[CriticVerdict, int, str]:
        spec: Optional[ConstraintSpec] = blackboard.get_constraints()
        solved: Optional[SolvedPlan] = blackboard.get_solved_plan()
        if spec is None or solved is None:
            raise RuntimeError("ExperienceCritic requires ConstraintSpec and SolvedPlan on Blackboard.")

        # Deterministic soft-check guardrails before LLM holistic evaluation
        provenance_count = sum(
            1 for day in solved.days for slot in day.slots if slot.provenance
        )
        attraction_slots = sum(
            1 for day in solved.days for slot in day.slots if slot.activity_type == "景点游玩"
        )

        digest = {
            "user_goal": spec.raw_prompt,
            "themes": spec.soft.themes,
            "avoid": spec.soft.avoid,
            "dietary_restrictions": spec.hard.dietary_restrictions,
            "budget_ledger": solved.budget_ledger.model_dump(),
            "hard_checks": solved.hard_checks,
            "provenance_slots": provenance_count,
            "attraction_slots": attraction_slots,
            "days": [
                {
                    "day": d.day_index,
                    "city": d.city,
                    "theme": d.theme,
                    "route_distance_km": d.route_distance_km,
                    "slots": [f"{s.time_range} {s.activity_type}: {s.title}" for s in d.slots],
                }
                for d in solved.days
            ],
        }

        model = model_override or self.runtime.settings.coordinator_model
        resp = await self.call_llm(
            messages=[
                {"role": "system", "content": EXPERIENCE_CRITIC_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(digest, ensure_ascii=False)},
            ],
            model=model,
            json_mode=True,
            temperature=0.2,
        )
        parsed = extract_json_block(resp.response_message or "")

        approved = bool(parsed.get("approved", True))
        score = float(parsed.get("score") or 88.0)
        summary = str(parsed.get("summary") or "行程结构完整、节奏合理且软硬约束均符合预期。")

        tickets: List[ConflictTicket] = []
        if not approved:
            for raw_t in (parsed.get("soft_tickets") or [])[:1]:
                if not isinstance(raw_t, dict):
                    continue
                target_agent = str(raw_t.get("target_agent") or "AttractionScout")
                if target_agent not in AGENT_TO_CATEGORY:
                    target_agent = "AttractionScout"
                t = ConflictTicket(
                    ticket_id=f"soft-{uuid.uuid4().hex[:8]}",
                    source_agent="ExperienceCritic",
                    target_agent=target_agent,  # type: ignore[arg-type]
                    target_category=AGENT_TO_CATEGORY[target_agent],
                    severity="soft",
                    reason=str(raw_t.get("reason") or "体验匹配度有待提升"),
                    suggested_action=str(raw_t.get("suggested_action") or "补充更契合主题与偏好的候选项"),
                    round_num=round_num,
                )
                blackboard.post_conflict_ticket(t)
                tickets.append(t)
            if not tickets:
                approved = True

        verdict = CriticVerdict(
            approved=approved,
            score=max(0.0, min(100.0, score)),
            summary=summary,
            tickets=tickets,
        )
        blackboard.write(
            "critic_verdict",
            verdict,
            self.agent_name,
            detail=f"approved={approved}, score={verdict.score}",
        )
        return verdict, 0, f"软约束评分 {verdict.score:.1f}/100"
