---
status: accepted
---

# Blackboard + Neuro-Symbolic Hybrid MAS on AIOS

Supersedes ADR-0003. Recent 2025–2026 literature (*arXiv:2510.01285*, *TravelPlanner*, *ChinaTravel* ICLR 2026) demonstrates two structural weaknesses in classic centralized Supervisor-only LLM architectures: supervisor context bottlenecks and LLM failure on hard mathematical/spatio-temporal constraints. We decided to adopt a **Blackboard + Neuro-Symbolic Hybrid MAS** mapped natively onto AIOS primitives:

1. **AIOS Shared Blackboard (`MemoryManager`)**: Versioned, partitioned shared memory (`ConstraintSpec`, `CandidatePool`, `ConflictTickets`, `SolvedPlan`, `AuditLog`) replaces hub-and-spoke text forwarding.
2. **Parallel Reactive Scouts (`AgentScheduler`)**: `IntentParserAgent` writes structured hard/soft/commonsense constraints to the **Blackboard**, waking four parallel **ScoutAgents** (`AttractionScout`, `FoodScout`, `StayScout`, `TransportScout`) that invoke real tools via `ToolManager` and deposit multi-option **CandidateItems** with **ProvenanceRecords** (not brittle single-choice prose).
3. **Neuro-Symbolic Solving & Bidirectional Negotiation**: A deterministic `SymbolicPlanSolver` solves hard constraints (total budget ceiling, daily geographic clustering + 2-opt route ordering, non-overlapping time windows) over the **CandidatePool**. When infeasible, it posts targeted **ConflictTickets** onto the **Blackboard**, waking only the bottleneck **ScoutAgent(s)** for localized resampling while reusing unaffected partitions.
4. **Independent Soft-Constraint Review & Delivery**: `ExperienceCritic` evaluates soft constraints (personalization, pacing, evidence coverage) and may post soft **ConflictTickets**; once converged (or at the 5-round cap with **UnverifiedNotice** degradation), `ItineraryNarrator` renders the final **Itinerary**.

## Considered Options

- **Classic Supervisor (`GlobalCoordinator + Specialists`)**: Mirrors the 2025 draft textually, but suffers from supervisor token multiplication and soft-LLM errors on hard budget/routing constraints.
- **Swarm Handoff**: Inherently sequential handoffs undermine ≥4-task parallelism and ≥20% speedup requirements.
- **Multi-Agent Debate**: Multiplies API cost and latency without deterministic hard-constraint guarantees.

## Consequences

- Deeply grounds OS concepts (shared memory IPC, versioned partitions, event/ticket signaling, dependency-aware parallel scheduling) directly inside the AIOS kernel layer.
- Exceeds all OS competition structural metrics: 7 distinct agent/solver roles (≥4), 4 parallel scout tasks (≥4), explicit blackboard dependency ordering, and true multi-pair bidirectional negotiation via **ConflictTickets** (≥3 pairs).
- Multi-turn user edits mutate `ConstraintSpec` on the **Blackboard**, invalidating only dependent partitions while preserving cached **CandidatePool** slices.
