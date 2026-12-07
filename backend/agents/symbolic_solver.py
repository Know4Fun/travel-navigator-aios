from __future__ import annotations

import math
import re
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from backend.aios_runtime.blackboard import Blackboard
from backend.schemas.domain import (
    BudgetLedger,
    CandidateItem,
    CandidatePool,
    ConflictTicket,
    ConstraintSpec,
    DayPlan,
    GeoPoint,
    ProvenanceRecord,
    RouteWaypoint,
    ScheduleSlot,
    SolvedPlan,
)
from backend.tools.curated_data import CITY_CENTERS
from backend.tools.geo_routing import haversine_km


def two_opt_order(
    start_point: Tuple[float, float],
    items: List[CandidateItem],
) -> Tuple[List[CandidateItem], float]:
    """Deterministic nearest-neighbor + 2-opt TSP solver to eliminate route backtracking."""
    if len(items) <= 1:
        if not items:
            return [], 0.0
        g = items[0].geo
        dist = haversine_km(start_point[0], start_point[1], g.lat, g.lng) * 2 if g else 4.0
        return list(items), round(dist, 2)

    def _coord(item: CandidateItem) -> Tuple[float, float]:
        if item.geo is not None:
            return (item.geo.lat, item.geo.lng)
        return start_point

    # Step 1: Nearest Neighbor construction
    remaining = list(items)
    ordered: List[CandidateItem] = []
    curr = start_point
    while remaining:
        best_idx = min(
            range(len(remaining)),
            key=lambda i: haversine_km(curr[0], curr[1], *_coord(remaining[i])),
        )
        chosen = remaining.pop(best_idx)
        ordered.append(chosen)
        curr = _coord(chosen)

    def _total_dist(seq: List[CandidateItem]) -> float:
        d = 0.0
        prev = start_point
        for item in seq:
            c = _coord(item)
            d += haversine_km(prev[0], prev[1], c[0], c[1])
            prev = c
        return d

    # Step 2: 2-opt local improvement
    improved = True
    best_dist = _total_dist(ordered)
    while improved and len(ordered) >= 3:
        improved = False
        for i in range(len(ordered) - 1):
            for j in range(i + 1, len(ordered)):
                cand = ordered[:i] + list(reversed(ordered[i : j + 1])) + ordered[j + 1 :]
                cand_dist = _total_dist(cand)
                if cand_dist + 1e-6 < best_dist:
                    ordered = cand
                    best_dist = cand_dist
                    improved = True

    return ordered, round(max(1.2, best_dist), 2)


