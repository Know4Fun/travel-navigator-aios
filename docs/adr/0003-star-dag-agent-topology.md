---
status: superseded by ADR-0005
---

# Star-Topology TripContext with Two-Layer Seven-Agent DAG

Earlier competition drafts diverged between 4-agent and 6-agent rosters and left inter-agent state ownership ambiguous. We decided to standardize on a star-topology **GlobalCoordinator** owning all writes to **TripContext**, orchestrating a two-layer DAG of six **SpecialistAgents**: four independent Layer-1 agents (**AttractionAgent**, **FoodAgent**, **AccommodationAgent**, **TransportAgent**) executing concurrently, followed by two dependent Layer-2 agents (**RouteOptimizerAgent**, **BudgetAgent**) that consume Layer-1 outputs.

## Considered Options

- **Peer-to-peer mesh messaging among specialists**: Increases risk of race conditions, conflicting budget mutations, and deadlocks under concurrent execution.
- **5-agent flat roster (folding route and accommodation into coordinator)**: Reduces specialist depth and weakens demonstration of explicit cross-stage DAG dependency constraints.

## Consequences

- Satisfies all OS competition structural rules by construction: 7 distinct agent types (≥4), 4 Layer-1 parallel subtasks (≥4), explicit Layer-1 → Layer-2 DAG dependencies, and 6 Coordinator–Specialist bidirectional feedback pairs (≥3).
- Any Layer-1 revision automatically invalidates dependent Layer-2 **SubtaskNodes** while preserving unaffected Layer-1 cached **EvidenceBundles**.
