from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from backend.aios_runtime.blackboard import Blackboard
from backend.aios_runtime.kernel import AIOSRuntime
from backend.aios_runtime.syscalls import LLMQuery, LLMResponse


def extract_json_block(text: str) -> Dict[str, Any]:
    """Extract the first valid JSON object from an LLM response."""
    if not text:
        return {}
    cleaned = text.strip()
    try:
        loaded = json.loads(cleaned)
        if isinstance(loaded, dict):
            return loaded
    except Exception:
        pass

    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        try:
            loaded = json.loads(fence_match.group(1))
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            loaded = json.loads(cleaned[start : end + 1])
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            pass
    return {}


class BaseAIOSAgent:
    """Base class for all AIOS Blackboard agents calling the kernel via Cerebrum syscalls."""

    agent_name: str = "BaseAgent"

    def __init__(self, runtime: AIOSRuntime) -> None:
        self.runtime = runtime

    async def call_llm(
        self,
        messages: List[Dict[str, Any]],
        *,
        model: Optional[str] = None,
        json_mode: bool = True,
        enable_search: bool = False,
        temperature: float = 0.35,
    ) -> LLMResponse:
        query = LLMQuery(
            messages=messages,
            model=model,
            message_return_type="json" if json_mode else "text",
            enable_search=enable_search,
            temperature=temperature,
        )
        return await self.runtime.llm_chat(self.agent_name, query)

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        return await self.runtime.llm_call_tool(self.agent_name, tool_name, arguments)

    def read_blackboard(self, blackboard: Blackboard, partition: str) -> Any:
        return blackboard.read(partition)
