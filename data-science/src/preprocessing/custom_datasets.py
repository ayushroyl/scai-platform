"""Reproducible generator and strict schema/quality validator for SCAI custom operational datasets.

All generated records represent controlled synthetic operational scenarios (``is_synthetic=True``)
and never overwrite or alter original M5, DataCo, or Olist datasets.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCHEMA_VERSION = "1.0.0"
DEFAULT_SAFETY_BUFFER = 40

DISRUPTION_TYPES = {
    "Flood",
    "Landslide",
    "Road closure",
    "Accident",
    "Fire",
    "Severe weather",
    "Cargo damage",
    "Cargo loss",
    "Other operational disruption",
}

REPORTED_STATUSES = {"REPORTED", "SUSPECTED", "CONFIRMED"}
RECOVERY_STATUSES = {"NONE", "PENDING_APPROVAL", "IN_PROGRESS", "RESOLVED"}
FULFILMENT_STATUSES = {
    "PENDING",
    "CONFIRMED",
    "PARTIALLY_ALLOCATED",
    "FULLY_ALLOCATED",
    "BACKORDERED",
    "DISPATCHED",
    "DELIVERED",
    "CANCELLED",
}
CANCELLATION_RISK_LEVELS = {"LOW", "MEDIUM", "HIGH"}
PARTNERSHIP_STATUSES = {"ACTIVE", "PROBATION", "SUSPENDED"}
INVESTIGATION_STATUSES = {
    "NONE",
    "PARTIAL_RECEIPT_OPEN",
    "UNDER_INVESTIGATION",
    "RESOLVED",
}
SOURCE_TYPES = {"historical", "operational", "synthetic", "external"}
PII_FORBIDDEN_COLUMNS = {
    "email",
    "phone",
    "phone_number",
    "password",
    "password_hash",
    "customer_name",
    "full_name",
    "street_address",
}

REQUIRED_SCHEMAS: dict[str, list[str]] = {
    "custom_demand_features.csv": [
        "item_id",
        "store_id",
        "date",
        "on_hand_qty",
        "reserved_qty",
        "damaged_qty",
        "stockout_flag",
        "stockout_duration_hours",
        "promo_flag",
        "discount_pct",
        "unit_cost",
        "supplier_id",
        "supplier_lead_time_days",
        "actual_lead_time_days",
        "incoming_qty",
        "reorder_point",
        "safety_stock",
        "holiday_flag",
        "local_event_flag",
        "weather_disruption_flag",
        "product_lifecycle_stage",
        "is_synthetic",
    ],
    "custom_shipment_features.csv": [
        "shipment_id",
        "order_id",
        "origin_warehouse_id",
        "origin_lat",
        "origin_lng",
        "destination_lat",
        "destination_lng",
        "route_distance_km",
        "carrier_id",
        "carrier_on_time_rate",
        "weather_severity",
        "road_closure_flag",
        "flood_risk_level",
        "landslide_risk_level",
        "traffic_delay_minutes",
        "dispatch_delay_hours",
        "cargo_damage_flag",
        "cargo_missing_qty",
        "disruption_event_id",
        "recovery_required_flag",
        "is_synthetic",
    ],
    "custom_distributor_features.csv": [
        "distributor_id",
        "seller_id",
        "product_id",
        "available_stock",
        "reserved_stock",
        "daily_capacity",
        "actual_lead_time_days",
        "promised_lead_time_days",
        "on_time_delivery_rate",
        "order_fulfilment_rate",
        "cancellation_rate",
        "damage_rate",
        "return_rate",
        "minimum_order_quantity",
        "maximum_order_quantity",
        "emergency_supply_capacity",
        "unit_purchase_cost",
        "partnership_status",
        "backup_supplier_flag",
        "last_stock_verified_at",
        "is_synthetic",
    ],
    "custom_order_fulfillment.csv": [
        "order_id",
        "customer_id",
        "product_id",
        "order_qty",
        "order_timestamp",
        "warehouse_id",
        "on_hand_qty",
        "reserved_qty",
        "damaged_qty",
        "incoming_qty",
        "allocated_qty",
        "shortage_qty",
        "replenishment_qty",
        "backup_distributor_id",
        "original_eta",
        "updated_eta",
        "cancellation_risk",
        "fulfilment_status",
        "is_synthetic",
    ],
    "custom_disruption_events.csv": [
        "disruption_event_id",
        "shipment_id",
        "disruption_type",
        "event_timestamp",
        "latitude",
        "longitude",
        "severity_level",
        "affected_route_id",
        "affected_warehouse_id",
        "affected_order_count",
        "affected_qty",
        "reported_status",
        "confirmed_damage_qty",
        "confirmed_missing_qty",
        "backup_required_flag",
        "recovery_status",
        "recovery_distributor_id",
        "recovery_cost",
        "is_synthetic",
    ],
    "custom_shipment_reconciliation.csv": [
        "reconciliation_id",
        "shipment_id",
        "receipt_sequence",
        "loaded_qty",
        "good_received_qty",
        "damaged_received_qty",
        "remaining_qty",
        "missing_qty",
        "receipt_timestamp",
        "received_by",
        "discrepancy_reason",
        "evidence_reference",
        "investigation_status",
        "is_synthetic",
    ],
    "dataset_metadata.csv": [
        "record_id",
        "dataset_name",
        "source_type",
        "source_system",
        "created_at",
        "updated_at",
        "is_synthetic",
        "data_quality_score",
        "schema_version",
        "row_count",
        "notes",
    ],
}


def compute_replenishment_qty(
    shortage_qty: int,
    eligible_incoming_qty: int,
    safety_buffer: int = DEFAULT_SAFETY_BUFFER,
) -> int:
    """Compute replenishment quantity without double-counting eligible incoming stock.

    Formula:
        net_shortage = max(0, shortage_qty - max(0, eligible_incoming_qty))
        replenishment_qty = net_shortage + max(0, safety_buffer) if net_shortage > 0 else 0
    """
    if shortage_qty <= 0:
        return 0
    net_shortage = max(0, shortage_qty - max(0, eligible_incoming_qty))
    if net_shortage == 0:
        return 0
    return net_shortage + max(0, safety_buffer)


def generate_custom_datasets(
    output_dir: Path,
    seed: int = 42,
    safety_buffer: int = DEFAULT_SAFETY_BUFFER,
) -> dict[str, pd.DataFrame]:
    """Generate all seven reproducible synthetic operational CSVs in ``output_dir``."""
    rng = np.random.default_rng(seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    base_time = datetime(2026, 1, 15, 8, 0, 0, tzinfo=timezone.utc)

    items = [
        ("FOODS_1_001", 4.50, "SUP-IND-01"),
        ("FOODS_1_004", 6.25, "SUP-IND-01"),
        ("FOODS_3_090", 3.10, "SUP-IND-02"),
        ("HOBBIES_1_001", 18.40, "SUP-IND-03"),
        ("HOUSEHOLD_1_001", 12.75, "SUP-IND-04"),
    ]
    stores = ["CA_1", "CA_2", "TX_1", "WI_1"]
    warehouses = {
        "WH-BLR-01": (12.9716, 77.5946),
        "WH-MUM-01": (19.0760, 72.8777),
        "WH-DEL-01": (28.7041, 77.1025),
        "WH-CHN-01": (13.0827, 80.2707),
    }
    warehouse_ids = list(warehouses.keys())

    # 1. custom_demand_features.csv (200 rows: 5 items x 2 stores x 20 days)
    demand_rows: list[dict[str, Any]] = []
    for day_offset in range(20):
        dt = (base_time + timedelta(days=day_offset)).strftime("%Y-%m-%d")
        is_weekend_or_holiday = 1 if day_offset in {5, 6, 12, 13, 19} else 0
        for item_id, unit_cost, sup_id in items:
            for store_id in stores[:2]:
                stockout = 1 if (day_offset in {8, 9} and item_id == "FOODS_1_001" and store_id == "CA_1") else 0
                on_hand = 0 if stockout else int(rng.integers(25, 220))
                reserved = 0 if stockout else min(on_hand, int(rng.integers(0, 35)))
                damaged = int(rng.integers(0, 5)) if not stockout else 0
                promo = 1 if day_offset % 7 == 0 else 0
                sup_lt = int(rng.integers(2, 6))
                actual_lt = sup_lt + (2 if day_offset in {8, 15} else 0)
                demand_rows.append(
                    {
                        "item_id": item_id,
                        "store_id": store_id,
                        "date": dt,
                        "on_hand_qty": on_hand,
                        "reserved_qty": reserved,
                        "damaged_qty": damaged,
                        "stockout_flag": stockout,
                        "stockout_duration_hours": round(float(rng.uniform(8.0, 24.0)), 1) if stockout else 0.0,
                        "promo_flag": promo,
                        "discount_pct": 15.0 if promo else 0.0,
                        "unit_cost": unit_cost,
                        "supplier_id": sup_id,
                        "supplier_lead_time_days": sup_lt,
                        "actual_lead_time_days": actual_lt,
                        "incoming_qty": int(rng.integers(40, 120)) if stockout or on_hand < 50 else 0,
                        "reorder_point": 45,
                        "safety_stock": 20,
                        "holiday_flag": is_weekend_or_holiday,
                        "local_event_flag": 1 if day_offset == 14 else 0,
                        "weather_disruption_flag": 1 if day_offset in {8, 15} else 0,
                        "product_lifecycle_stage": "MATURE" if "FOODS" in item_id else "GROWTH",
                        "is_synthetic": True,
                    }
                )
    demand_df = pd.DataFrame(demand_rows)

    # 2. custom_distributor_features.csv (20 rows across 6 partner distributors)
    dist_rows: list[dict[str, Any]] = []
    distributors = [
        ("DIST-BLR-01", "ACTIVE", 0.96, 1, 2),
        ("DIST-MUM-02", "ACTIVE", 0.91, 2, 3),
        ("DIST-DEL-03", "ACTIVE", 0.88, 2, 4),
        ("DIST-HYD-04", "ACTIVE", 0.93, 1, 2),
        ("DIST-PUN-05", "PROBATION", 0.72, 3, 5),
        ("DIST-KOL-06", "SUSPENDED", 0.58, 4, 7),
    ]
    for idx, (dist_id, status, otd, promised_lt, actual_lt) in enumerate(distributors):
        for p_idx, (item_id, unit_cost, _) in enumerate(items[:4]):
            if idx >= 4 and p_idx >= 2:
                continue
            avail = int(rng.integers(120, 650)) if status != "SUSPENDED" else 0
            res = min(avail, int(rng.integers(0, 60)))
            dist_rows.append(
                {
                    "distributor_id": dist_id,
                    "seller_id": "",  # Explicitly unlinked from historical Olist marketplace sellers
                    "product_id": item_id,
                    "available_stock": avail,
                    "reserved_stock": res,
                    "daily_capacity": int(rng.integers(150, 500)),
                    "actual_lead_time_days": actual_lt,
                    "promised_lead_time_days": promised_lt,
                    "on_time_delivery_rate": otd,
                    "order_fulfilment_rate": round(float(min(0.99, otd + 0.02)), 3),
                    "cancellation_rate": round(float(max(0.01, 1.0 - otd - 0.01)), 3),
                    "damage_rate": round(float(rng.uniform(0.002, 0.025)), 4),
                    "return_rate": round(float(rng.uniform(0.005, 0.03)), 4),
                    "minimum_order_quantity": 20,
                    "maximum_order_quantity": 500,
                    "emergency_supply_capacity": int(rng.integers(80, 250)) if status == "ACTIVE" else 0,
                    "unit_purchase_cost": round(unit_cost * float(rng.uniform(1.02, 1.15)), 2),
                    "partnership_status": status,
                    "backup_supplier_flag": status == "ACTIVE",
                    "last_stock_verified_at": (base_time + timedelta(hours=idx * 3)).isoformat(),
                    "is_synthetic": True,
                }
            )
    dist_df = pd.DataFrame(dist_rows)

    # 3. custom_order_fulfillment.csv (40 customer orders with normal, partial, backordered, cancelled states)
    order_rows: list[dict[str, Any]] = []
    for i in range(1, 41):
        ord_id = f"ORD-2026-{i:04d}"
        cust_id = f"CUST-{(i % 15) + 1:04d}"
        item_id = items[i % len(items)][0]
        wh_id = warehouse_ids[i % len(warehouse_ids)]
        order_qty = int(rng.integers(20, 260))
        on_hand = int(rng.integers(40, 320))
        reserved = min(on_hand, int(rng.integers(0, 50)))
        damaged = min(on_hand - reserved, int(rng.integers(0, 15)))
        available = max(0, on_hand - reserved - damaged)
        incoming = int(rng.integers(0, 150)) if available < order_qty else 0

        if i % 11 == 0:
            status = "CANCELLED"
            allocated = 0
            shortage = order_qty
            cancel_risk = "HIGH"
        elif available >= order_qty:
            allocated = order_qty
            shortage = 0
            status = "DELIVERED" if i <= 15 else ("DISPATCHED" if i <= 25 else "FULLY_ALLOCATED")
            cancel_risk = "LOW"
        elif available > 0:
            allocated = available
            shortage = order_qty - allocated
            status = "PARTIALLY_ALLOCATED"
            cancel_risk = "HIGH" if shortage > 80 else "MEDIUM"
        else:
            allocated = 0
            shortage = order_qty
            status = "BACKORDERED"
            cancel_risk = "HIGH"

        backup_dist = distributors[i % 4][0] if shortage > 0 else ""
        order_ts = base_time + timedelta(hours=i * 4)
        orig_eta = order_ts + timedelta(days=3)
        upd_eta = orig_eta + timedelta(days=2 if shortage > 0 or i in {6, 12, 18, 24} else 0)
        order_rows.append(
            {
                "order_id": ord_id,
                "customer_id": cust_id,
                "product_id": item_id,
                "order_qty": order_qty,
                "order_timestamp": order_ts.isoformat(),
                "warehouse_id": wh_id,
                "on_hand_qty": on_hand,
                "reserved_qty": reserved,
                "damaged_qty": damaged,
                "incoming_qty": incoming,
                "allocated_qty": allocated,
                "shortage_qty": shortage,
                "replenishment_qty": compute_replenishment_qty(shortage, incoming, safety_buffer=safety_buffer),
                "backup_distributor_id": backup_dist,
                "original_eta": orig_eta.isoformat(),
                "updated_eta": upd_eta.isoformat(),
                "cancellation_risk": cancel_risk,
                "fulfilment_status": status,
                "is_synthetic": True,
            }
        )
    order_df = pd.DataFrame(order_rows)

    # 4. custom_shipment_features.csv (30 shipments tied to orders)
    ship_rows: list[dict[str, Any]] = []
    disrupted_indices = {4, 9, 14, 19, 24, 28}
    disruption_map: dict[int, str] = {}
    for idx in sorted(disrupted_indices):
        disruption_map[idx] = f"DISR-2026-{idx:03d}"

    dest_coords = [
        (13.0827, 80.2707),
        (17.3850, 78.4867),
        (18.5204, 73.8567),
        (22.5726, 88.3639),
    ]
    for i in range(1, 31):
        ship_id = f"SHP-2026-{i:04d}"
        ord_id = f"ORD-2026-{i:04d}"
        wh_id = warehouse_ids[i % len(warehouse_ids)]
        olat, olng = warehouses[wh_id]
        dlat, dlng = dest_coords[i % len(dest_coords)]
        is_disr = i in disrupted_indices
        ship_rows.append(
            {
                "shipment_id": ship_id,
                "order_id": ord_id,
                "origin_warehouse_id": wh_id,
                "origin_lat": olat,
                "origin_lng": olng,
                "destination_lat": dlat,
                "destination_lng": dlng,
                "route_distance_km": round(float(rng.uniform(180.0, 1450.0)), 1),
                "carrier_id": f"CAR-{(i % 4) + 1:02d}",
                "carrier_on_time_rate": round(float(rng.uniform(0.82, 0.97)), 3),
                "weather_severity": round(float(rng.uniform(0.65, 0.95) if is_disr else rng.uniform(0.0, 0.30)), 2),
                "road_closure_flag": 1 if i in {9, 19} else 0,
                "flood_risk_level": round(float(rng.uniform(0.6, 0.9) if i in {4, 14} else rng.uniform(0.0, 0.25)), 2),
                "landslide_risk_level": round(float(rng.uniform(0.5, 0.85) if i == 19 else rng.uniform(0.0, 0.15)), 2),
                "traffic_delay_minutes": int(rng.integers(90, 280) if is_disr else rng.integers(5, 45)),
                "dispatch_delay_hours": round(float(rng.uniform(3.0, 14.0) if is_disr else rng.uniform(0.0, 1.5)), 1),
                "cargo_damage_flag": 1 if i in {14, 24} else 0,
                "cargo_missing_qty": 50 if i == 24 else (12 if i == 14 else 0),
                "disruption_event_id": disruption_map.get(i, ""),
                "recovery_required_flag": is_disr,
                "is_synthetic": True,
            }
        )
    ship_df = pd.DataFrame(ship_rows)

    # 5. custom_disruption_events.csv (9 calamity & operational disruption events)
    calamity_specs = [
        ("DISR-2026-004", "SHP-2026-0004", "Flood", "CONFIRMED", 15, 5, "RESOLVED", "DIST-BLR-01", 1850.0),
        ("DISR-2026-009", "SHP-2026-0009", "Road closure", "CONFIRMED", 0, 0, "IN_PROGRESS", "DIST-MUM-02", 920.0),
        ("DISR-2026-014", "SHP-2026-0014", "Cargo damage", "CONFIRMED", 12, 0, "PENDING_APPROVAL", "DIST-DEL-03", 1240.0),
        ("DISR-2026-019", "SHP-2026-0019", "Landslide", "SUSPECTED", 0, 0, "PENDING_APPROVAL", "DIST-HYD-04", 2100.0),
        ("DISR-2026-024", "SHP-2026-0024", "Cargo loss", "CONFIRMED", 50, 50, "IN_PROGRESS", "DIST-BLR-01", 3400.0),
        ("DISR-2026-028", "SHP-2026-0028", "Severe weather", "REPORTED", 0, 0, "NONE", "", 0.0),
        ("DISR-2026-101", "SHP-2026-0005", "Accident", "SUSPECTED", 0, 0, "PENDING_APPROVAL", "DIST-MUM-02", 780.0),
        ("DISR-2026-102", "SHP-2026-0011", "Fire", "REPORTED", 0, 0, "NONE", "", 0.0),
        ("DISR-2026-103", "SHP-2026-0017", "Other operational disruption", "CONFIRMED", 0, 0, "RESOLVED", "DIST-HYD-04", 410.0),
    ]
    disr_rows: list[dict[str, Any]] = []
    for idx, (d_id, s_id, d_type, rep_status, dmg, miss, rec_status, rec_dist, rec_cost) in enumerate(calamity_specs):
        wh_id = warehouse_ids[idx % len(warehouse_ids)]
        lat, lng = warehouses[wh_id]
        disr_rows.append(
            {
                "disruption_event_id": d_id,
                "shipment_id": s_id,
                "disruption_type": d_type,
                "event_timestamp": (base_time + timedelta(days=idx + 1, hours=2)).isoformat(),
                "latitude": round(lat + 0.12 * idx, 4),
                "longitude": round(lng - 0.08 * idx, 4),
                "severity_level": "HIGH" if rep_status == "CONFIRMED" else "MEDIUM",
                "affected_route_id": f"RTE-{idx + 1:03d}",
                "affected_warehouse_id": wh_id,
                "affected_order_count": int(rng.integers(1, 6)),
                "affected_qty": int(rng.integers(40, 220)),
                "reported_status": rep_status,
                "confirmed_damage_qty": dmg,
                "confirmed_missing_qty": miss,
                "backup_required_flag": rec_dist != "",
                "recovery_status": rec_status,
                "recovery_distributor_id": rec_dist,
                "recovery_cost": rec_cost,
                "is_synthetic": True,
            }
        )
    disr_df = pd.DataFrame(disr_rows)

    # 6. custom_shipment_reconciliation.csv (including multi-part partial receipts for SHP-2026-0024)
    recon_rows: list[dict[str, Any]] = [
        # Partial receipt example from specification: Loaded 1000 -> 400 -> 300 -> 200 good + 50 damaged -> 50 missing
        {
            "reconciliation_id": "REC-2026-0001",
            "shipment_id": "SHP-2026-0024",
            "receipt_sequence": 1,
            "loaded_qty": 1000,
            "good_received_qty": 400,
            "damaged_received_qty": 0,
            "remaining_qty": 600,
            "missing_qty": 0,
            "receipt_timestamp": (base_time + timedelta(days=5, hours=1)).isoformat(),
            "received_by": "OP-WH-01",
            "discrepancy_reason": "",
            "evidence_reference": "MANIFEST-0024-P1",
            "investigation_status": "PARTIAL_RECEIPT_OPEN",
            "is_synthetic": True,
        },
        {
            "reconciliation_id": "REC-2026-0002",
            "shipment_id": "SHP-2026-0024",
            "receipt_sequence": 2,
            "loaded_qty": 1000,
            "good_received_qty": 300,
            "damaged_received_qty": 0,
            "remaining_qty": 300,
            "missing_qty": 0,
            "receipt_timestamp": (base_time + timedelta(days=5, hours=5)).isoformat(),
            "received_by": "OP-WH-01",
            "discrepancy_reason": "",
            "evidence_reference": "MANIFEST-0024-P2",
            "investigation_status": "PARTIAL_RECEIPT_OPEN",
            "is_synthetic": True,
        },
        {
            "reconciliation_id": "REC-2026-0003",
            "shipment_id": "SHP-2026-0024",
            "receipt_sequence": 3,
            "loaded_qty": 1000,
            "good_received_qty": 200,
            "damaged_received_qty": 50,
            "remaining_qty": 0,
            "missing_qty": 50,
            "receipt_timestamp": (base_time + timedelta(days=5, hours=9)).isoformat(),
            "received_by": "OP-WH-02",
            "discrepancy_reason": "Short-landed after route diversion; sealed pallet discrepancy",
            "evidence_reference": "POD-SCAN-0024-P3",
            "investigation_status": "UNDER_INVESTIGATION",
            "is_synthetic": True,
        },
        # Single-receipt finalized shipments
        {
            "reconciliation_id": "REC-2026-0004",
            "shipment_id": "SHP-2026-0014",
            "receipt_sequence": 1,
            "loaded_qty": 250,
            "good_received_qty": 238,
            "damaged_received_qty": 12,
            "remaining_qty": 0,
            "missing_qty": 0,
            "receipt_timestamp": (base_time + timedelta(days=4, hours=3)).isoformat(),
            "received_by": "OP-WH-03",
            "discrepancy_reason": "Water ingress on outer cartons",
            "evidence_reference": "PHOTO-CLM-0014",
            "investigation_status": "UNDER_INVESTIGATION",
            "is_synthetic": True,
        },
    ]
    # Clean balanced reconciliations for normal completed shipments 1..10 (excluding 4, 9)
    rec_num = 5
    for s_idx in [1, 2, 3, 6, 7, 8, 10, 12]:
        loaded = int(rng.integers(80, 300))
        recon_rows.append(
            {
                "reconciliation_id": f"REC-2026-{rec_num:04d}",
                "shipment_id": f"SHP-2026-{s_idx:04d}",
                "receipt_sequence": 1,
                "loaded_qty": loaded,
                "good_received_qty": loaded,
                "damaged_received_qty": 0,
                "remaining_qty": 0,
                "missing_qty": 0,
                "receipt_timestamp": (base_time + timedelta(days=s_idx + 2)).isoformat(),
                "received_by": f"OP-WH-{(s_idx % 3) + 1:02d}",
                "discrepancy_reason": "",
                "evidence_reference": f"POD-OK-{s_idx:04d}",
                "investigation_status": "NONE",
                "is_synthetic": True,
            }
        )
        rec_num += 1
    recon_df = pd.DataFrame(recon_rows)

    # 7. dataset_metadata.csv
    now_iso = base_time.isoformat()
    datasets_map: dict[str, pd.DataFrame] = {
        "custom_demand_features.csv": demand_df,
        "custom_shipment_features.csv": ship_df,
        "custom_distributor_features.csv": dist_df,
        "custom_order_fulfillment.csv": order_df,
        "custom_disruption_events.csv": disr_df,
        "custom_shipment_reconciliation.csv": recon_df,
    }
    meta_rows: list[dict[str, Any]] = []
    for idx, (fname, df) in enumerate(datasets_map.items(), start=1):
        meta_rows.append(
            {
                "record_id": f"META-CUSTOM-{idx:03d}",
                "dataset_name": fname,
                "source_type": "synthetic",
                "source_system": "scai_custom_generator_v1",
                "created_at": now_iso,
                "updated_at": now_iso,
                "is_synthetic": True,
                "data_quality_score": 1.0,
                "schema_version": SCHEMA_VERSION,
                "row_count": len(df),
                "notes": "Controlled synthetic operational extension; original M5/DataCo/Olist untouched.",
            }
        )
    meta_df = pd.DataFrame(meta_rows)
    datasets_map["dataset_metadata.csv"] = meta_df

    for fname, df in datasets_map.items():
        df.to_csv(output_dir / fname, index=False)

    return datasets_map


def _num_series(series: pd.Series) -> pd.Series:
    """Coerce a DataFrame column slice to a numeric pandas Series."""
    return series.astype(float)


def validate_custom_datasets(custom_dir: Path) -> dict[str, Any]:
    """Validate schemas, provenance, non-negative quantities, PII exclusion, and reconciliation math."""
    if not custom_dir.exists():
        raise FileNotFoundError(f"Custom dataset directory not found: {custom_dir}")

    tables_summary: dict[str, dict[str, int]] = {}
    loaded: dict[str, pd.DataFrame] = {}

    for fname, required_cols in REQUIRED_SCHEMAS.items():
        fpath = custom_dir / fname
        if not fpath.exists():
            raise FileNotFoundError(f"Missing required custom dataset file: {fpath}")
        df = pd.read_csv(fpath, keep_default_na=False)
        if df.empty:
            raise ValueError(f"Custom dataset {fname} is empty")
        missing_cols = [c for c in required_cols if c not in df.columns]
        if missing_cols:
            raise ValueError(f"{fname} is missing required columns: {missing_cols}")
        forbidden_pii = PII_FORBIDDEN_COLUMNS.intersection({c.lower() for c in df.columns})
        if forbidden_pii:
            raise ValueError(f"{fname} contains forbidden PII columns: {sorted(forbidden_pii)}")
        if not {str(v).lower() for v in df["is_synthetic"].tolist()}.issubset({"true", "false"}):
            raise ValueError(f"{fname} has invalid boolean values in is_synthetic")
        loaded[fname] = df
        tables_summary[fname] = {"rows": len(df), "columns": len(df.columns)}

    # Primary key uniqueness checks
    pk_checks = [
        ("custom_demand_features.csv", ["item_id", "store_id", "date"]),
        ("custom_shipment_features.csv", ["shipment_id"]),
        ("custom_distributor_features.csv", ["distributor_id", "product_id"]),
        ("custom_order_fulfillment.csv", ["order_id"]),
        ("custom_disruption_events.csv", ["disruption_event_id"]),
        ("custom_shipment_reconciliation.csv", ["reconciliation_id"]),
        ("dataset_metadata.csv", ["record_id"]),
    ]
    for fname, cols in pk_checks:
        dupes = int(loaded[fname].duplicated(subset=cols).sum())
        if dupes > 0:
            raise ValueError(f"{fname} contains {dupes} duplicate records on key {cols}")

    # Demand quantity & range checks
    demand_df = loaded["custom_demand_features.csv"]
    pd.to_datetime(demand_df["date"], format="%Y-%m-%d")
    for col in ("on_hand_qty", "reserved_qty", "damaged_qty", "incoming_qty", "unit_cost"):
        if bool((_num_series(demand_df[col]) < 0).any()):
            raise ValueError(f"custom_demand_features.csv has negative values in {col}")
    if bool((_num_series(demand_df["reserved_qty"]) > _num_series(demand_df["on_hand_qty"])).any()):
        raise ValueError("custom_demand_features.csv has reserved_qty > on_hand_qty")
    if bool((_num_series(demand_df["damaged_qty"]) > _num_series(demand_df["on_hand_qty"])).any()):
        raise ValueError("custom_demand_features.csv has damaged_qty > on_hand_qty")

    # Order allocation, shortage & replenishment invariants
    order_df = loaded["custom_order_fulfillment.csv"]
    pd.to_datetime(order_df["order_timestamp"])
    avail = (
        _num_series(order_df["on_hand_qty"])
        - _num_series(order_df["reserved_qty"])
        - _num_series(order_df["damaged_qty"])
    ).clip(lower=0)
    if bool((_num_series(order_df["allocated_qty"]) > avail).any()):
        raise ValueError("custom_order_fulfillment.csv allocates more than available stock")
    expected_shortage = (_num_series(order_df["order_qty"]) - _num_series(order_df["allocated_qty"])).clip(lower=0)
    if not bool((_num_series(order_df["shortage_qty"]) == expected_shortage).all()):
        raise ValueError("custom_order_fulfillment.csv violates shortage_qty = max(0, order_qty - allocated_qty)")
    net_shortage = (_num_series(order_df["shortage_qty"]) - _num_series(order_df["incoming_qty"])).clip(lower=0)
    if bool(((net_shortage == 0) & (_num_series(order_df["replenishment_qty"]) > 0)).any()):
        raise ValueError("custom_order_fulfillment.csv double-counts incoming stock in replenishment_qty")
    if bool((_num_series(order_df["replenishment_qty"]) < 0).any()):
        raise ValueError("custom_order_fulfillment.csv has negative replenishment_qty")
    if not set(order_df["fulfilment_status"]).issubset(FULFILMENT_STATUSES):
        raise ValueError("custom_order_fulfillment.csv has invalid fulfilment_status")

    # Shipment feature range validation
    ship_df = loaded["custom_shipment_features.csv"]
    for col in ("route_distance_km", "traffic_delay_minutes", "dispatch_delay_hours", "cargo_missing_qty"):
        if bool((_num_series(ship_df[col]) < 0).any()):
            raise ValueError(f"custom_shipment_features.csv has negative values in {col}")
    for rate_col in ("carrier_on_time_rate", "weather_severity", "flood_risk_level", "landslide_risk_level"):
        vals = _num_series(ship_df[rate_col])
        if bool(((vals < 0) | (vals > 1)).any()):
            raise ValueError(f"custom_shipment_features.csv has out-of-range [0,1] values in {rate_col}")

    # Distributor invariants
    dist_df = loaded["custom_distributor_features.csv"]
    if not set(dist_df["partnership_status"]).issubset(PARTNERSHIP_STATUSES):
        raise ValueError("custom_distributor_features.csv has invalid partnership_status")
    for col in ("available_stock", "reserved_stock", "daily_capacity", "emergency_supply_capacity", "unit_purchase_cost"):
        if bool((_num_series(dist_df[col]) < 0).any()):
            raise ValueError(f"custom_distributor_features.csv has negative values in {col}")
    if bool((_num_series(dist_df["reserved_stock"]) > _num_series(dist_df["available_stock"])).any()):
        raise ValueError("custom_distributor_features.csv has reserved_stock > available_stock")
    if bool((_num_series(dist_df["minimum_order_quantity"]) > _num_series(dist_df["maximum_order_quantity"])).any()):
        raise ValueError("custom_distributor_features.csv has MOQ > MaxOQ")

    # Disruption invariants: reported/suspected must not have confirmed damage/loss
    disr_df = loaded["custom_disruption_events.csv"]
    if not set(disr_df["disruption_type"]).issubset(DISRUPTION_TYPES):
        raise ValueError("custom_disruption_events.csv has invalid disruption_type")
    if not set(disr_df["reported_status"]).issubset(REPORTED_STATUSES):
        raise ValueError("custom_disruption_events.csv has invalid reported_status")
    unconfirmed_df = disr_df[disr_df["reported_status"] != "CONFIRMED"]
    if (
        bool((_num_series(unconfirmed_df["confirmed_damage_qty"]) > 0).any())
        or bool((_num_series(unconfirmed_df["confirmed_missing_qty"]) > 0).any())
    ):
        raise ValueError("Unconfirmed disruption cannot record confirmed damage or missing quantities")

    # Reconciliation arithmetic (single & cumulative multi-part receipts)
    recon_df = loaded["custom_shipment_reconciliation.csv"]
    if not set(recon_df["investigation_status"]).issubset(INVESTIGATION_STATUSES):
        raise ValueError("custom_shipment_reconciliation.csv has invalid investigation_status")
    for col in ("loaded_qty", "good_received_qty", "damaged_received_qty", "remaining_qty", "missing_qty"):
        if bool((_num_series(recon_df[col]) < 0).any()):
            raise ValueError(f"custom_shipment_reconciliation.csv has negative values in {col}")

    for ship_id, grp in recon_df.groupby("shipment_id"):
        grp_sorted = grp.sort_values("receipt_sequence")
        loaded_arr = _num_series(grp_sorted["loaded_qty"]).to_numpy(dtype=int)
        loaded_qty = int(loaded_arr[0])
        if not bool((loaded_arr == loaded_qty).all()):
            raise ValueError(f"Inconsistent loaded_qty across receipts for {ship_id}")
        good_sum = int(_num_series(grp_sorted["good_received_qty"]).sum())
        dmg_sum = int(_num_series(grp_sorted["damaged_received_qty"]).sum())
        final_rem = int(_num_series(grp_sorted["remaining_qty"]).to_numpy(dtype=int)[-1])
        final_miss = int(_num_series(grp_sorted["missing_qty"]).to_numpy(dtype=int)[-1])
        if good_sum + dmg_sum + final_rem + final_miss != loaded_qty:
            raise ValueError(
                f"Reconciliation mismatch for {ship_id}: good({good_sum}) + damaged({dmg_sum}) + "
                f"remaining({final_rem}) + missing({final_miss}) != loaded({loaded_qty})"
            )

    # Metadata source types
    meta_df = loaded["dataset_metadata.csv"]
    if not set(meta_df["source_type"]).issubset(SOURCE_TYPES):
        raise ValueError("dataset_metadata.csv has invalid source_type")

    # Cross-dataset relationship validation (allowing valid optional empty values)
    valid_orders = set(order_df["order_id"].astype(str))
    valid_shipments = set(ship_df["shipment_id"].astype(str))
    valid_distributors = set(dist_df["distributor_id"].astype(str))
    valid_disruptions = set(disr_df["disruption_event_id"].astype(str))

    unknown_ship_orders = set(ship_df["order_id"].astype(str)) - valid_orders
    if unknown_ship_orders:
        raise ValueError(f"custom_shipment_features.csv references unknown order_id(s): {sorted(unknown_ship_orders)}")

    unknown_disr_ships = set(disr_df["shipment_id"].astype(str)) - valid_shipments
    if unknown_disr_ships:
        raise ValueError(f"custom_disruption_events.csv references unknown shipment_id(s): {sorted(unknown_disr_ships)}")

    unknown_recon_ships = set(recon_df["shipment_id"].astype(str)) - valid_shipments
    if unknown_recon_ships:
        raise ValueError(f"custom_shipment_reconciliation.csv references unknown shipment_id(s): {sorted(unknown_recon_ships)}")

    non_empty_order_dists = {str(v) for v in order_df["backup_distributor_id"].tolist() if str(v) != ""}
    unknown_order_dists = non_empty_order_dists - valid_distributors
    if unknown_order_dists:
        raise ValueError(f"custom_order_fulfillment.csv references unknown backup_distributor_id(s): {sorted(unknown_order_dists)}")

    non_empty_disr_dists = {str(v) for v in disr_df["recovery_distributor_id"].tolist() if str(v) != ""}
    unknown_disr_dists = non_empty_disr_dists - valid_distributors
    if unknown_disr_dists:
        raise ValueError(f"custom_disruption_events.csv references unknown recovery_distributor_id(s): {sorted(unknown_disr_dists)}")

    non_empty_ship_disrs = {str(v) for v in ship_df["disruption_event_id"].tolist() if str(v) != ""}
    unknown_ship_disrs = non_empty_ship_disrs - valid_disruptions
    if unknown_ship_disrs:
        raise ValueError(f"custom_shipment_features.csv references unknown disruption_event_id(s): {sorted(unknown_ship_disrs)}")

    return {"directory": str(custom_dir), "tables": tables_summary, "validated": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate and validate SCAI custom operational datasets.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "datasets" / "custom",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    generate_custom_datasets(args.output_dir, seed=args.seed)
    report = validate_custom_datasets(args.output_dir)
    print("Generated and validated custom datasets:", report)