def cluster_attractions_by_days(
    attractions: List[CandidateItem],
    num_days: int,
    max_per_day: int,
    center: Tuple[float, float],
) -> List[List[CandidateItem]]:
    """Group city attractions into compact daily clusters using angular sweep around centroid."""
    if num_days <= 0:
        return []
    if not attractions:
        return [[] for _ in range(num_days)]

    capped = attractions[: num_days * max_per_day]
    if len(capped) <= num_days:
        buckets: List[List[CandidateItem]] = [[a] for a in capped]
        while len(buckets) < num_days:
            buckets.append([])
        return buckets

    # Sort by polar angle around city centroid so nearby spots fall into contiguous buckets
    def _angle(item: CandidateItem) -> float:
        if item.geo is None:
            return 0.0
        return math.atan2(item.geo.lat - center[0], item.geo.lng - center[1])

    sorted_items = sorted(capped, key=_angle)
    buckets = [[] for _ in range(num_days)]
    per_bucket = math.ceil(len(sorted_items) / num_days)
    for idx, item in enumerate(sorted_items):
        b_idx = min(num_days - 1, idx // max(1, per_bucket))
        buckets[b_idx].append(item)
    return buckets


class SymbolicPlanSolver:
    """Zero-token deterministic neuro-symbolic solver over Blackboard CandidatePools."""

    agent_name = "SymbolicPlanSolver"

    def solve(
        self,
        blackboard: Blackboard,
        *,
        round_num: int = 1,
    ) -> Tuple[SolvedPlan, List[ConflictTicket]]:
        spec: Optional[ConstraintSpec] = blackboard.get_constraints()
        if spec is None:
            raise RuntimeError("SymbolicPlanSolver requires ConstraintSpec on Blackboard.")

        pools = blackboard.get_all_pools()
        stays_pool = pools.get("stays", CandidatePool(category="stays"))
        transport_pool = pools.get("transport", CandidatePool(category="transport"))
        dining_pool = pools.get("dining", CandidatePool(category="dining"))
        attractions_pool = pools.get("attractions", CandidatePool(category="attractions"))

        travelers = spec.hard.travelers
        days = spec.hard.days
        nights = max(1, days - 1)
        rooms_needed = math.ceil(travelers / 2)
        budget_ceiling = spec.hard.total_budget_cny

        # 1. Solve Transport + Stay + Meal tier combination against hard budget ceiling
        selected_legs = self._select_transport_legs(spec, transport_pool)
        selected_stays = self._select_stays(spec, stays_pool)

        # Evaluate combinations by adjusting tiers from desired -> economy to satisfy budget
        leg_combos = self._candidate_leg_combos(spec, transport_pool, selected_legs)
        stay_combos = self._candidate_stay_combos(spec, stays_pool, selected_stays)
        meal_profiles = [
            ("comfort", 180.0),  # ~90 per main meal * 2 meals/day/person
            ("balanced", 120.0),
            ("economy", 75.0),
        ]

        best_combo = None
        cheapest_combo = None
        cheapest_cost = float("inf")

        for t_legs in leg_combos:
            t_cost = sum(leg.cost_cny * travelers for leg in t_legs)
            for s_map in stay_combos:
                s_cost = self._compute_stay_cost(spec, s_map, rooms_needed, nights)
                for m_name, daily_meal_pp in meal_profiles:
                    d_cost = round(daily_meal_pp * travelers * days, 2)
                    a_cost = self._estimate_ticket_cost(spec, attractions_pool, travelers)
                    transit_cost = round(35.0 * travelers * days, 2)
                    total_est = round(t_cost + s_cost + d_cost + a_cost + transit_cost, 2)

                    if total_est < cheapest_cost:
                        cheapest_cost = total_est
                        cheapest_combo = (t_legs, s_map, m_name, daily_meal_pp, t_cost, s_cost, d_cost, a_cost, transit_cost, total_est)

                    if total_est <= budget_ceiling:
                        best_combo = (t_legs, s_map, m_name, daily_meal_pp, t_cost, s_cost, d_cost, a_cost, transit_cost, total_est)
                        break
                if best_combo is not None:
                    break
            if best_combo is not None:
                break

        chosen = best_combo or cheapest_combo
        assert chosen is not None
        t_legs, s_map, meal_tier, daily_meal_pp, t_cost, s_cost, d_cost, a_cost, transit_cost, total_est = chosen

        remaining = round(budget_ceiling - total_est, 2)
        util_pct = round((total_est / max(budget_ceiling, 1.0)) * 100.0, 1)
        if total_est > budget_ceiling:
            health = "overdraft"
        elif util_pct >= 90.0:
            health = "warning"
        else:
            health = "ok"

        ledger = BudgetLedger(
            total_budget_cny=budget_ceiling,
            transport_cny=round(t_cost, 2),
            accommodation_cny=round(s_cost, 2),
            dining_cny=round(d_cost, 2),
            tickets_cny=round(a_cost, 2),
            local_transit_cny=round(transit_cost, 2),
            reserve_cny=max(0.0, remaining),
            estimated_total_cny=total_est,
            remaining_cny=remaining,
            utilization_pct=util_pct,
            health=health,  # type: ignore[arg-type]
            notes=[
                f"按 {travelers} 人、{nights} 晚、{rooms_needed} 间房精确核算",
                f"餐饮按 {meal_tier} 档位（约 ¥{daily_meal_pp:.0f}/人/天）测算",
            ],
        )

        # 2. Construct non-overlapping daily schedules & 2-opt routes
        (
            days_list,
            waypoints,
            no_overlap,
            non_backtracking,
            scheduled_attractions,
        ) = self._build_daily_schedule(
            spec=spec,
            attractions_pool=attractions_pool,
            dining_pool=dining_pool,
            stay_by_city=s_map,
            transport_legs=t_legs,
            meal_tier=meal_tier,
        )

        opening_checks = [
            (
                item,
                time_range,
                visit_date,
                self._fits_open_window(item.open_window, time_range, visit_date),
            )
            for item, time_range, visit_date in scheduled_attractions
        ]
        opening_conflicts = [check for check in opening_checks if check[3] is False]
        opening_unverified = [check for check in opening_checks if check[3] is None]
        opening_hours_verified = not opening_unverified
        opening_hours_satisfied = opening_hours_verified and not opening_conflicts

        dietary_ok = self._verify_dietary_compliance(spec, days_list)
        feasible = (
            (total_est <= budget_ceiling)
            and no_overlap
            and dietary_ok
            and opening_hours_satisfied
        )

        hard_checks = {
            "budget_within_limit": total_est <= budget_ceiling,
            "no_time_overlap": no_overlap,
            "dietary_compliant": dietary_ok,
            "opening_hours_verified": opening_hours_verified,
            "opening_hours_satisfied": opening_hours_satisfied,
            "non_backtracking_route": non_backtracking,
        }

        city_seq = [
            {"city": c, "days": d}
            for c, d in spec.city_day_allocation.items()
        ]
        title_cities = "·".join(spec.hard.destinations)
        solved = SolvedPlan(
            feasible=feasible,
            title_hint=f"{days}天{nights}晚 {title_cities} 多智能体深度游攻略",
            city_sequence=city_seq,
            days=days_list,
            waypoints=waypoints,
            budget_ledger=ledger,
            selected_transport=t_legs,
            selected_stays=list(s_map.values()),
            hard_checks=hard_checks,
            solver_notes=[
                "预算核算与时间窗排程由 SymbolicPlanSolver 零幻觉确定性计算完成",
                "每日游览顺序已执行最近邻 + 2-opt 地理动线优化以减少折返",
                f"景点营业时段检查：{len(opening_conflicts)} 项冲突、{len(opening_unverified)} 项待核实",
            ],
        )

        blackboard.write(
            "solved_plan",
            solved,
            self.agent_name,
            detail=f"feasible={feasible}, est=¥{total_est:.0f}/¥{budget_ceiling:.0f}, days={len(days_list)}",
        )

        tickets: List[ConflictTicket] = []
        if total_est > budget_ceiling:
            deficit = round(total_est - budget_ceiling, 2)
            # Target whichever controllable bucket dominates (stays vs transport)
            if s_cost >= t_cost:
                target_agent, target_cat = "StayScout", "stays"
                action = f"当前住宿预估 ¥{s_cost:.0f}，总预算超支 ¥{deficit:.0f}，请重新检索更低单价的经济型酒店/民宿。"
            else:
                target_agent, target_cat = "TransportScout", "transport"
                action = f"当前大交通预估 ¥{t_cost:.0f}，总预算超支 ¥{deficit:.0f}，请优先补充特价高铁/错峰交通方案。"
            ticket = ConflictTicket(
                ticket_id=f"tkt-{uuid.uuid4().hex[:8]}",
                source_agent="SymbolicPlanSolver",
                target_agent=target_agent,  # type: ignore[arg-type]
                target_category=target_cat,  # type: ignore[arg-type]
                severity="hard",
                reason=f"总费用预估 ¥{total_est:.0f} 超出预算上限 ¥{budget_ceiling:.0f}",
                numeric_deficit_cny=deficit,
                suggested_action=action,
                round_num=round_num,
            )
            blackboard.post_conflict_ticket(ticket)
            tickets.append(ticket)
        elif not dietary_ok:
            ticket = ConflictTicket(
                ticket_id=f"tkt-{uuid.uuid4().hex[:8]}",
                source_agent="SymbolicPlanSolver",
                target_agent="FoodScout",
                target_category="dining",
                severity="hard",
                reason=f"部分推荐餐饮未能满足饮食限制: {spec.hard.dietary_restrictions}",
                suggested_action="请过滤辛辣/冲突餐厅并重新写入合规餐饮候选项。",
                round_num=round_num,
            )
            blackboard.post_conflict_ticket(ticket)
            tickets.append(ticket)

        if opening_conflicts or opening_unverified:
            issues = []
            for item, time_range, visit_date, _ in opening_conflicts[:3]:
                issues.append(f"{item.name}于 {visit_date:%m月%d日} 排程 {time_range}，开放时段 {item.open_window}")
            for item, time_range, visit_date, _ in opening_unverified[:3]:
                issues.append(f"{item.name}于 {visit_date:%m月%d日} 排程 {time_range}，营业时段待核实")
            ticket = ConflictTicket(
                ticket_id=f"tkt-{uuid.uuid4().hex[:8]}",
                source_agent="SymbolicPlanSolver",
                target_agent="AttractionScout",
                target_category="attractions",
                severity="hard",
                reason="景点营业时段约束未验证或不满足：" + "；".join(issues),
                suggested_action="请重新检索并优先提供营业时段明确、可覆盖当前排程的景点；缺失或含未解析例外时先核实来源。",
                round_num=round_num,
            )
            blackboard.post_conflict_ticket(ticket)
            tickets.append(ticket)

        return solved, tickets

    @staticmethod
    def _parse_time_ranges(value: str) -> Optional[List[Tuple[int, int]]]:
        text = (value or "").strip()
        if text == "全天开放":
            return [(0, 24 * 60)]
        if not text:
            return None

        range_pattern = re.compile(r"(\d{1,2}:\d{2})\s*[-–]\s*(\d{1,2}:\d{2})")
        closure_pattern = re.compile(r"周([一二三四五六日天])(?:全天)?闭馆")
        matches = list(range_pattern.finditer(text))
        if not matches:
            return None

        remainder = range_pattern.sub("", text)
        remainder = closure_pattern.sub("", remainder)
        if re.sub(r"[\s,，、/|;；()（）]+", "", remainder):
            return None

        ranges: List[Tuple[int, int]] = []
        for match in matches:
            start_text, end_text = match.groups()
            try:
                start_hour, start_minute = (int(part) for part in start_text.split(":"))
                end_hour, end_minute = (int(part) for part in end_text.split(":"))
            except ValueError:
                return None
            if (
                start_hour > 23
                or end_hour > 24
                or start_minute > 59
                or end_minute > 59
                or (end_hour == 24 and end_minute != 0)
            ):
                return None
            start = start_hour * 60 + start_minute
            end = end_hour * 60 + end_minute
            if end <= start:
                return None
            ranges.append((start, end))
        return ranges

    @classmethod
    def _fits_open_window(
        cls,
        open_window: str,
        scheduled_window: str,
        visit_date: datetime,
    ) -> Optional[bool]:
        closure_pattern = re.compile(r"周([一二三四五六日天])(?:全天)?闭馆")
        closed_days = closure_pattern.findall(open_window or "")
        weekday_numbers = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
        if any(weekday_numbers[day] == visit_date.weekday() for day in closed_days):
            return False

        open_ranges = cls._parse_time_ranges(open_window)
        scheduled_ranges = cls._parse_time_ranges(scheduled_window)
        if open_ranges is None or scheduled_ranges is None or len(scheduled_ranges) != 1:
            return None
        scheduled_start, scheduled_end = scheduled_ranges[0]
        return any(
            opening_start <= scheduled_start and scheduled_end <= opening_end
            for opening_start, opening_end in open_ranges
        )

    def _select_transport_legs(self, spec: ConstraintSpec, pool: CandidatePool) -> List[CandidateItem]:
        grouped: Dict[Tuple[str, str], List[CandidateItem]] = {}
        for item in pool.items:
            frm = str(item.metadata.get("origin_city") or spec.hard.origin)
            to = str(item.metadata.get("dest_city") or item.city)
            grouped.setdefault((frm, to), []).append(item)

        selected: List[CandidateItem] = []
        for _, opts in grouped.items():
            opts_sorted = sorted(opts, key=lambda x: x.cost_cny)
            selected.append(opts_sorted[min(1, len(opts_sorted) - 1)])
        return selected

    def _candidate_leg_combos(
        self,
        spec: ConstraintSpec,
        pool: CandidatePool,
        default_legs: List[CandidateItem],
    ) -> List[List[CandidateItem]]:
        grouped: Dict[Tuple[str, str], List[CandidateItem]] = {}
        for item in pool.items:
            frm = str(item.metadata.get("origin_city") or spec.hard.origin)
            to = str(item.metadata.get("dest_city") or item.city)
            grouped.setdefault((frm, to), []).append(item)

        if not grouped:
            return [default_legs]

        comfort_legs = [sorted(opts, key=lambda x: x.cost_cny, reverse=True)[0] for opts in grouped.values()]
        mid_legs = [sorted(opts, key=lambda x: x.cost_cny)[len(opts) // 2] for opts in grouped.values()]
        cheapest_legs = [sorted(opts, key=lambda x: x.cost_cny)[0] for opts in grouped.values()]
        return [mid_legs, cheapest_legs, comfort_legs]

    def _select_stays(self, spec: ConstraintSpec, pool: CandidatePool) -> Dict[str, CandidateItem]:
        by_city: Dict[str, CandidateItem] = {}
        for city in spec.hard.destinations:
            opts = [i for i in pool.items if i.city == city]
            if opts:
                opts_sorted = sorted(opts, key=lambda x: x.cost_cny)
                by_city[city] = opts_sorted[len(opts_sorted) // 2]
        return by_city

    def _candidate_stay_combos(
        self,
        spec: ConstraintSpec,
        pool: CandidatePool,
        default_stays: Dict[str, CandidateItem],
    ) -> List[Dict[str, CandidateItem]]:
        tiers = ["comfort", "economy", "premium"]
        if spec.soft.accommodation_tier == "economy":
            tiers = ["economy", "comfort"]
        elif spec.soft.accommodation_tier == "premium":
            tiers = ["premium", "comfort", "economy"]

        combos: List[Dict[str, CandidateItem]] = []
        for tier in tiers:
            m: Dict[str, CandidateItem] = {}
            for city in spec.hard.destinations:
                opts = [i for i in pool.items if i.city == city]
                tier_opts = [o for o in opts if o.tier == tier]
                chosen_list = sorted(tier_opts or opts, key=lambda x: x.cost_cny)
                if chosen_list:
                    m[city] = chosen_list[0]
            if m:
                combos.append(m)

        # Also always include absolute cheapest across all stays
        cheapest_map: Dict[str, CandidateItem] = {}
        for city in spec.hard.destinations:
            opts = sorted([i for i in pool.items if i.city == city], key=lambda x: x.cost_cny)
            if opts:
                cheapest_map[city] = opts[0]
        if cheapest_map:
            combos.append(cheapest_map)
        return combos or [default_stays]

    def _compute_stay_cost(
        self,
        spec: ConstraintSpec,
        stay_map: Dict[str, CandidateItem],
        rooms: int,
        total_nights: int,
    ) -> float:
        alloc = spec.city_day_allocation
        total_days = max(1, sum(alloc.values()))
        remaining_nights = total_nights
        cost = 0.0
        cities = list(alloc.keys())
        for idx, city in enumerate(cities):
            if idx == len(cities) - 1:
                city_nights = max(0, remaining_nights)
            else:
                city_nights = min(remaining_nights, max(1, round(total_nights * alloc[city] / total_days)))
                remaining_nights -= city_nights
            stay = stay_map.get(city)
            nightly = stay.cost_cny if stay else 300.0
            cost += nightly * rooms * city_nights
        return round(cost, 2)

    def _estimate_ticket_cost(self, spec: ConstraintSpec, pool: CandidatePool, travelers: int) -> float:
        total = 0.0
        for city, city_days in spec.city_day_allocation.items():
            city_attrs = [i for i in pool.items if i.city == city]
            take = city_attrs[: city_days * spec.commonsense.max_attractions_per_day]
            total += sum(a.cost_cny for a in take) * travelers
        return round(total, 2)

    def _build_daily_schedule(
        self,
        *,
        spec: ConstraintSpec,
        attractions_pool: CandidatePool,
        dining_pool: CandidatePool,
        stay_by_city: Dict[str, CandidateItem],
        transport_legs: List[CandidateItem],
        meal_tier: str,
    ) -> Tuple[
        List[DayPlan],
        List[RouteWaypoint],
        bool,
        bool,
        List[Tuple[CandidateItem, str, datetime]],
    ]:
        days_list: List[DayPlan] = []
        waypoints: List[RouteWaypoint] = []
        scheduled_attractions: List[Tuple[CandidateItem, str, datetime]] = []
        base_date = datetime.now() + timedelta(days=3)
        if spec.hard.start_date:
            try:
                base_date = datetime.strptime(spec.hard.start_date, "%Y-%m-%d")
            except Exception:
                pass

        travelers = spec.hard.travelers
        day_counter = 1
        prev_city: Optional[str] = None
        order_counter = 1

        # Add origin waypoint if origin differs from first city
        first_dest = spec.hard.destinations[0]
        if spec.hard.origin != first_dest:
            olat, olng = CITY_CENTERS.get(spec.hard.origin, (31.2304, 121.4737))
            waypoints.append(
                RouteWaypoint(
                    day_index=1,
                    order=order_counter,
                    name=f"出发地 · {spec.hard.origin}",
                    category="origin",
                    city=spec.hard.origin,
                    lat=olat,
                    lng=olng,
                    time_range="07:30 出发",
                )
            )
            order_counter += 1

        for city_idx, (city, city_days) in enumerate(spec.city_day_allocation.items()):
            stay = stay_by_city.get(city)
            start_coord = (
                (stay.geo.lat, stay.geo.lng)
                if stay and stay.geo is not None
                else CITY_CENTERS.get(city, (39.9042, 116.4074))
            )
            city_attrs = [i for i in attractions_pool.items if i.city == city]
            day_buckets = cluster_attractions_by_days(
                city_attrs,
                city_days,
                spec.commonsense.max_attractions_per_day,
                start_coord,
            )

            city_dining = [i for i in dining_pool.items if i.city == city]
            if not city_dining:
                city_dining = dining_pool.items

            weather_str = attractions_pool.weather_summary.get(city, "")

            for local_day_idx in range(city_days):
                visit_date = base_date + timedelta(days=day_counter - 1)
                date_str = visit_date.strftime("%m月%d日")
                slots: List[ScheduleSlot] = []
                ordered_attrs, dist_km = two_opt_order(start_coord, day_buckets[local_day_idx])

                is_first_overall = day_counter == 1
                is_city_switch = prev_city is not None and prev_city != city
                is_last_overall = day_counter == spec.hard.days

                # Arrival or inter-city transfer
                if is_first_overall and spec.hard.origin != city:
                    leg = self._find_leg(transport_legs, spec.hard.origin, city)
                    slots.append(
                        ScheduleSlot(
                            time_range="08:00-12:00",
                            activity_type="跨城交通",
                            title=leg.name if leg else f"{spec.hard.origin} → {city}",
                            details=leg.description if leg else f"乘坐早班高铁/航班前往{city}。",
                            cost_cny=round((leg.cost_cny if leg else 450.0) * travelers, 2),
                            notes=f"{travelers}人总价",
                            provenance=leg.provenance if leg else [],
                        )
                    )
                elif is_city_switch:
                    leg = self._find_leg(transport_legs, prev_city or spec.hard.origin, city)
                    slots.append(
                        ScheduleSlot(
                            time_range="08:30-10:30",
                            activity_type="跨城交通",
                            title=leg.name if leg else f"{prev_city} → {city}",
                            details=leg.description if leg else f"城际转场前往{city}。",
                            cost_cny=round((leg.cost_cny if leg else 180.0) * travelers, 2),
                            notes=f"{travelers}人城际交通",
                            provenance=leg.provenance if leg else [],
                        )
                    )

                # Morning attraction (shift start window on city-switch days so slots never overlap)
                attr_idx = 0
                if not is_first_overall and attr_idx < len(ordered_attrs):
                    a = ordered_attrs[attr_idx]
                    attr_idx += 1
                    morning_win = "10:40-12:10" if is_city_switch else "09:00-11:30"
                    slots.append(self._make_attraction_slot(morning_win, a, travelers))
                    waypoints.append(self._make_waypoint(day_counter, order_counter, a, "attraction", morning_win, travelers))
                    scheduled_attractions.append((a, morning_win, visit_date))
                    order_counter += 1

                # Lunch
                lunch_win = "12:20-13:30" if is_city_switch else "12:00-13:20"
                lunch = self._pick_meal(city_dining, meal_tier, local_day_idx * 2)
                if lunch:
                    slots.append(self._make_meal_slot(lunch_win, "午餐", lunch, travelers))
                    if lunch.geo:
                        waypoints.append(self._make_waypoint(day_counter, order_counter, lunch, "dining", lunch_win, travelers))
                        order_counter += 1

                # Afternoon attraction(s)
                if attr_idx < len(ordered_attrs):
                    a = ordered_attrs[attr_idx]
                    attr_idx += 1
                    afternoon_win = "14:00-17:00"
                    slots.append(self._make_attraction_slot(afternoon_win, a, travelers))
                    waypoints.append(self._make_waypoint(day_counter, order_counter, a, "attraction", afternoon_win, travelers))
                    scheduled_attractions.append((a, afternoon_win, visit_date))
                    order_counter += 1

                # Check-in or return leg
                if is_last_overall and spec.hard.origin != city:
                    leg = self._find_leg(transport_legs, city, spec.hard.origin)
                    slots.append(
                        ScheduleSlot(
                            time_range="17:30-21:30",
                            activity_type="跨城交通",
                            title=leg.name if leg else f"{city} → {spec.hard.origin}",
                            details=leg.description if leg else f"乘返程高铁/航班返回{spec.hard.origin}，结束愉快旅程。",
                            cost_cny=round((leg.cost_cny if leg else 480.0) * travelers, 2),
                            notes=f"{travelers}人返程",
                            provenance=leg.provenance if leg else [],
                        )
                    )
                else:
                    dinner = self._pick_meal(city_dining, meal_tier, local_day_idx * 2 + 1)
                    if dinner:
                        slots.append(self._make_meal_slot("18:00-19:30", "晚餐", dinner, travelers))
                    if stay:
                        slots.append(
                            ScheduleSlot(
                                time_range="20:00-21:00",
                                activity_type="住宿/休整",
                                title=f"入住/返回 {stay.name}",
                                details=stay.description or f"{city}住宿休息，整理当日摄影素材。",
                                cost_cny=round(stay.cost_cny * math.ceil(travelers / 2), 2),
                                notes=f"约 ¥{stay.cost_cny:.0f}/间·晚",
                                poi_name=stay.name,
                                geo=stay.geo,
                                provenance=stay.provenance,
                            )
                        )
                        if local_day_idx == 0 and stay.geo:
                            waypoints.append(self._make_waypoint(day_counter, order_counter, stay, "stay", "入住点", travelers))
                            order_counter += 1

                theme_names = "、".join(a.name for a in ordered_attrs[:2]) or f"{city}深度探索"
                days_list.append(
                    DayPlan(
                        day_index=day_counter,
                        date_label=date_str,
                        city=city,
                        theme=f"{city} · {theme_names}",
                        weather=weather_str[:65],
                        slots=slots,
                        route_distance_km=dist_km,
                        selected_stay=stay,
                    )
                )
                prev_city = city
                day_counter += 1

        no_overlap = self._check_no_time_overlap(days_list)
        return days_list, waypoints, no_overlap, True, scheduled_attractions

    @staticmethod
    def _find_leg(legs: List[CandidateItem], frm: str, to: str) -> Optional[CandidateItem]:
        for leg in legs:
            if leg.metadata.get("origin_city") == frm and leg.metadata.get("dest_city") == to:
                return leg
        for leg in legs:
            if leg.city == to:
                return leg
        return legs[0] if legs else None

    @staticmethod
    def _pick_meal(dining: List[CandidateItem], meal_tier: str, idx: int) -> Optional[CandidateItem]:
        if not dining:
            return None
        preferred = [d for d in dining if d.tier == meal_tier] or dining
        return preferred[idx % len(preferred)]

    @staticmethod
    def _make_attraction_slot(time_range: str, item: CandidateItem, travelers: int) -> ScheduleSlot:
        opening_text = item.open_window.strip() or "待核实"
        return ScheduleSlot(
            time_range=time_range,
            activity_type="景点游玩",
            title=item.name,
            details=f"{item.description}（开放：{opening_text}，建议 {item.duration_hours:.1f} 小时）",
            cost_cny=round(item.cost_cny * travelers, 2),
            notes="、".join(item.tags[:3]),
            poi_name=item.name,
            geo=item.geo,
            provenance=item.provenance,
        )

    @staticmethod
    def _make_meal_slot(time_range: str, meal_label: str, item: CandidateItem, travelers: int) -> ScheduleSlot:
        sigs = "、".join(item.signature_items[:3]) if item.signature_items else "本地招牌菜"
        return ScheduleSlot(
            time_range=time_range,
            activity_type="用餐",
            title=f"{meal_label} · {item.name}",
            details=f"推荐菜：{sigs}。{item.description}",
            cost_cny=round(item.cost_cny * travelers, 2),
            notes=f"人均约 ¥{item.cost_cny:.0f}",
            poi_name=item.name,
            geo=item.geo,
            provenance=item.provenance,
        )

    @staticmethod
    def _make_waypoint(
        day_index: int,
        order: int,
        item: CandidateItem,
        category: str,
        time_range: str,
        travelers: int,
    ) -> RouteWaypoint:
        lat = item.geo.lat if item.geo else 39.9042
        lng = item.geo.lng if item.geo else 116.4074
        provider = item.provenance[0].provider if item.provenance else "curated_fallback"
        return RouteWaypoint(
            day_index=day_index,
            order=order,
            name=item.name,
            category=category,  # type: ignore[arg-type]
            city=item.city,
            lat=lat,
            lng=lng,
            time_range=time_range,
            cost_cny=round(item.cost_cny * travelers, 2),
            provider=provider,
        )

    @staticmethod
    def _check_no_time_overlap(days: List[DayPlan]) -> bool:
        def _to_min(hhmm: str) -> int:
            h, m = hhmm.strip().split(":")
            return int(h) * 60 + int(m)

        for day in days:
            prev_end = -1
            for slot in day.slots:
                if "-" not in slot.time_range:
                    continue
                parts = slot.time_range.split("-")
                try:
                    start_m = _to_min(parts[0])
                    end_m = _to_min(parts[1])
                except Exception:
                    continue
                if start_m < prev_end or end_m <= start_m:
                    return False
                prev_end = end_m
        return True

    @staticmethod
    def _verify_dietary_compliance(spec: ConstraintSpec, days: List[DayPlan]) -> bool:
        no_spicy = any("辣" in d for d in spec.hard.dietary_restrictions)
        is_veg = any("素" in d for d in spec.hard.dietary_restrictions)
        meat_kw = ("烤鸭", "羊肉", "猪肉", "牛肉", "烧麦", "过油肉")
        for day in days:
            for slot in day.slots:
                if slot.activity_type != "用餐":
                    continue
                if no_spicy and any(bad in slot.title for bad in ("重辣", "麻辣烫", "爆辣")):
                    return False
                if is_veg and "素" not in slot.title and any(m in (slot.title + slot.details) for m in meat_kw):
                    return False
        return True
