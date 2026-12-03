# Travel Navigator (AIOS)

An AIOS-powered multi-agent travel planning system built on a **Blackboard** and neuro-symbolic architecture that decomposes travel requests into structured constraints, gathers live grounded candidate pools in parallel, solves hard budget and spatio-temporal constraints deterministically, negotiates conflicts via targeted resampling, and delivers an interactive itinerary with route maps and provenance.

## Language

### AIOS Blackboard & Shared Memory

**Blackboard**:
The versioned, partitioned shared workspace managed by the AIOS memory layer where all agents asynchronously read and write structured state (`ConstraintSpec`, `CandidatePool`, `ConflictTickets`, `SolvedPlan`, `AuditLog`) without hub-and-spoke message forwarding.
_Avoid_: GlobalState, TripContext, SharedBlob, CentralPrompt

**TravelRequest**:
A user's natural-language or voice-transcribed trip goal together with optional structured filters (destination, dates/duration, budget, travelers, travel style).
_Avoid_: Query, Input, UserPrompt

**ConstraintSpec**:
The structured specification written to the **Blackboard** by **IntentParserAgent**, explicitly separating hard constraints (origin, destinations, days, budget ceiling, party size, dietary bans), soft constraints (pace, style, photography/food focus), and commonsense rules (daily activity hours, non-backtracking).
_Avoid_: Requirements, Params, TravelConstraints

**CandidatePool**:
The partitioned collection of multi-option **CandidateItems** deposited concurrently onto the **Blackboard** by **ScoutAgents** across attractions, dining, stays, and transport, giving the solver combinatorial choices rather than a single rigid draft.
_Avoid_: Draft, EvidencePool, RawResults

**CandidateItem**:
A single grounded option (attraction, restaurant, hotel, or transport leg) inside the **CandidatePool**, carrying normalized cost, duration, opening window, coordinates, and a **ProvenanceRecord**.
_Avoid_: POI, Option, Record

**ProvenanceRecord**:
Metadata attached to a **CandidateItem** recording the tool provider (`dashscope_search`, `open_meteo`, `amap`, `osm_nominatim`, `osrm`, or `curated_fallback`), source citation/URL when available, and retrieval timestamp.
_Avoid_: SourceTag, CitationBlob

**ConflictTicket**:
A structured infeasibility or quality-gap signal posted onto the **Blackboard** by **SymbolicPlanSolver** or **ExperienceCritic**, identifying the violated constraint, numeric deficit (e.g., budget overdraft), and target **ScoutAgent** required to perform localized resampling.
_Avoid_: RevisionDirective, RejectMsg, Feedback

### Agents & Neuro-Symbolic Solver

**IntentParserAgent**:
The entry agent that transforms a **TravelRequest** (or follow-up edit) into a **ConstraintSpec** on the **Blackboard** and computes which **Blackboard** partitions are invalidated when constraints change.
_Avoid_: GlobalCoordinator, ChiefPlanner, MasterAgent

**ScoutAgent**:
An autonomous domain retrieval agent scheduled concurrently by the AIOS kernel that observes **ConstraintSpec** and **ConflictTickets** on the **Blackboard**, queries whitelisted tools, runs self-verification, and writes **CandidateItems** to its owned **CandidatePool** partition.
_Avoid_: Worker, SubAgent, SpecialistAgent

**AttractionScout**:
The **ScoutAgent** responsible for populating the attractions partition of the **CandidatePool** with sights, weather-aware suitability, ticket costs, visiting durations, opening windows, and coordinates.
_Avoid_: AttractionAgent, SightseeingAgent

**FoodScout**:
The **ScoutAgent** responsible for populating the dining partition of the **CandidatePool** with local restaurants, signature dishes, per-capita costs, dietary compliance, and coordinates.
_Avoid_: FoodieGuru, FoodAgent

**StayScout**:
The **ScoutAgent** responsible for populating the accommodation partition of the **CandidatePool** with hotels or homestays across price tiers, district convenience, nightly rates, and coordinates.
_Avoid_: AccommodationAgent, HotelAgent

**TransportScout**:
The **ScoutAgent** responsible for populating the transport partition of the **CandidatePool** with inter-city flights/high-speed rail and intra-city commuting options, durations, and costs.
_Avoid_: LogisticsPlanner, TransportAgent

**SymbolicPlanSolver**:
The deterministic neuro-symbolic constraint solver that operates over the **CandidatePool** to compute a feasible **SolvedPlan** satisfying hard budget limits, daily geographic clustering with 2-opt route ordering, and non-overlapping time windows—or posts **ConflictTickets** when no feasible combination exists.
_Avoid_: RouteOptimizerAgent, BudgetAgent, RuleChecker

**ExperienceCritic**:
An independent reviewer agent that audits a feasible **SolvedPlan** against soft constraints (personalization, daily pacing, culinary/cultural coherence, and **ProvenanceRecord** completeness), either approving it or posting a soft **ConflictTicket** onto the **Blackboard**.
_Avoid_: ReviewGate, QC, Judge

**ItineraryNarrator**:
The delivery agent that transforms an approved (or cap-degraded) **SolvedPlan** and **BudgetLedger** on the **Blackboard** into a polished, user-facing **Itinerary** without altering solved facts, prices, or times.
_Avoid_: ReportGenerator, Synthesizer

### Deliverables & Degradation

**SolvedPlan**:
The constraint-verified structured itinerary on the **Blackboard** produced by **SymbolicPlanSolver**, containing selected stays, transport legs, ordered daily time-slot blocks, map route geometry, and a balanced **BudgetLedger**.
_Avoid_: DraftSchedule, PlanObject

**BudgetLedger**:
The exact arithmetic cost breakdown inside **SolvedPlan** across inter-city transport, local transit, accommodation, dining, tickets, and reserve, with health status (`ok`, `warning`, or `overdraft`).
_Avoid_: ExpenseSheet, CostTable

**Itinerary**:
The final user-facing deliverable composed by **ItineraryNarrator** from a **SolvedPlan**, comprising an executive summary, day-by-day schedule table, interactive route map waypoints, **BudgetLedger**, source provenance badges, and any **UnverifiedNotice** markers.
_Avoid_: Guide, Report, FinalPlan

**UnverifiedNotice**:
An explicit caveat attached to an **Itinerary** when negotiation reaches the 5-round ceiling without resolving a **ConflictTicket**, surfacing what requires human confirmation instead of fabricating certainty.
_Avoid_: WarningNote, FallbackTag
