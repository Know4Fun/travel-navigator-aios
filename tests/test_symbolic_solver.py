from __future__ import annotations

from typing import Optional

from backend.agents.symbolic_solver import SymbolicPlanSolver, two_opt_order
from backend.aios_runtime.blackboard import Blackboard
from backend.schemas.domain import (
    CandidateItem,
    CandidatePool,
    ConstraintSpec,
    GeoPoint,
    HardConstraints,
    SoftConstraints,
)


def _populate_basic_pools(
    bb: Blackboard,
    budget: float,
    attraction_open_window: Optional[str] = "07:00-22:00",
    start_date: Optional[str] = None,
) -> None:
    spec = ConstraintSpec(
        raw_prompt="北京3日游",
        hard=HardConstraints(
            origin="上海",
            destinations=["北京"],
            days=3,
            total_budget_cny=budget,
            start_date=start_date,
            travelers=2,
            dietary_restrictions=["不辣"],
        ),
        soft=SoftConstraints(themes=["历史古迹"]),
        city_day_allocation={"北京": 3},
    )
    bb.write("constraints", spec, "IntentParserAgent")
    opening_window_args = (
        {"open_window": attraction_open_window}
        if attraction_open_window is not None
        else {}
    )

    bb.write(
        "attractions",
        CandidatePool(
            category="attractions",
            items=[
                CandidateItem(
                    id="a1",
                    category="attractions",
                    city="北京",
                    name="故宫博物院",
                    **opening_window_args,
                    cost_cny=60,
                    geo=GeoPoint(lat=39.9163, lng=116.3972, city="北京"),
                ),
                CandidateItem(
                    id="a2",
                    category="attractions",
                    city="北京",
                    name="天坛公园",
                    **opening_window_args,
                    cost_cny=34,
                    geo=GeoPoint(lat=39.8822, lng=116.4066, city="北京"),
                ),
                CandidateItem(
                    id="a3",
                    category="attractions",
                    city="北京",
                    name="颐和园",
                    **opening_window_args,
                    cost_cny=60,
                    geo=GeoPoint(lat=39.9990, lng=116.2755, city="北京"),
                ),
                CandidateItem(
                    id="a4",
                    category="attractions",
                    city="北京",
                    name="景山公园",
                    **opening_window_args,
                    cost_cny=10,
                    geo=GeoPoint(lat=39.9277, lng=116.3968, city="北京"),
                ),
            ],
        ),
        "AttractionScout",
    )
    bb.write(
        "dining",
        CandidatePool(
            category="dining",
            items=[
                CandidateItem(
                    id="f1",
                    category="dining",
                    city="北京",
                    name="四季民福烤鸭",
                    tier="comfort",
                    cost_cny=120,
                    tags=["不辣"],
                    geo=GeoPoint(lat=39.9145, lng=116.4046, city="北京"),
                ),
                CandidateItem(
                    id="f2",
                    category="dining",
                    city="北京",
                    name="方砖厂炸酱面",
                    tier="economy",
                    cost_cny=35,
                    tags=["不辣"],
                    geo=GeoPoint(lat=39.9384, lng=116.4021, city="北京"),
                ),
            ],
        ),
        "FoodScout",
    )
    bb.write(
        "stays",
        CandidatePool(
            category="stays",
            items=[
                CandidateItem(
                    id="s1",
                    category="stays",
                    city="北京",
                    name="高价豪华酒店",
                    tier="premium",
                    cost_cny=900,
                    cost_unit="per_night_room",
                    geo=GeoPoint(lat=39.9073, lng=116.4408, city="北京"),
                ),
                CandidateItem(
                    id="s2",
                    category="stays",
                    city="北京",
                    name="经济精选酒店",
                    tier="economy",
                    cost_cny=260,
                    cost_unit="per_night_room",
                    geo=GeoPoint(lat=39.9369, lng=116.4027, city="北京"),
                ),
            ],
        ),
        "StayScout",
    )
    bb.write(
        "transport",
        CandidatePool(
            category="transport",
            items=[
                CandidateItem(
                    id="t1",
                    category="transport",
                    city="北京",
                    name="上海->北京高铁",
                    tier="comfort",
                    cost_cny=550,
                    metadata={"origin_city": "上海", "dest_city": "北京"},
                ),
                CandidateItem(
                    id="t2",
                    category="transport",
                    city="上海",
                    name="北京->上海高铁",
                    tier="comfort",
                    cost_cny=550,
                    metadata={"origin_city": "北京", "dest_city": "上海"},
                ),
            ],
        ),
        "TransportScout",
    )


