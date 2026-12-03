from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class LLMQuery(BaseModel):
    """Cerebrum-compatible LLM syscall query payload."""

    messages: List[Dict[str, Any]]
    model: Optional[str] = None
    tools: Optional[List[Dict[str, Any]]] = None
    message_return_type: str = "text"  # "text" | "json"
    enable_search: bool = False
    temperature: float = 0.4
    max_tokens: int = 2400
    metadata: Dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    """Cerebrum-compatible LLM syscall response payload."""

    response_message: Optional[str] = None
    tool_calls: Optional[List[Dict[str, Any]]] = None
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    model_used: str = ""
    latency_ms: float = 0.0
    raw: Dict[str, Any] = Field(default_factory=dict)


@dataclass
class SyscallEnvelope:
    """Uniform syscall message routed via send_request (Cerebrum-style)."""

    agent_name: str
    query_type: str  # "llm" | "tool" | "memory"
    payload: Dict[str, Any] = field(default_factory=dict)
