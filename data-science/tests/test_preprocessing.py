"""Unit tests for M5 preprocessing, validation, duplicate checks, and error handling."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from src.preprocessing.m5_inspection import inspect_m5_datasets
from src.preprocessing.m5_preprocessor import _melt_and_merge_store, _prepare_calendar


def test_inspect_missing_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        inspect_m5_datasets(tmp_path / "does_not_exist")


def test_inspect_missing_required_files_raises(tmp_path: Path) -> None:
    (tmp_path / "calendar.csv").write_text("d,date\nd_1,2011-01-29\n", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        inspect_m5_datasets(tmp_path)


def test_prepare_calendar_rejects_duplicate_days(tmp_path: Path) -> None:
    cal_path = tmp_path / "calendar.csv"
    cal_path.write_text(
        "date,wm_yr_wk,weekday,wday,month,year,d,event_name_1,event_type_1,event_name_2,event_type_2,snap_CA,snap_TX,snap_WI\n"
        "2011-01-29,11101,Saturday,1,1,2011,d_1,,,,,0,0,0\n"
        "2011-01-30,11101,Sunday,2,1,2011,d_1,,,,,0,0,0\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate"):
        _prepare_calendar(cal_path)


def test_melt_and_merge_store_preserves_row_count_and_flags_missing_prices() -> None:
    store_wide = pd.DataFrame(
        {
            "id": ["FOODS_1_001_CA_1_evaluation"],
            "item_id": ["FOODS_1_001"],
            "dept_id": ["FOODS_1"],
            "cat_id": ["FOODS"],
            "store_id": ["CA_1"],
            "state_id": ["CA"],
            "d_1": [3],
            "d_2": [0],
        }
    )
    cal = pd.DataFrame(
        {
            "d": ["d_1", "d_2"],
            "date": pd.to_datetime(["2011-01-29", "2011-01-30"]),
            "day_idx": [1, 2],
            "wm_yr_wk": [11101, 11101],
            "wday": [1, 2],
            "weekday": ["Saturday", "Sunday"],
            "month": [1, 1],
            "year": [2011, 2011],
            "has_event": [0, 0],
            "event_name_1": ["None", "None"],
            "event_type_1": ["None", "None"],
            "event_name_2": ["None", "None"],
            "event_type_2": ["None", "None"],
            "snap_CA": [0, 1],
            "snap_TX": [0, 0],
            "snap_WI": [0, 0],
        }
    )
    # No price for item -> must preserve row count and mark price_missing=1
    empty_prices = pd.DataFrame(columns=["store_id", "item_id", "wm_yr_wk", "sell_price"])
    long_df = _melt_and_merge_store(store_wide, ["d_1", "d_2"], cal, empty_prices)
    assert len(long_df) == 2
    assert (long_df["price_missing"] == 1).all()
    assert long_df["snap"].tolist() == [0, 1]
