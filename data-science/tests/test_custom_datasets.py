"""Automated validation, business-logic, and reproducibility tests for SCAI custom operational datasets."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.preprocessing.custom_datasets import (
    DEFAULT_SAFETY_BUFFER,
    REQUIRED_SCHEMAS,
    compute_replenishment_qty,
    generate_custom_datasets,
    validate_custom_datasets,
)

REPO_CUSTOM_DIR = Path(__file__).resolve().parents[1] / "datasets" / "custom"


def test_repo_custom_datasets_exist_and_validate() -> None:
    report = validate_custom_datasets(REPO_CUSTOM_DIR)
    assert report["validated"] is True
    assert set(report["tables"].keys()) == set(REQUIRED_SCHEMAS.keys())
    assert report["tables"]["custom_demand_features.csv"]["rows"] == 200
    assert report["tables"]["custom_shipment_features.csv"]["rows"] == 30
    assert report["tables"]["custom_distributor_features.csv"]["rows"] == 20
    assert report["tables"]["custom_order_fulfillment.csv"]["rows"] == 40
    assert report["tables"]["custom_disruption_events.csv"]["rows"] == 9
    assert report["tables"]["custom_shipment_reconciliation.csv"]["rows"] == 12
    assert report["tables"]["dataset_metadata.csv"]["rows"] == 6


def test_generator_is_reproducible(tmp_path: Path) -> None:
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"
    dfs_a = generate_custom_datasets(dir_a, seed=42)
    dfs_b = generate_custom_datasets(dir_b, seed=42)
    for fname in REQUIRED_SCHEMAS:
        pd.testing.assert_frame_equal(dfs_a[fname], dfs_b[fname])


def test_replenishment_incoming_covers_shortage() -> None:
    assert compute_replenishment_qty(shortage_qty=50, eligible_incoming_qty=50) == 0
    assert compute_replenishment_qty(shortage_qty=50, eligible_incoming_qty=80) == 0
    assert compute_replenishment_qty(shortage_qty=0, eligible_incoming_qty=10) == 0


def test_replenishment_incoming_partially_covers_shortage() -> None:
    # net_shortage = 100 - 60 = 40; with safety_buffer=40 -> 80
    assert compute_replenishment_qty(shortage_qty=100, eligible_incoming_qty=60) == 40 + DEFAULT_SAFETY_BUFFER
    # Configurable safety buffer
    assert compute_replenishment_qty(shortage_qty=100, eligible_incoming_qty=60, safety_buffer=15) == 55


def test_rejects_duplicate_order_id(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_order_fulfillment.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df = pd.concat([df, df.iloc[[0]]], ignore_index=True)
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="duplicate"):
        validate_custom_datasets(tmp_path)


def test_rejects_pii_column(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_order_fulfillment.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df["email"] = "hidden@example.com"
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="PII"):
        validate_custom_datasets(tmp_path)


def test_rejects_unconfirmed_disruption_with_confirmed_damage(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_disruption_events.csv"
    df = pd.read_csv(path, keep_default_na=False)
    idx = df.index[df["reported_status"] == "REPORTED"][0]
    df.loc[idx, "confirmed_damage_qty"] = 5
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="Unconfirmed disruption"):
        validate_custom_datasets(tmp_path)


def test_rejects_reconciliation_arithmetic_mismatch(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_shipment_reconciliation.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[df["shipment_id"] == "SHP-2026-0014", "missing_qty"] = 99
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="Reconciliation mismatch"):
        validate_custom_datasets(tmp_path)


def test_rejects_order_shortage_formula_violation(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_order_fulfillment.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[0, "shortage_qty"] = 999
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="shortage_qty"):
        validate_custom_datasets(tmp_path)


def test_rejects_negative_demand_quantities(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_demand_features.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[0, "on_hand_qty"] = -5
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="negative values"):
        validate_custom_datasets(tmp_path)


def test_rejects_distributor_moq_greater_than_maxoq(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_distributor_features.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[0, "minimum_order_quantity"] = 999
    df.loc[0, "maximum_order_quantity"] = 100
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="MOQ > MaxOQ"):
        validate_custom_datasets(tmp_path)


def test_rejects_invalid_metadata_source_type(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "dataset_metadata.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[0, "source_type"] = "fabricated"
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="source_type"):
        validate_custom_datasets(tmp_path)


def test_rejects_negative_route_distance(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_shipment_features.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[0, "route_distance_km"] = -10.5
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="route_distance_km"):
        validate_custom_datasets(tmp_path)


def test_rejects_carrier_on_time_rate_below_zero(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_shipment_features.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[0, "carrier_on_time_rate"] = -0.1
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="carrier_on_time_rate"):
        validate_custom_datasets(tmp_path)


def test_rejects_carrier_on_time_rate_above_one(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_shipment_features.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[0, "carrier_on_time_rate"] = 1.25
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="carrier_on_time_rate"):
        validate_custom_datasets(tmp_path)


def test_rejects_negative_cargo_missing_qty(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_shipment_features.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[0, "cargo_missing_qty"] = -3
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="cargo_missing_qty"):
        validate_custom_datasets(tmp_path)


def test_rejects_invalid_cross_dataset_foreign_keys(tmp_path: Path) -> None:
    generate_custom_datasets(tmp_path, seed=42)
    path = tmp_path / "custom_disruption_events.csv"
    df = pd.read_csv(path, keep_default_na=False)
    df.loc[0, "shipment_id"] = "SHP-DOES-NOT-EXIST"
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="unknown shipment_id"):
        validate_custom_datasets(tmp_path)
