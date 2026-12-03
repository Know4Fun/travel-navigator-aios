from __future__ import annotations

import pytest

from backend.aios_runtime.access_manager import AccessManager, AccessPolicyError
from backend.aios_runtime.blackboard import Blackboard
from backend.schemas.domain import (
    CandidateItem,
    CandidatePool,
    CommonsenseConstraints,
    ConstraintSpec,
    HardConstraints,
    SoftConstraints,
)


def _sample_spec(*, dietary: list[str] | None = None, budget: float = 6000.0) -> ConstraintSpec:
    return ConstraintSpec(
        raw_prompt="测试",
        hard=HardConstraints(
            origin="上海",
            destinations=["大同", "北京"],
            days=5,
            total_budget_cny=budget,
            travelers=2,
            dietary_restrictions=dietary or [],
        ),
        soft=SoftConstraints(themes=["历史古迹", "拍照"]),
        commonsense=CommonsenseConstraints(),
        city_day_allocation={"大同": 2, "北京": 3},
    )


def test_blackboard_acl_blocks_cross_partition_writes() -> None:
    bb = Blackboard(AccessManager())
    with pytest.raises(AccessPolicyError):
        bb.write("dining", CandidatePool(category="dining"), "StayScout")

    am = bb.access_manager
    with pytest.raises(AccessPolicyError):
        am.check_tool_access("FoodScout", "plan_route")


def test_selective_invalidation_keeps_unaffected_scouts_cached() -> None:
    bb = Blackboard(AccessManager())
    spec1 = _sample_spec(dietary=[])
    affected1 = bb.invalidate_for_new_constraints(spec1)
    assert affected1 == {"attractions", "dining", "stays", "transport"}

    from backend.aios_runtime.blackboard import compute_partition_input_hash

    for cat, agent in [
        ("attractions", "AttractionScout"),
        ("dining", "FoodScout"),
        ("stays", "StayScout"),
        ("transport", "TransportScout"),
    ]:
        pool = CandidatePool(
            category=cat,  # type: ignore[arg-type]
            items=[
                CandidateItem(
                    id=f"{cat}-1",
                    category=cat,  # type: ignore[arg-type]
                    city="北京",
                    name="测试项",
                    cost_cny=100.0,
                )
            ],
        )
        bb.write(cat, pool, agent, input_hash=compute_partition_input_hash(cat, spec1))  # type: ignore[arg-type]

    # Follow-up change ONLY alters dietary_restrictions
    spec2 = _sample_spec(dietary=["不辣"])
    affected2 = bb.invalidate_for_new_constraints(spec2)

    assert affected2 == {"dining"}
    assert bb.partitions["attractions"].state == "cached"
    assert bb.partitions["stays"].state == "cached"
    assert bb.partitions["transport"].state == "cached"
    assert bb.partitions["dining"].state == "stale"


def test_blackboard_roundtrip_serialization() -> None:
    bb = Blackboard(AccessManager())
    spec = _sample_spec()
    bb.write("constraints", spec, "IntentParserAgent")
    raw = bb.to_serializable()
    restored = Blackboard.from_serializable(raw)
    assert restored.get_constraints() is not None
    assert restored.get_constraints().hard.destinations == ["大同", "北京"]
