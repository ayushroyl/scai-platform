"""Unit tests for Inventory Optimisation, VRP Route Optimisation, and Anomaly Detection."""

from __future__ import annotations

import pandas as pd
import pytest

from src.anomaly_detection.anomaly_detector import detect_multivariate_anomalies
from src.inventory_optimisation.inventory_engine import (
    assign_abc_xyz,
    compute_eoq,
    compute_reorder_point,
    compute_safety_stock,
    estimate_stockout_risk,
)
from src.route_optimisation.vrp_solver import (
    generate_synthetic_routing_scenario,
    solve_vrp_ortools,
)


def test_inventory_formulas_and_abc_xyz() -> None:
    eoq = compute_eoq(annual_demand=3650.0, ordering_cost=50.0, unit_cost=10.0, holding_rate=0.20)
    # sqrt(2 * 3650 * 50 / 2) = sqrt(182500) ~= 427.2
    assert pytest.approx(eoq, rel=1e-3) == 427.2002

    ss = compute_safety_stock(avg_daily_demand=10.0, demand_std=2.0, lead_time_days=5.0, lead_time_std_days=1.0, service_level=0.95)
    rop = compute_reorder_point(avg_daily_demand=10.0, lead_time_days=5.0, safety_stock=ss)
    assert rop > 50.0

    prob_low, tier_low = estimate_stockout_risk(current_stock=100.0, avg_daily_demand=10.0, demand_std=2.0, lead_time_days=5.0)
    prob_high, tier_high = estimate_stockout_risk(current_stock=10.0, avg_daily_demand=10.0, demand_std=2.0, lead_time_days=5.0)
    assert tier_low == "LOW" and prob_low < 0.1
    assert tier_high == "HIGH" and prob_high > 0.3

    abc_df = pd.DataFrame(
        {
            "annual_demand": [1000.0, 100.0, 10.0],
            "unit_price": [10.0, 10.0, 10.0],
            "avg_daily_demand": [10.0, 1.0, 0.1],
            "demand_std": [1.0, 0.8, 0.2],
        }
    )
    res = assign_abc_xyz(abc_df)
    assert res["abc_class"].tolist()[0] == "A"
    assert res["xyz_class"].tolist() == ["X", "Y", "Z"]


def test_vrp_ortools_beats_or_matches_baseline_and_respects_capacity() -> None:
    scenario = generate_synthetic_routing_scenario(n_customers=10, seed=42, save_files=False)
    res = solve_vrp_ortools(scenario, enforce_time_windows=True, time_limit_sec=3, save_report=False)
    assert res["optimised"]["total_distance_km"] <= res["baseline"]["total_distance_km"]
    cap = scenario["vehicle_capacity"]
    for route in res["optimised"]["routes"]:
        assert route["total_load_units"] <= cap


def test_anomaly_detector_flags_extreme_outlier_and_handles_empty() -> None:
    with pytest.raises(ValueError):
        detect_multivariate_anomalies(
            pd.DataFrame(columns=["id", "x"]), "id", "test", ["x"], "TestAnom"
        )

    df = pd.DataFrame(
        {
            "id": [f"E_{i}" for i in range(40)],
            "x": [10.0 + (i % 3) * 0.2 for i in range(39)] + [500.0],
            "y": [5.0 + (i % 2) * 0.1 for i in range(39)] + [250.0],
        }
    )
    anoms = detect_multivariate_anomalies(df, "id", "test", ["x", "y"], "TestSpike", contamination=0.05)
    flagged_ids = {a["entity_id"] for a in anoms}
    assert "E_39" in flagged_ids
