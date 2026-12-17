"""Adapter for Member 2's OR-Tools VRP solver (`src/route_optimisation/vrp_solver.py`)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from agentic_ai.adapters.base import ensure_data_science_on_path


class RoutingAdapter:
    """Adapter around Member 2's OR-Tools Capacitated VRP with Time Windows solver."""

    def optimise_routes(
        self,
        scenario: dict[str, Any] | None = None,
        n_customers: int = 15,
        enforce_time_windows: bool = True,
        time_limit_sec: int = 3,
    ) -> dict[str, Any]:
        """Solve VRP and explicitly preserve synthetic-routing transparency flags."""
        ensure_data_science_on_path()
        from src.route_optimisation.vrp_solver import (
            generate_synthetic_routing_scenario,
            solve_vrp_ortools,
        )

        synthetic_used = scenario is None or bool(
            scenario.get("is_synthetic_routing_data", True)
        )
        resolved_scenario = (
            scenario
            if scenario is not None
            else generate_synthetic_routing_scenario(
                n_customers=n_customers, save_files=False
            )
        )

        solved = solve_vrp_ortools(
            resolved_scenario,
            enforce_time_windows=enforce_time_windows,
            time_limit_sec=time_limit_sec,
            save_report=False,
        )
        return {
            "ok": True,
            "baseline": solved["baseline"],
            "optimised": solved["optimised"],
            "savings": solved["savings"],
            "synthetic_data_used": synthetic_used,
            "note": (
                "Solved on synthetic warehouse-to-hub coordinates with 1.3x Haversine road "
                "approximation; not live GPS vehicle tracking or real-time traffic."
            ),
        }


@lru_cache(maxsize=1)
def get_routing_adapter() -> RoutingAdapter:
    return RoutingAdapter()
