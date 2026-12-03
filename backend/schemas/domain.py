from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

ExecutionMode = Literal["concurrent", "serial"]
ScoutCategory = Literal["attractions", "dining", "stays", "transport"]
AgentName = Literal[
    "IntentParserAgent",
    "AttractionScout",
    "FoodScout",
    "StayScout",
    "TransportScout",
    "SymbolicPlanSolver",
    "ExperienceCritic",
    "ItineraryNarrator",
]
BudgetHealth = Literal["ok", "warning", "overdraft"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProvenanceRecord(BaseModel):
    """Tool retrieval provenance stamped onto every grounded CandidateItem."""

    provider: str = Field(..., description="dashscope_search | open_meteo | amap | osm_nominatim | osrm | curated_fallback")
    source_title: str = ""
    source_url: Optional[str] = None
    fetched_at: str = Field(default_factory=utc_now_iso)
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)


class TravelRequest(BaseModel):
    """User trip goal plus optional structured filters from UI pills."""

    prompt: str = Field(..., min_length=1)
    destination: Optional[str] = None
    origin: Optional[str] = None
    days: Optional[int] = Field(default=None, ge=1, le=14)
    budget_cny: Optional[float] = Field(default=None, gt=0)
    travelers: Optional[int] = Field(default=None, ge=1, le=20)
    preferences: List[str] = Field(default_factory=list)
    execution_mode: ExecutionMode = "concurrent"
    model_preset: Optional[str] = None


class HardConstraints(BaseModel):
    origin: str = "上海"
    destinations: List[str] = Field(default_factory=lambda: ["北京"])
    days: int = Field(default=3, ge=1, le=14)
    start_date: Optional[str] = None
    total_budget_cny: float = Field(default=5000.0, gt=0)
    travelers: int = Field(default=2, ge=1, le=20)
    dietary_restrictions: List[str] = Field(default_factory=list)
    mobility_notes: List[str] = Field(default_factory=list)


class SoftConstraints(BaseModel):
    pace: Literal["relaxed", "balanced", "intensive"] = "balanced"
    themes: List[str] = Field(default_factory=list)
    avoid: List[str] = Field(default_factory=list)
    accommodation_tier: Literal["economy", "comfort", "premium"] = "comfort"
    transport_preference: str = "高铁/航班兼顾"


class CommonsenseConstraints(BaseModel):
    daily_start_hour: int = 9
    daily_end_hour: int = 20
    max_attractions_per_day: int = 3
    avoid_backtracking: bool = True
    reserve_ratio: float = 0.05


class ConstraintSpec(BaseModel):
    """Structured hard, soft, and commonsense constraints on the Blackboard."""

    raw_prompt: str
    hard: HardConstraints
    soft: SoftConstraints = Field(default_factory=SoftConstraints)
    commonsense: CommonsenseConstraints = Field(default_factory=CommonsenseConstraints)
    active_scouts: List[ScoutCategory] = Field(
        default_factory=lambda: ["attractions", "dining", "stays", "transport"]
    )
    city_day_allocation: Dict[str, int] = Field(default_factory=dict)


class GeoPoint(BaseModel):
    lat: float
    lng: float
    address: str = ""
    city: str = ""


class CandidateItem(BaseModel):
    """A single grounded option inside a CandidatePool partition."""

    id: str
    category: ScoutCategory
    city: str
    name: str
    tier: Literal["economy", "comfort", "premium"] = "comfort"
    cost_cny: float = Field(default=0.0, ge=0.0)
    cost_unit: Literal["per_person", "per_night_room", "total_trip", "per_meal_person"] = "per_person"
    duration_hours: float = Field(default=2.0, ge=0.0)
    open_window: str = "09:00-17:30"
    tags: List[str] = Field(default_factory=list)
    description: str = ""
    signature_items: List[str] = Field(default_factory=list)
    geo: Optional[GeoPoint] = None
    provenance: List[ProvenanceRecord] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class CandidatePool(BaseModel):
    """Multi-option candidate collection produced by one ScoutAgent."""

    category: ScoutCategory
    items: List[CandidateItem] = Field(default_factory=list)
    weather_summary: Dict[str, str] = Field(default_factory=dict)
    self_check_passed: bool = True
    self_check_notes: List[str] = Field(default_factory=list)
    generated_at: str = Field(default_factory=utc_now_iso)


