from __future__ import annotations

import json
from typing import Dict, List, Optional, Tuple

from backend.agents.base import BaseAIOSAgent, extract_json_block
from backend.agents.prompts import NARRATOR_SYSTEM_PROMPT
from backend.aios_runtime.blackboard import Blackboard
from backend.schemas.domain import (
    ConstraintSpec,
    Itinerary,
    ProvenanceRecord,
    SolvedPlan,
    UnverifiedNotice,
)


class ItineraryNarrator(BaseAIOSAgent):
    """Renders final user-facing Itinerary strictly preserving solved numbers & schedules."""

    agent_name = "ItineraryNarrator"

    async def compose(
        self,
        blackboard: Blackboard,
        *,
        unverified_notices: Optional[List[UnverifiedNotice]] = None,
        model_override: Optional[str] = None,
    ) -> Tuple[Itinerary, int, str]:
        spec: Optional[ConstraintSpec] = blackboard.get_constraints()
        solved: Optional[SolvedPlan] = blackboard.get_solved_plan()
        if spec is None or solved is None:
            raise RuntimeError("ItineraryNarrator requires ConstraintSpec and SolvedPlan on Blackboard.")

        notices = list(unverified_notices or [])
        payload = {
            "title_hint": solved.title_hint,
            "origin": spec.hard.origin,
            "destinations": spec.hard.destinations,
            "days": spec.hard.days,
            "travelers": spec.hard.travelers,
            "budget": solved.budget_ledger.model_dump(),
            "themes": spec.soft.themes,
            "days_overview": [
                {"day": d.day_index, "city": d.city, "theme": d.theme, "weather": d.weather}
                for d in solved.days
            ],
        }

        model = model_override or self.runtime.settings.coordinator_model
        resp = await self.call_llm(
            messages=[
                {"role": "system", "content": NARRATOR_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            model=model,
            json_mode=True,
            temperature=0.3,
        )
        parsed = extract_json_block(resp.response_message or "")

        subtitle = str(
            parsed.get("subtitle")
            or "AIOS 共享黑板并行检索 · 神经符号约束求解 · 全程工具溯源"
        )
        executive_summary = str(
            parsed.get("executive_summary")
            or f"本次 {spec.hard.days} 天旅程覆盖 {' → '.join(spec.hard.destinations)}，经由 AIOS 多智能体黑板协同收集真实工具数据并完成预算与 2-opt 路线优化，预计总花费 ¥{solved.budget_ledger.estimated_total_cny:.0f}（预算上限 ¥{solved.budget_ledger.total_budget_cny:.0f}）。"
        )
        tips = [str(t) for t in (parsed.get("tips") or []) if str(t).strip()]
        if not tips:
            tips = [
                "热门文物景点与博物馆请提前 3–7 天通过官方小程序实名预约时段票。",
                "出发前请再次核对高铁/航班时刻与目的地实时天气预报。",
                "所有价格为当前市场预估区间，请以实际预订页面实时报价为准。",
            ]

        city_route_summary = " → ".join(
            f"{seg['city']}（{seg['days']}天）" for seg in solved.city_sequence
        )
        provenance_summary = self._collect_unique_provenance(solved)
        markdown_report = self._render_markdown(
            title=solved.title_hint,
            subtitle=subtitle,
            executive_summary=executive_summary,
            city_route_summary=city_route_summary,
            solved=solved,
            notices=notices,
            tips=tips,
        )

        itinerary = Itinerary(
            title=solved.title_hint,
            subtitle=subtitle,
            executive_summary=executive_summary,
            city_route_summary=city_route_summary,
            markdown_report=markdown_report,
            solved_plan=solved,
            unverified_notices=notices,
            tips=tips,
            provenance_summary=provenance_summary,
        )
        blackboard.write(
            "itinerary",
            itinerary,
            self.agent_name,
            detail=f"days={len(solved.days)}, notices={len(notices)}",
        )
        return itinerary, 0, f"生成 {len(solved.days)} 天结构化攻略"

    @staticmethod
    def _collect_unique_provenance(solved: SolvedPlan) -> List[ProvenanceRecord]:
        seen: Dict[Tuple[str, str], ProvenanceRecord] = {}
        for day in solved.days:
            for slot in day.slots:
                for p in slot.provenance:
                    key = (p.provider, p.source_title)
                    if key not in seen:
                        seen[key] = p
        return list(seen.values())[:10]

    @staticmethod
    def _render_markdown(
        *,
        title: str,
        subtitle: str,
        executive_summary: str,
        city_route_summary: str,
        solved: SolvedPlan,
        notices: List[UnverifiedNotice],
        tips: List[str],
    ) -> str:
        lines: List[str] = [
            f"# {title}",
            "",
            f"> {subtitle}",
            "",
            f"**路线概览**：{city_route_summary}",
            "",
            "## 行程总览",
            "",
            executive_summary,
            "",
        ]
        if notices:
            lines.append("## 需人工确认事项（降级交付提示）")
            lines.append("")
            for n in notices:
                lines.append(f"- **[{n.category}]** {n.message}")
            lines.append("")

        b = solved.budget_ledger
        lines.extend(
            [
                "## 预算审计（BudgetLedger）",
                "",
                "| 费用科目 | 预估金额（元） | 占比 / 状态 |",
                "| :--- | ---: | :--- |",
                f"| 跨城大交通 | ¥{b.transport_cny:.0f} | 按实测行程核算 |",
                f"| 酒店住宿 | ¥{b.accommodation_cny:.0f} | 按房型与晚数核算 |",
                f"| 在地餐饮 | ¥{b.dining_cny:.0f} | 满足饮食限制 |",
                f"| 景点门票 | ¥{b.tickets_cny:.0f} | 官方公开参考价 |",
                f"| 市内交通 | ¥{b.local_transit_cny:.0f} | 地铁与短途打车 |",
                f"| **预计总花费** | **¥{b.estimated_total_cny:.0f}** | **预算 ¥{b.total_budget_cny:.0f} · {b.health.upper()}（{b.utilization_pct}%）** |",
                "",
                "## 每日详细行程安排",
                "",
            ]
        )

        for day in solved.days:
            lines.append(f"### Day {day.day_index}（{day.date_label}）· {day.theme}")
            if day.weather:
                lines.append(f"- 天气参考：{day.weather}")
            if day.selected_stay:
                lines.append(f"- 推荐住宿：{day.selected_stay.name}（约 ¥{day.selected_stay.cost_cny:.0f}/间·晚）")
            lines.append(f"- 当日市内优化动线：约 {day.route_distance_km:.1f} km（2-opt 去回头路）")
            lines.append("")
            lines.append("| 时间段 | 活动类型 | 详细信息 | 费用（元） | 备注 |")
            lines.append("| :--- | :--- | :--- | ---: | :--- |")
            for s in day.slots:
                detail_clean = s.details.replace("|", "｜").replace("\n", " ")
                notes_clean = s.notes.replace("|", "｜").replace("\n", " ")
                lines.append(
                    f"| {s.time_range} | {s.activity_type} | **{s.title}**：{detail_clean} | ¥{s.cost_cny:.0f} | {notes_clean} |"
                )
            lines.append("")

        lines.append("## 出行贴士")
        lines.append("")
        for tip in tips:
            lines.append(f"- {tip}")
        lines.append("")
        return "\n".join(lines)
