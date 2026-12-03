from __future__ import annotations

import time
from typing import Any, Dict, Optional

import httpx

from backend.aios_runtime.syscalls import LLMQuery, LLMResponse


class NativeAIOSAdapter:
    """Adapter communicating with an external agiresearch/AIOS Kernel server.

    Supports both installed `cerebrum` Python SDK (when present) and direct
    AIOS Kernel HTTP syscall protocol (`aios_kernel_url` + `send_request`).
    """

    def __init__(self, kernel_url: str, timeout_s: float = 30.0) -> None:
        self.kernel_url = kernel_url.rstrip("/")
        self.timeout_s = timeout_s
        self._cerebrum_send_request = self._try_import_cerebrum()

    @staticmethod
    def _try_import_cerebrum() -> Optional[Any]:
        try:
            from cerebrum.utils.communication import send_request  # type: ignore

            return send_request
        except Exception:
            return None

    async def is_reachable(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                resp = await client.get(f"{self.kernel_url}/health")
                return resp.status_code < 500
        except Exception:
            return False

    async def llm_chat(self, agent_name: str, query: LLMQuery) -> LLMResponse:
        start = time.monotonic()
        payload: Dict[str, Any] = {
            "agent_name": agent_name,
            "query_type": "llm",
            "query_data": {
                "messages": query.messages,
                "tools": query.tools,
                "message_return_type": query.message_return_type,
                "model": query.model,
            },
        }
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            resp = await client.post(f"{self.kernel_url}/query", json=payload)
            resp.raise_for_status()
            body = resp.json()

        latency_ms = round((time.monotonic() - start) * 1000.0, 2)
        response_data = body.get("response") or body
        return LLMResponse(
            response_message=response_data.get("response_message") or str(response_data),
            tool_calls=response_data.get("tool_calls"),
            model_used=query.model or "aios-kernel",
            latency_ms=latency_ms,
            raw=body,
        )

    async def call_tool(self, agent_name: str, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "agent_name": agent_name,
            "query_type": "tool",
            "query_data": {
                "tool_name": tool_name,
                "tool_input": arguments,
            },
        }
        async with httpx.AsyncClient(timeout=self.timeout_s) as client:
            resp = await client.post(f"{self.kernel_url}/query", json=payload)
            resp.raise_for_status()
            return resp.json()