class ConflictTicket(BaseModel):
    """Structured infeasibility or soft-gap signal posted onto the Blackboard."""

    ticket_id: str
    source_agent: Literal["SymbolicPlanSolver", "ExperienceCritic"]
    target_agent: Literal["AttractionScout", "FoodScout", "StayScout", "TransportScout"]
    target_category: ScoutCategory
    severity: Literal["hard", "soft"]
    reason: str
    numeric_deficit_cny: Optional[float] = None
    suggested_action: str
    round_num: int = 1
    resolved: bool = False
    created_at: str = Field(default_factory=utc_now_iso)


class BudgetLedger(BaseModel):
    """Exact arithmetic breakdown computed by SymbolicPlanSolver."""

    total_budget_cny: float
    transport_cny: float = 0.0
    accommodation_cny: float = 0.0
    dining_cny: float = 0.0
    tickets_cny: float = 0.0
    local_transit_cny: float = 0.0
    reserve_cny: float = 0.0
    estimated_total_cny: float = 0.0
    remaining_cny: float = 0.0
    utilization_pct: float = 0.0
    health: BudgetHealth = "ok"
    notes: List[str] = Field(default_factory=list)


class ScheduleSlot(BaseModel):
    """Single non-overlapping time-slot block in a daily itinerary."""

    time_range: str
    activity_type: Literal["跨城交通", "市内交通", "景点游玩", "用餐", "住宿/休整", "自由活动"]
    title: str
    details: str
    cost_cny: float = 0.0
    notes: str = ""
    poi_name: Optional[str] = None
    geo: Optional[GeoPoint] = None
    provenance: List[ProvenanceRecord] = Field(default_factory=list)


class DayPlan(BaseModel):
    day_index: int
    date_label: str
    city: str
    theme: str
    weather: str = ""
    slots: List[ScheduleSlot] = Field(default_factory=list)
    route_distance_km: float = 0.0
    selected_stay: Optional[CandidateItem] = None


class RouteWaypoint(BaseModel):
    day_index: int
    order: int
    name: str
    category: Literal["origin", "stay", "attraction", "dining", "transit"]
    city: str
    lat: float
    lng: float
    time_range: str = ""
    cost_cny: float = 0.0
    provider: str = "curated_fallback"


class SolvedPlan(BaseModel):
    """Constraint-verified structured plan produced by SymbolicPlanSolver."""

    feasible: bool
    title_hint: str
    city_sequence: List[Dict[str, Any]] = Field(default_factory=list)
    days: List[DayPlan] = Field(default_factory=list)
    waypoints: List[RouteWaypoint] = Field(default_factory=list)
    budget_ledger: BudgetLedger
    selected_transport: List[CandidateItem] = Field(default_factory=list)
    selected_stays: List[CandidateItem] = Field(default_factory=list)
    hard_checks: Dict[str, bool] = Field(default_factory=dict)
    solver_notes: List[str] = Field(default_factory=list)


class CriticVerdict(BaseModel):
    approved: bool
    score: float = Field(default=88.0, ge=0.0, le=100.0)
    summary: str = ""
    tickets: List[ConflictTicket] = Field(default_factory=list)


class UnverifiedNotice(BaseModel):
    category: str
    message: str
    requires_human_confirmation: bool = True


class Itinerary(BaseModel):
    """Final user-facing deliverable saved and rendered by the UI."""

    title: str
    subtitle: str
    executive_summary: str
    city_route_summary: str
    markdown_report: str
    solved_plan: SolvedPlan
    unverified_notices: List[UnverifiedNotice] = Field(default_factory=list)
    tips: List[str] = Field(default_factory=list)
    provenance_summary: List[ProvenanceRecord] = Field(default_factory=list)
    generated_at: str = Field(default_factory=utc_now_iso)
