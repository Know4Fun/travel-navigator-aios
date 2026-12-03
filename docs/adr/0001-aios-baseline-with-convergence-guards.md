---
status: accepted
---

# Adopt 2025 AIOS Competition Architecture with Convergence Guards

The workspace contains both the 2025 OS Competition architecture (AIOS + Cerebrum multi-agent Travel Navigator) and a 2026 roadshow iteration (OpenClaw + IntentGraph + CriticLoop). We decided to reproduce the 2025 AIOS + Cerebrum architecture as the faithful runtime baseline so every OS competition requirement (≥4 agents, ≥4 parallel subtasks, ≥3 bidirectional pairs, DAG dependencies, ≥20% concurrent speedup, and the Travel Navigator Web UI) is met, while folding in three runtime-agnostic convergence mechanisms from the 2026 design: partial affected-subgraph replanning, deterministic rule pre-gating (budget, time, schema, geo feasibility), and a hard review-round cap with degraded delivery markers.

## Considered Options

- **Pure 2025 AIOS reproduction**: Faithful to the original report, but pure LLM-only critique on 7B/4B edge models risks non-converging rejection loops and redundant full-graph re-execution.
- **2026 OpenClaw architecture**: Drops AIOS and Cerebrum entirely, diverging from the stated AIOS OS-competition topic.

## Consequences

- The scheduler must track node-level input constraints, dependency edges, and cached artifacts so invalidation targets only affected subgraphs.
- Coordinator review runs as a two-stage gate (deterministic rules before LLM scrutiny) with an explicit round limit so every planning request terminates deterministically.
