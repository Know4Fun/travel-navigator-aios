---
status: accepted
---

# Dual-Mode AIOS Runtime with OpenAI-Compatible API Backend

Official `agiresearch/AIOS` and `Cerebrum` require a running external AIOS kernel server (typically on Linux with GPU/Ollama), whereas local development, grading, and GitHub users may lack a live AIOS server or GPU. We decided to introduce a unified `AIOSRuntime` abstraction supporting both a **Native Cerebrum/AIOS Adapter** (calling `aios_kernel_url` via `send_request` / `llm_chat` / `llm_call_tool`) and a **Standalone Embedded AIOS Kernel** (implementing the same `AgentScheduler`, `ContextManager`, `ToolManager`, `MemoryManager`, and `AccessManager` syscalls in-process). For model inference, the runtime uses OpenAI-compatible APIs (defaulting to Alibaba Cloud Bailian / DashScope `qwen` models via environment variables, supporting heterogeneous coordinator/specialist model tiers) plus a deterministic mock provider for offline testing.

## Considered Options

- **Native AIOS-only hard dependency**: Blocks local end-to-end execution and CI verification when an external AIOS server is absent.
- **Custom orchestrator without AIOS/Cerebrum protocol**: Fails to satisfy the OS competition requirement to build on the AIOS-Agent SDK interface.

## Consequences

- Agents only depend on the Cerebrum-compatible syscall facade and never import provider-specific LLM clients directly.
- API keys are read strictly from environment variables (`.env` gitignored) and never committed to source control.
