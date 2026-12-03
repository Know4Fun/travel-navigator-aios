from __future__ import annotations

from typing import Any, Dict, Optional

from backend.aios_runtime.access_manager import AccessManager
from backend.aios_runtime.blackboard import Blackboard
from backend.aios_runtime.llm_providers import (
    BaseLLMProvider,
    MockLLMProvider,
    OpenAICompatibleProvider,
)
from backend.aios_runtime.native_adapter import NativeAIOSAdapter
from backend.aios_runtime.scheduler import AgentScheduler
from backend.aios_runtime.syscalls import LLMQuery, LLMResponse, SyscallEnvelope
from backend.config import Settings
from backend.tools.base import ToolManager


class AIOSRuntime:
    """Unified AIOS Kernel facade providing Cerebrum-compatible syscalls.

    Cleanly switches between:
    - `standalone`: embedded protocol-compatible AIOS Kernel (Blackboard + Scheduler + ToolManager + AccessManager)
    - `native`: routes LLM/Tool syscalls to external agiresearch/AIOS server
    - `auto`: probes native AIOS server and falls back to standalone if unreachable
    """

    def __init__(
        self,
        settings: Settings,
        *,
        llm_provider: Optional[BaseLLMProvider] = None,
        tool_manager: Optional[ToolManager] = None,
    ) -> None:
        self.settings = settings
        self.access_manager = AccessManager()
        self.scheduler = AgentScheduler(max_concurrency=settings.max_concurrency)
        self.tool_manager = tool_manager or ToolManager(settings=settings, access_manager=self.access_manager)
        self.native_adapter = NativeAIOSAdapter(kernel_url=settings.aios_kernel_url)
        self._active_mode: str = "standalone"

        if llm_provider is not None:
            self.llm_provider = llm_provider
        elif settings.llm_provider == "mock" or not settings.llm_api_key:
            self.llm_provider = MockLLMProvider()
        else:
            self.llm_provider = OpenAICompatibleProvider(settings=settings)

    @property
    def active_mode(self) -> str:
        return self._active_mode

    def new_blackboard(self) -> Blackboard:
        return Blackboard(access_manager=self.access_manager)

    async def resolve_runtime_mode(self) -> str:
        if self.settings.aios_mode == "native":
            if await self.native_adapter.is_reachable():
                self._active_mode = "native"
                return "native"
            raise ConnectionError(
                f"AIOS_MODE=native requires reachable AIOS Kernel at {self.settings.aios_kernel_url}"
            )
        if self.settings.aios_mode == "auto":
            if await self.native_adapter.is_reachable():
                self._active_mode = "native"
                return "native"
        self._active_mode = "standalone"
        return "standalone"

    async def send_request(self, envelope: SyscallEnvelope) -> Any:
        """Cerebrum-compatible unified syscall entrypoint."""
        if envelope.query_type == "llm":
            query = LLMQuery.model_validate(envelope.payload)
            return await self.llm_chat(envelope.agent_name, query)
        if envelope.query_type == "tool":
            tool_name = envelope.payload["tool_name"]
            args = envelope.payload.get("arguments", {})
            return await self.llm_call_tool(envelope.agent_name, tool_name, args)
        raise ValueError(f"Unsupported AIOS syscall query_type: {envelope.query_type}")

    async def llm_chat(self, agent_name: str, query: LLMQuery) -> LLMResponse:
        if self._active_mode == "native":
            try:
                return await self.native_adapter.llm_chat(agent_name, query)
            except Exception:
                if self.settings.aios_mode == "native":
                    raise
        return await self.llm_provider.chat(query, agent_name)

    async def llm_call_tool(
        self,
        agent_name: str,
        tool_name: str,
        arguments: Dict[str, Any],
    ) -> Dict[str, Any]:
        # Always enforce local AccessManager ACL before execution
        self.access_manager.check_tool_access(agent_name, tool_name)
        return await self.tool_manager.execute(agent_name, tool_name, arguments)
