"""Capacitated Vehicle Routing Problem (with optional Time Windows) using OR-Tools."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

from src.common.config import DEFAULT_PATHS, DEFAULT_RANDOM_SEED
from src.common.schemas import OptimisedRouteResult, RouteStop
from src.common.utils import get_logger

logger = get_logger(__name__)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance (km) scaled by 1.3x urban road circuity factor."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    great_circle = 2 * r * math.asin(math.sqrt(a))
    return great_circle * 1.30


def generate_synthetic_routing_scenario(
    n_customers: int = 15,
    seed: int = DEFAULT_RANDOM_SEED,
    output_dir: Path | None = None,
    save_files: bool = True,
) -> dict[str, Any]:
    """Generate a clearly labelled synthetic warehouse-to-customer routing scenario."""
    rng = np.random.default_rng(seed)
    depot = {
        "node_id": "DEPOT_0",
        "location_name": "Central Regional Warehouse",
        "lat": 34.0522,
        "lon": -118.2437,
        "demand_units": 0,
        "tw_start_min": 0,
        "tw_end_min": 600,
    }
    nodes = [depot]
    for i in range(1, n_customers + 1):
        lat = float(depot["lat"] + rng.uniform(-0.35, 0.35))
        lon = float(depot["lon"] + rng.uniform(-0.35, 0.35))
        tw_start = int(rng.integers(30, 240))
        nodes.append(
            {
                "node_id": f"CUST_{i:02d}",
                "location_name": f"Retail Store / Hub {i:02d}",
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "demand_units": int(rng.integers(10, 45)),
                "tw_start_min": tw_start,
                "tw_end_min": tw_start + int(rng.integers(120, 240)),
            }
        )

    n = len(nodes)
    dist_matrix = np.zeros((n, n), dtype=float)
    time_matrix = np.zeros((n, n), dtype=int)
    for i in range(n):
        for j in range(n):
            if i != j:
                d_km = haversine_km(
                    nodes[i]["lat"], nodes[i]["lon"], nodes[j]["lat"], nodes[j]["lon"]
                )
                dist_matrix[i, j] = round(d_km, 2)
                # Assume average 40 km/h urban truck speed + 10 min service stop
                time_matrix[i, j] = int(round((d_km / 40.0) * 60.0)) + 10

    scenario = {
        "is_synthetic_routing_data": True,
        "note": (
            "Synthetic customer coordinates, demands, and 1.3x Haversine road-approximated "
            "distances created for VRP demonstration; not live vehicle GPS tracking."
        ),
        "nodes": nodes,
        "distance_matrix_km": dist_matrix.tolist(),
        "travel_time_matrix_min": time_matrix.tolist(),
        "num_vehicles": 4,
        "vehicle_capacity": 130,
        "cost_per_km": 1.85,
        "fixed_cost_per_vehicle": 40.0,
    }

    if save_files:
        syn_dir = output_dir or DEFAULT_PATHS.synthetic_dir
        syn_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(nodes).to_csv(syn_dir / "synthetic_routing_nodes.csv", index=False)
        (syn_dir / "synthetic_routing_scenario.json").write_text(
            json.dumps(scenario, indent=2), encoding="utf-8"
        )
    return scenario


def compute_basic_sequential_baseline(scenario: dict[str, Any]) -> dict[str, Any]:
    """Compute a basic sequential (unoptimised) route assignment for comparison."""
    nodes = scenario["nodes"]
    dist_mat = np.array(scenario["distance_matrix_km"], dtype=float)
    cap = int(scenario["vehicle_capacity"])
    cost_per_km = float(scenario["cost_per_km"])
    fixed_cost = float(scenario["fixed_cost_per_vehicle"])

    routes: list[list[int]] = []
    cur_route = [0]
    cur_load = 0
    for idx in range(1, len(nodes)):
        dem = int(nodes[idx]["demand_units"])
        if cur_load + dem > cap:
            cur_route.append(0)
            routes.append(cur_route)
            cur_route = [0, idx]
            cur_load = dem
        else:
            cur_route.append(idx)
            cur_load += dem
    cur_route.append(0)
    routes.append(cur_route)

    total_dist = 0.0
    for r in routes:
        for a, b in zip(r[:-1], r[1:]):
            total_dist += float(dist_mat[a, b])

    total_cost = round(total_dist * cost_per_km + len(routes) * fixed_cost, 2)
    return {
        "method": "BasicSequentialBaseline",
        "vehicles_used": len(routes),
        "total_distance_km": round(total_dist, 2),
        "total_route_cost": total_cost,
        "routes": [[nodes[i]["node_id"] for i in r] for r in routes],
    }


def solve_vrp_ortools(
    scenario: dict[str, Any],
    enforce_time_windows: bool = True,
    time_limit_sec: int = 5,
    save_report: bool = True,
) -> dict[str, Any]:
    """Solve CVRP (with optional Time Windows) using Google OR-Tools."""
    nodes = scenario["nodes"]
    dist_km = np.array(scenario["distance_matrix_km"], dtype=float)
    dist_int = np.round(dist_km * 100).astype(int)  # scale to 0.01 km integers
    time_mat = np.array(scenario["travel_time_matrix_min"], dtype=int)
    demands = [int(n["demand_units"]) for n in nodes]
    num_vehicles = int(scenario["num_vehicles"])
    cap = int(scenario["vehicle_capacity"])
    cost_per_km = float(scenario["cost_per_km"])
    fixed_cost = float(scenario["fixed_cost_per_vehicle"])

    if sum(demands) > num_vehicles * cap:
        raise ValueError(
            f"Total demand ({sum(demands)}) exceeds total fleet capacity ({num_vehicles * cap})."
        )

    manager = pywrapcp.RoutingIndexManager(len(nodes), num_vehicles, 0)
    routing = pywrapcp.RoutingModel(manager)

    def distance_callback(from_index: int, to_index: int) -> int:
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        return int(dist_int[from_node, to_node])

    transit_cb_idx = routing.RegisterTransitCallback(distance_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(transit_cb_idx)

    # Capacity constraint
    def demand_callback(from_index: int) -> int:
        return demands[manager.IndexToNode(from_index)]

    demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_callback)
    routing.AddDimensionWithVehicleCapacity(
        demand_cb_idx,
        0,
        [cap] * num_vehicles,
        True,
        "Capacity",
    )

    # Optional Time Windows constraint
    time_dim = None
    if enforce_time_windows:
        def time_callback(from_index: int, to_index: int) -> int:
            from_node = manager.IndexToNode(from_index)
            to_node = manager.IndexToNode(to_index)
            return int(time_mat[from_node, to_node])

        time_cb_idx = routing.RegisterTransitCallback(time_callback)
        routing.AddDimension(
            time_cb_idx,
            60,  # allow up to 60 min waiting slack
            720,  # max route horizon 12 hours
            False,
            "Time",
        )
        time_dim = routing.GetDimensionOrDie("Time")
        for idx, node in enumerate(nodes):
            index = manager.NodeToIndex(idx)
            time_dim.CumulVar(index).SetRange(
                int(node["tw_start_min"]), int(node["tw_end_min"])
            )

    search_params = pywrapcp.DefaultRoutingSearchParameters()
    search_params.first_solution_strategy = (
        routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    )
    search_params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    search_params.time_limit.seconds = time_limit_sec

    solution = routing.SolveWithParameters(search_params)
    if solution is None:
        raise RuntimeError("OR-Tools VRP solver did not find a feasible solution.")

    optimised_routes: list[dict[str, Any]] = []
    total_distance_km = 0.0
    total_cost = 0.0

    for v_id in range(num_vehicles):
        index = routing.Start(v_id)
        stops: list[RouteStop] = []
        route_dist_km = 0.0
        route_load = 0

        while not routing.IsEnd(index):
            node_idx = manager.IndexToNode(index)
            node = nodes[node_idx]
            arr_time = (
                int(solution.Value(time_dim.CumulVar(index)))
                if time_dim is not None
                else None
            )
            stops.append(
                RouteStop(
                    node_id=str(node["node_id"]),
                    location_name=str(node["location_name"]),
                    demand_units=float(node["demand_units"]),
                    arrival_time_min=arr_time,
                )
            )
            route_load += int(node["demand_units"])
            next_index = solution.Value(routing.NextVar(index))
            next_node = manager.IndexToNode(next_index)
            route_dist_km += float(dist_km[node_idx, next_node])
            index = next_index

        # Add final depot return
        end_node = nodes[manager.IndexToNode(index)]
        end_time = (
            int(solution.Value(time_dim.CumulVar(index)))
            if time_dim is not None
            else None
        )
        stops.append(
            RouteStop(
                node_id=str(end_node["node_id"]),
                location_name=str(end_node["location_name"]),
                demand_units=0.0,
                arrival_time_min=end_time,
            )
        )

        if len(stops) > 2:  # active vehicle
            route_cost = round(route_dist_km * cost_per_km + fixed_cost, 2)
            total_distance_km += route_dist_km
            total_cost += route_cost
            res = OptimisedRouteResult(
                vehicle_id=f"VEH_{v_id + 1}",
                stops=stops,
                total_distance_km=round(route_dist_km, 2),
                total_load_units=float(route_load),
                route_cost=route_cost,
            )
            optimised_routes.append(res.model_dump())

    baseline = compute_basic_sequential_baseline(scenario)
    distance_saved_km = round(baseline["total_distance_km"] - total_distance_km, 2)
    cost_saved = round(baseline["total_route_cost"] - total_cost, 2)
    pct_dist_reduction = round(
        100.0 * distance_saved_km / max(baseline["total_distance_km"], 1e-6), 2
    )

    output = {
        "is_synthetic_routing_data": scenario.get("is_synthetic_routing_data", True),
        "enforce_time_windows": enforce_time_windows,
        "baseline": baseline,
        "optimised": {
            "method": "Google_OR_Tools_VRP",
            "vehicles_used": len(optimised_routes),
            "total_distance_km": round(total_distance_km, 2),
            "total_route_cost": round(total_cost, 2),
            "routes": optimised_routes,
        },
        "savings": {
            "distance_saved_km": distance_saved_km,
            "distance_reduction_pct": pct_dist_reduction,
            "cost_saved": cost_saved,
        },
    }
    if save_report:
        (DEFAULT_PATHS.docs_dir / "route_optimisation_report.json").write_text(
            json.dumps(output, indent=2), encoding="utf-8"
        )
    logger.info(
        "OR-Tools VRP solved | baseline=%.2f km | optimised=%.2f km | saved=%.2f%%",
        baseline["total_distance_km"],
        total_distance_km,
        pct_dist_reduction,
    )
    return output


def main() -> None:
    DEFAULT_PATHS.ensure_output_dirs()
    scenario = generate_synthetic_routing_scenario()
    result = solve_vrp_ortools(scenario, enforce_time_windows=True)
    print(json.dumps(result["savings"], indent=2))


if __name__ == "__main__":
    main()
