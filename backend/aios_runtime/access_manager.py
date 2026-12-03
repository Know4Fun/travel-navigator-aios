from __future__ import annotations

from typing import Dict, FrozenSet, Set


class AccessPolicyError(PermissionError):
    """Raised when an agent violates Blackboard or ToolManager ACLs."""


class AccessManager:
    """AIOS AccessManager enforcing per-agent Blackboard write ACLs and tool whitelists."""

    def __init__(self) -> None:
        self._partition_write_acl: Dict[str, FrozenSet[str]] = {
            "IntentParserAgent": frozenset({"constraints", "attractions", "dining", "stays", "transport", "solved_plan", "critic_verdict", "itinerary", "conflict_tickets"}),
            "AttractionScout": frozenset({"attractions"}),
            "FoodScout": frozenset({"dining"}),
            "StayScout": frozenset({"stays"}),
            "TransportScout": frozenset({"transport"}),
            "SymbolicPlanSolver": frozenset({"solved_plan", "conflict_tickets"}),
            "ExperienceCritic": frozenset({"critic_verdict", "conflict_tickets"}),
            "ItineraryNarrator": frozenset({"itinerary"}),
        }
        self._tool_acl: Dict[str, FrozenSet[str]] = {
            "IntentParserAgent": frozenset(),
            "AttractionScout": frozenset({"web_search", "search_poi", "get_weather"}),
            "FoodScout": frozenset({"web_search", "search_poi"}),
            "StayScout": frozenset({"web_search", "search_poi"}),
            "TransportScout": frozenset({"web_search", "search_poi", "plan_route"}),
            "SymbolicPlanSolver": frozenset({"plan_route"}),
            "ExperienceCritic": frozenset(),
            "ItineraryNarrator": frozenset(),
        }

    def check_partition_write(self, agent_name: str, partition: str) -> None:
        allowed: Set[str] = set(self._partition_write_acl.get(agent_name, ()))
        if partition not in allowed:
            raise AccessPolicyError(
                f"AIOS AccessManager denied write by '{agent_name}' to Blackboard partition '{partition}'."
            )

    def check_tool_access(self, agent_name: str, tool_name: str) -> None:
        allowed = self._tool_acl.get(agent_name, frozenset())
        if tool_name not in allowed:
            raise AccessPolicyError(
                f"AIOS AccessManager denied tool '{tool_name}' for agent '{agent_name}'."
            )

    def allowed_tools_for(self, agent_name: str) -> FrozenSet[str]:
        return self._tool_acl.get(agent_name, frozenset())
