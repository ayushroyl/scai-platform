"""Abstract BaseAgent providing timeout enforcement, timing, and error isolation."""

from __future__ import annotations

import concurrent.futures
import time
from abc import ABC, abstractmethod

from agentic_ai.adapters.base import get_agentic_logger
from agentic_ai.schemas.agent_responses import AgentResponse, AgentTask, DataQualityInfo


class BaseAgent(ABC):
    """Base class for all specialised supply-chain agents."""

    agent_name: str = "base_agent"

    def __init__(self) -> None:
        self.logger = get_agentic_logger(f"agentic_ai.agents.{self.agent_name}")

    @abstractmethod
    def _execute(self, task: AgentTask) -> AgentResponse:
        """Run agent-specific analysis and return a structured AgentResponse."""

    def run(self, task: AgentTask) -> AgentResponse:
        """Execute `_execute` with timeout protection and uniform error handling."""
        t0 = time.perf_counter()
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = pool.submit(self._execute, task)
        try:
            response = future.result(timeout=task.timeout_seconds)
            pool.shutdown(wait=True)
            response.execution_time_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self.logger.info(
                "Agent %s finished event=%s status=%s risk=%s (%.1f ms)",
                self.agent_name,
                task.event_id,
                response.status,
                response.risk_level,
                response.execution_time_ms,
            )
            return response
        except concurrent.futures.TimeoutError:
            pool.shutdown(wait=False, cancel_futures=True)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            self.logger.error(
                "Agent %s timed out after %.1fs on event=%s",
                self.agent_name,
                task.timeout_seconds,
                task.event_id,
            )
            return AgentResponse(
                agent_name=self.agent_name,
                status="timeout",
                event_id=task.event_id,
                risk_level="medium",
                findings=[f"{self.agent_name} exceeded {task.timeout_seconds}s timeout."],
                data_quality=DataQualityInfo(notes=["Agent timed out before completion."]),
                execution_time_ms=elapsed,
                error_message=f"Timeout after {task.timeout_seconds}s",
            )
        except Exception as exc:
            pool.shutdown(wait=False, cancel_futures=True)
            elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
            self.logger.exception("Agent %s failed on event=%s", self.agent_name, task.event_id)
            return AgentResponse(
                agent_name=self.agent_name,
                status="failed",
                event_id=task.event_id,
                risk_level="medium",
                findings=[f"{self.agent_name} encountered an error: {exc}"],
                data_quality=DataQualityInfo(notes=["Inference or validation error."]),
                execution_time_ms=elapsed,
                error_message=str(exc),
            )
