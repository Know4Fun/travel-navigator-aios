from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

from backend.aios_runtime.access_manager import AccessManager
from backend.schemas.domain import (
    CandidatePool,
    ConflictTicket,
    ConstraintSpec,
    CriticVerdict,
    Itinerary,
    ScoutCategory,
    SolvedPlan,
    utc_now_iso,
)
from backend.schemas.telemetry import PartitionSnapshot

ALL_PARTITIONS = (
    "constraints",
    "attractions",
    "dining",
    "stays",
    "transport",
    "solved_plan",
    "conflict_tickets",
    "critic_verdict",
    "itinerary",
)


def compute_partition_input_hash(category: ScoutCategory, spec: ConstraintSpec) -> str:
    """Hash only the constraint slice relevant to a given Scout partition.

    Changing e.g. dietary_restrictions alters `dining` hash without invalidating
    `attractions`, `stays`, or `transport`.
    """
    common = {
        "destinations": spec.hard.destinations,
        "days": spec.hard.days,
        "start_date": spec.hard.start_date,
        "travelers": spec.hard.travelers,
        "city_day_allocation": spec.city_day_allocation,
    }
    if category == "attractions":
        slice_obj = {
            **common,
            "themes": spec.soft.themes,
            "pace": spec.soft.pace,
            "avoid": spec.soft.avoid,
            "mobility_notes": spec.hard.mobility_notes,
            "budget_slice": round(spec.hard.total_budget_cny, -2) if spec.hard.total_budget_cny < 2500 else "standard",
        }
    elif category == "dining":
        slice_obj = {
            **common,
            "dietary_restrictions": spec.hard.dietary_restrictions,
            "themes": [t for t in spec.soft.themes if any(k in t for k in ("吃", "食", "餐", "菜", "味", "food", "dining"))],
            "budget_tier": "economy" if spec.hard.total_budget_cny / max(spec.hard.days * spec.hard.travelers, 1) < 400 else "standard",
        }
    elif category == "stays":
        slice_obj = {
            **common,
            "total_budget_cny": spec.hard.total_budget_cny,
            "accommodation_tier": spec.soft.accommodation_tier,
        }
    else:  # transport
        slice_obj = {
            **common,
            "origin": spec.hard.origin,
            "total_budget_cny": spec.hard.total_budget_cny,
            "transport_preference": spec.soft.transport_preference,
        }
    serialized = json.dumps(slice_obj, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]


@dataclass
class PartitionEntry:
    name: str
    value: Any = None
    version: int = 0
    state: str = "empty"  # "empty" | "fresh" | "cached" | "stale"
    updated_by: Optional[str] = None
    updated_at: Optional[str] = None
    input_hash: Optional[str] = None


@dataclass
class AuditEntry:
    timestamp: str
    actor: str
    action: str
    partition: str
    version: int
    detail: str = ""


