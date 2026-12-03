from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from backend.schemas.domain import ExecutionMode, utc_now_iso


class PartitionSnapshot(BaseModel):
    """Status of one Blackboard partition exposed to UI telemetry."""

    name: str
    version: int = 0
    state: Literal["empty", "fresh", "cached", "stale"] = "empty"
    updated_by: Optional[str] = None
    updated_at: Optional[str] = None
    item_count: int = 0


class AgentRunMetric(BaseModel):
    """Timing and execution telemetry for a single agent or solver step."""

    agent_name: str
    layer: Literal["intent", "scout", "solver", "critic", "narrator"]
    status: Literal["pending", "running", "completed", "cached", "retrying", "failed"] = "pending"
    model_used: str = ""
    start_ms: float = 0.0
    end_ms: float = 0.0
    duration_ms: float = 0.0
    cache_hit: bool = False
    tool_calls: int = 0
    revision_round: int = 0
    note: str = ""


class ExecutionTelemetry(BaseModel):
    """Full AIOS execution & Blackboard collaboration metrics for a run."""

    run_id: str
    execution_mode: ExecutionMode
    aios_runtime_mode: str = "standalone"
    total_duration_ms: float = 0.0
    negotiation_rounds: int = 1
    degraded: bool = False
    cache_hits: int = 0
    agent_metrics: List[AgentRunMetric] = Field(default_factory=list)
    partitions: List[PartitionSnapshot] = Field(default_factory=list)
    conflict_tickets: List[Dict[str, Any]] = Field(default_factory=list)
    bidirectional_pairs: List[str] = Field(default_factory=list)


class SSEEvent(BaseModel):
    """Server-Sent Event payload envelope."""

    event: Literal[
        "session_started",
        "blackboard_update",
        "agent_start",
        "tool_call",
        "agent_done",
        "solver_result",
        "conflict_ticket",
        "critic_result",
        "itinerary_ready",
        "error",
    ]
    timestamp: str = Field(default_factory=utc_now_iso)
    data: Dict[str, Any] = Field(default_factory=dict)


class BenchmarkResult(BaseModel):
    """Apples-to-apples comparison between serial and concurrent AIOS modes."""

    prompt: str
    provider_mode: str
    serial_total_ms: float
    concurrent_total_ms: float
    speedup_ratio: float
    time_reduction_pct: float
    meets_competition_target: bool
    serial_metrics: List[AgentRunMetric] = Field(default_factory=list)
    concurrent_metrics: List[AgentRunMetric] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
