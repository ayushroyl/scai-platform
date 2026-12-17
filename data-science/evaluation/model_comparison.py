"""Helpers to build and persist structured model comparison tables."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd


def save_model_comparison(
    rows: list[dict[str, Any]],
    csv_path: Path,
    json_path: Path | None = None,
) -> pd.DataFrame:
    """Save a model comparison table to CSV and optionally JSON."""
    df = pd.DataFrame(rows)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(csv_path, index=False)
    if json_path is not None:
        json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return df
