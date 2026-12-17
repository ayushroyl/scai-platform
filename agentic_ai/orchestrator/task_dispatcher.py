"""Event-to-agent routing and safe task dispatch with retry policy."""

from __future__ import annotations

from agentic_ai.agents.base_agent import BaseAgent
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask

EVENT_AGENT_ROUTING: dict[str, list[str]] = {
    "shipment_delayed": [
        "shipment_agent",
        "inventory_agent",
        "supplier_agent",
        "distribution_agent",
    ],
    "supplier_reliability_deteriorated": [
        "supplier_agent",
        "inventory_agent",
        "shipment_agent",
    ],
    "inventory_below_reorder_point": [
        "inventory_agent",
        "supplier_agent",
        "distribution_agent",
    ],
    "unexpected_demand_increase": [
        "inventory_agent",
        "supplier_agent",
        "distribution_agent",
    ],
    "distribution_route_disruption": [
        "distribution_agent",
        "shipment_agent",
        "inventory_agent",
    ],
    "abnormal_freight_cost": [
        "shipment_agent",
        "distribution_agent",
        "supplier_agent",
    ],
}


class TaskDispatcher:
    """Dispatches AgentTasks to registered agents with bounded retries."""

    def __init__(
        self,
        agents: dict[str, BaseAgent],
        max_retries: int = 1,
        default_timeout_sec: float = 15.0,
    ) -> None:
        self.agents = agents
        self.max_retries = max_retries
        self.default_timeout_sec = default_timeout_sec

    def select_agents_for_event(self, event_type: str) -> list[str]:
        return list(
            EVENT_AGENT_ROUTING.get(
                event_type,
                ["shipment_agent", "inventory_agent", "supplier_agent", "distribution_agent"],
            )
        )

    def dispatch(
        self,
        agent_name: str,
        task: AgentTask,
    ) -> AgentResponse:
        if agent_name not in self.agents:
            raise KeyError(f"Agent '{agent_name}' is not registered.")
        agent = self.agents[agent_name]
        if task.timeout_seconds <= 0:
            task.timeout_seconds = self.default_timeout_sec

        last_resp: AgentResponse | None = None
        for attempt in range(self.max_retries + 1):
            resp = agent.run(task)
            last_resp = resp
            if resp.status in ("success", "partial"):
                return resp
            # Retry only on transient failure/timeout
            if attempt < self.max_retries:
                continue
        assert last_resp is not None
        return last_resp