def test_solver_satisfies_feasible_budget_and_no_overlap() -> None:
    bb = Blackboard()
    _populate_basic_pools(bb, budget=4500.0)
    solver = SymbolicPlanSolver()
    solved, tickets = solver.solve(bb, round_num=1)

    assert solved.feasible is True
    assert tickets == []
    assert solved.budget_ledger.estimated_total_cny <= 4500.0
    assert solved.hard_checks["no_time_overlap"] is True
    assert solved.hard_checks["budget_within_limit"] is True
    assert solved.hard_checks["opening_hours_verified"] is True
    assert solved.hard_checks["opening_hours_satisfied"] is True


def test_solver_targets_attraction_scout_when_scheduled_during_closed_hours() -> None:
    bb = Blackboard()
    _populate_basic_pools(bb, budget=4500.0, attraction_open_window="18:00-22:00")
    solver = SymbolicPlanSolver()

    solved, tickets = solver.solve(bb, round_num=1)

    assert solved.feasible is False
    assert solved.hard_checks["opening_hours_verified"] is True
    assert solved.hard_checks["opening_hours_satisfied"] is False
    assert any(
        ticket.target_category == "attractions" and "开放时段" in ticket.reason
        for ticket in tickets
    )


def test_solver_marks_missing_attraction_hours_unverified() -> None:
    bb = Blackboard()
    _populate_basic_pools(bb, budget=4500.0, attraction_open_window=None)
    solver = SymbolicPlanSolver()

    solved, tickets = solver.solve(bb, round_num=1)

    assert solved.feasible is False
    assert solved.hard_checks["opening_hours_verified"] is False
    assert solved.hard_checks["opening_hours_satisfied"] is False
    assert any(
        ticket.target_category == "attractions" and "待核实" in ticket.reason
        for ticket in tickets
    )



def test_solver_targets_attraction_scout_for_weekday_closure() -> None:
    bb = Blackboard()
    _populate_basic_pools(
        bb,
        budget=4500.0,
        attraction_open_window="08:00-22:00（周一闭馆）",
        start_date="2026-12-07",
    )
    solver = SymbolicPlanSolver()

    solved, tickets = solver.solve(bb, round_num=1)

    assert solved.feasible is False
    assert solved.hard_checks["opening_hours_verified"] is True
    assert solved.hard_checks["opening_hours_satisfied"] is False
    assert any("12月07日" in ticket.reason for ticket in tickets)


def test_attraction_open_window_defaults_to_unknown() -> None:
    item = CandidateItem(
        id="unknown-hours",
        category="attractions",
        city="北京",
        name="未提供营业时间的景点",
    )

    assert item.open_window == ""


def test_solver_emits_conflict_ticket_on_overdraft() -> None:
    bb = Blackboard()
    _populate_basic_pools(bb, budget=800.0)
    solver = SymbolicPlanSolver()
    solved, tickets = solver.solve(bb, round_num=1)

    assert solved.feasible is False
    assert solved.budget_ledger.health == "overdraft"
    assert len(tickets) == 1
    assert tickets[0].severity == "hard"
    assert tickets[0].numeric_deficit_cny and tickets[0].numeric_deficit_cny > 0


def test_two_opt_reduces_backtracking_distance() -> None:
    # A zigzag sequence along a line should be straightened by 2-opt
    start = (0.0, 0.0)
    pts = [
        CandidateItem(id="1", category="attractions", city="X", name="P1", geo=GeoPoint(lat=0.0, lng=0.30)),
        CandidateItem(id="2", category="attractions", city="X", name="P2", geo=GeoPoint(lat=0.0, lng=0.05)),
        CandidateItem(id="3", category="attractions", city="X", name="P3", geo=GeoPoint(lat=0.0, lng=0.25)),
        CandidateItem(id="4", category="attractions", city="X", name="P4", geo=GeoPoint(lat=0.0, lng=0.10)),
    ]
    ordered, dist_km = two_opt_order(start, pts)
    names = [p.name for p in ordered]
    assert names == ["P2", "P4", "P3", "P1"]
    assert dist_km < 36.0