class Blackboard:
    """AIOS MemoryManager shared Blackboard with versioned partitions and selective invalidation."""

    def __init__(self, access_manager: Optional[AccessManager] = None) -> None:
        self.access_manager = access_manager or AccessManager()
        self.partitions: Dict[str, PartitionEntry] = {
            name: PartitionEntry(name=name) for name in ALL_PARTITIONS
        }
        self.partitions["conflict_tickets"].value = []
        self.audit_log: List[AuditEntry] = []

    def write(
        self,
        partition: str,
        value: Any,
        agent_name: str,
        *,
        input_hash: Optional[str] = None,
        detail: str = "",
    ) -> int:
        if partition not in self.partitions:
            raise KeyError(f"Unknown Blackboard partition: {partition}")
        self.access_manager.check_partition_write(agent_name, partition)

        entry = self.partitions[partition]
        entry.version += 1
        entry.value = value
        entry.state = "fresh"
        entry.updated_by = agent_name
        entry.updated_at = utc_now_iso()
        if input_hash is not None:
            entry.input_hash = input_hash

        self.audit_log.append(
            AuditEntry(
                timestamp=entry.updated_at,
                actor=agent_name,
                action="write",
                partition=partition,
                version=entry.version,
                detail=detail,
            )
        )
        return entry.version

    def read(self, partition: str) -> Any:
        if partition not in self.partitions:
            raise KeyError(f"Unknown Blackboard partition: {partition}")
        return self.partitions[partition].value

    def post_conflict_ticket(self, ticket: ConflictTicket) -> int:
        self.access_manager.check_partition_write(ticket.source_agent, "conflict_tickets")
        tickets: List[ConflictTicket] = list(self.partitions["conflict_tickets"].value or [])
        tickets.append(ticket)
        return self.write(
            "conflict_tickets",
            tickets,
            ticket.source_agent,
            detail=f"{ticket.severity} ticket -> {ticket.target_agent}: {ticket.reason}",
        )

    def resolve_tickets_for(self, target_category: ScoutCategory, agent_name: str) -> None:
        tickets: List[ConflictTicket] = list(self.partitions["conflict_tickets"].value or [])
        changed = False
        for t in tickets:
            if t.target_category == target_category and not t.resolved:
                t.resolved = True
                changed = True
        if changed:
            entry = self.partitions["conflict_tickets"]
            entry.version += 1
            entry.updated_at = utc_now_iso()
            self.audit_log.append(
                AuditEntry(
                    timestamp=entry.updated_at,
                    actor=agent_name,
                    action="resolve_tickets",
                    partition="conflict_tickets",
                    version=entry.version,
                    detail=f"Resolved tickets for {target_category}",
                )
            )

    def open_tickets(self) -> List[ConflictTicket]:
        tickets: List[ConflictTicket] = self.partitions["conflict_tickets"].value or []
        return [t for t in tickets if not t.resolved]

    def open_tickets_for(self, category: ScoutCategory) -> List[ConflictTicket]:
        return [t for t in self.open_tickets() if t.target_category == category]

    def invalidate_for_new_constraints(self, new_spec: ConstraintSpec) -> Set[ScoutCategory]:
        """Compute affected Scout partitions on multi-turn constraint updates and mark others cached."""
        affected: Set[ScoutCategory] = set()
        for category in ("attractions", "dining", "stays", "transport"):
            entry = self.partitions[category]
            desired_hash = compute_partition_input_hash(category, new_spec)  # type: ignore[arg-type]
            if category not in new_spec.active_scouts:
                continue
            if entry.value is not None and entry.input_hash == desired_hash and entry.state != "stale":
                entry.state = "cached"
                self.audit_log.append(
                    AuditEntry(
                        timestamp=utc_now_iso(),
                        actor="IntentParserAgent",
                        action="cache_hit",
                        partition=category,
                        version=entry.version,
                        detail="Constraints for partition unchanged; reusing cached CandidatePool",
                    )
                )
            else:
                if entry.value is not None:
                    entry.state = "stale"
                affected.add(category)  # type: ignore[arg-type]

        # Downstream solver/critic/itinerary always become stale when any input changes or re-evaluation is requested
        for downstream in ("solved_plan", "critic_verdict", "itinerary"):
            if self.partitions[downstream].value is not None:
                self.partitions[downstream].state = "stale"

        return affected

    def mark_stale(self, partitions: List[str], actor: str, reason: str) -> None:
        for p in partitions:
            if p in self.partitions and self.partitions[p].value is not None:
                self.partitions[p].state = "stale"
                self.audit_log.append(
                    AuditEntry(
                        timestamp=utc_now_iso(),
                        actor=actor,
                        action="invalidate",
                        partition=p,
                        version=self.partitions[p].version,
                        detail=reason,
                    )
                )

    def get_constraints(self) -> Optional[ConstraintSpec]:
        return self.read("constraints")

    def get_candidate_pool(self, category: ScoutCategory) -> Optional[CandidatePool]:
        return self.read(category)

    def get_all_pools(self) -> Dict[ScoutCategory, CandidatePool]:
        pools: Dict[ScoutCategory, CandidatePool] = {}
        for cat in ("attractions", "dining", "stays", "transport"):
            val = self.read(cat)
            if isinstance(val, CandidatePool):
                pools[cat] = val  # type: ignore[index]
        return pools

    def get_solved_plan(self) -> Optional[SolvedPlan]:
        return self.read("solved_plan")

    def get_critic_verdict(self) -> Optional[CriticVerdict]:
        return self.read("critic_verdict")

    def get_itinerary(self) -> Optional[Itinerary]:
        return self.read("itinerary")

    def snapshots(self) -> List[PartitionSnapshot]:
        result: List[PartitionSnapshot] = []
        for name in ALL_PARTITIONS:
            entry = self.partitions[name]
            count = 0
            if isinstance(entry.value, CandidatePool):
                count = len(entry.value.items)
            elif isinstance(entry.value, list):
                count = len(entry.value)
            elif isinstance(entry.value, SolvedPlan):
                count = len(entry.value.days)
            elif entry.value is not None:
                count = 1
            result.append(
                PartitionSnapshot(
                    name=name,
                    version=entry.version,
                    state=entry.state,  # type: ignore[arg-type]
                    updated_by=entry.updated_by,
                    updated_at=entry.updated_at,
                    item_count=count,
                )
            )
        return result

    def to_serializable(self) -> Dict[str, Any]:
        def _dump(val: Any) -> Any:
            if hasattr(val, "model_dump"):
                return val.model_dump()
            if isinstance(val, list):
                return [_dump(x) for x in val]
            return val

        return {
            "partitions": {
                k: {
                    "version": v.version,
                    "state": v.state,
                    "updated_by": v.updated_by,
                    "updated_at": v.updated_at,
                    "input_hash": v.input_hash,
                    "value": _dump(v.value),
                }
                for k, v in self.partitions.items()
            }
        }

    @classmethod
    def from_serializable(cls, data: Dict[str, Any], access_manager: Optional[AccessManager] = None) -> "Blackboard":
        bb = cls(access_manager=access_manager)
        raw_parts = data.get("partitions", {})
        for name, pdata in raw_parts.items():
            if name not in bb.partitions:
                continue
            entry = bb.partitions[name]
            entry.version = pdata.get("version", 0)
            entry.state = pdata.get("state", "empty")
            entry.updated_by = pdata.get("updated_by")
            entry.updated_at = pdata.get("updated_at")
            entry.input_hash = pdata.get("input_hash")
            val = pdata.get("value")
            if val is None:
                entry.value = [] if name == "conflict_tickets" else None
            elif name == "constraints":
                entry.value = ConstraintSpec.model_validate(val)
            elif name in ("attractions", "dining", "stays", "transport"):
                entry.value = CandidatePool.model_validate(val)
            elif name == "solved_plan":
                entry.value = SolvedPlan.model_validate(val)
            elif name == "conflict_tickets":
                entry.value = [ConflictTicket.model_validate(item) for item in val]
            elif name == "critic_verdict":
                entry.value = CriticVerdict.model_validate(val)
            elif name == "itinerary":
                entry.value = Itinerary.model_validate(val)
        return bb
