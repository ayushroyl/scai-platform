"""Reproducible demand forecast inference for 7, 14, and 28-day horizons."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from src.common.config import DEFAULT_PATHS
from src.common.schemas import DemandForecastItem
from src.feature_engineering.m5_features import FEATURE_COLUMNS, encode_categorical_codes


class DemandForecastPredictor:
    """Loads saved demand forecasting artifacts and produces product/store-level forecasts."""

    def __init__(self, model_dir: Path | None = None) -> None:
        self.model_dir = model_dir or (DEFAULT_PATHS.models_dir / "demand_forecasting")
        model_path = self.model_dir / "demand_model.joblib"
        if not model_path.exists():
            raise FileNotFoundError(
                f"Trained demand model not found at '{model_path}'. Run training first."
            )
        self.model = joblib.load(model_path)
        self.feature_list: list[str] = json.loads(
            (self.model_dir / "feature_list.json").read_text(encoding="utf-8")
        )
        self.category_maps: dict[str, dict[str, int]] = json.loads(
            (self.model_dir / "category_maps.json").read_text(encoding="utf-8")
        )
        self.metadata: dict[str, Any] = json.loads(
            (self.model_dir / "model_metadata.json").read_text(encoding="utf-8")
        )
        self.residual_quantiles: dict[str, Any] = json.loads(
            (self.model_dir / "residual_quantiles.json").read_text(encoding="utf-8")
        )

    def predict(
        self,
        product_id: str,
        store_id: str,
        horizon_days: int = 7,
        panel_df: pd.DataFrame | None = None,
        calendar_df: pd.DataFrame | None = None,
    ) -> dict[str, Any]:
        """Generate daily and aggregated horizon demand forecasts for a product-store pair."""
        if horizon_days not in (7, 14, 28) and not (1 <= horizon_days <= 28):
            raise ValueError("horizon_days must be between 1 and 28 (standard: 7, 14, 28).")

        if panel_df is not None:
            panel = panel_df
            series_hist = panel[
                (panel["item_id"].astype(str) == str(product_id))
                & (panel["store_id"].astype(str) == str(store_id))
            ].sort_values("day_idx")
            if series_hist.empty:
                known_stores = set(panel["store_id"].astype(str).unique())
                if str(store_id) not in known_stores:
                    raise KeyError(f"Unknown store_id '{store_id}'.")
                raise KeyError(f"Unknown product_id '{product_id}' in store '{store_id}'.")
        else:
            import pyarrow.compute as pc
            import pyarrow.parquet as pq

            needed_cols = [
                "id", "item_id", "dept_id", "cat_id", "store_id", "state_id",
                "day_idx", "date", "sales", "sell_price",
            ]
            table = pq.read_table(
                DEFAULT_PATHS.processed_dir / "m5_recent_panel.parquet",
                columns=needed_cols,
            )
            store_mask = pc.equal(table["store_id"], str(store_id))
            store_table = table.filter(store_mask)
            if store_table.num_rows == 0:
                raise KeyError(f"Unknown store_id '{store_id}'.")
            item_mask = pc.equal(store_table["item_id"], str(product_id))
            series_hist = store_table.filter(item_mask).to_pandas().sort_values("day_idx")
            del table, store_table
            if series_hist.empty:
                raise KeyError(f"Unknown product_id '{product_id}' in store '{store_id}'.")

        cal = (
            calendar_df
            if calendar_df is not None
            else pd.read_csv(DEFAULT_PATHS.m5_dir / "calendar.csv")
        ).copy()
        cal["date"] = pd.to_datetime(cal["date"])
        cal["day_idx"] = cal["d"].str.replace("d_", "", regex=False).astype(int)
        cal["has_event"] = (
            cal["event_name_1"].notna() | cal["event_name_2"].notna()
        ).astype(int)

        last_day_idx = int(series_hist["day_idx"].max())
        future_cal = cal[
            (cal["day_idx"] > last_day_idx)
            & (cal["day_idx"] <= last_day_idx + horizon_days)
        ].sort_values("day_idx")

        if len(future_cal) < horizon_days:
            # Extend dates cleanly if calendar ends earlier
            last_date = pd.to_datetime(series_hist["date"].max())
            rows = []
            for step in range(1, horizon_days + 1):
                dt = last_date + pd.Timedelta(days=step)
                rows.append(
                    {
                        "day_idx": last_day_idx + step,
                        "date": dt,
                        "has_event": 0,
                        "snap_CA": 0,
                        "snap_TX": 0,
                        "snap_WI": 0,
                    }
                )
            future_cal = pd.DataFrame(rows)

        meta_row = series_hist.iloc[-1]
        meta_df = pd.DataFrame(
            [
                {
                    "store_id": str(meta_row["store_id"]),
                    "cat_id": str(meta_row["cat_id"]),
                    "dept_id": str(meta_row["dept_id"]),
                    "state_id": str(meta_row["state_id"]),
                    "item_id": str(meta_row["item_id"]),
                }
            ]
        )
        meta_enc, _ = encode_categorical_codes(meta_df, category_maps=self.category_maps)

        sales_buf = series_hist["sales"].astype(float).tolist()[-28:]
        if len(sales_buf) < 28:
            sales_buf = [0.0] * (28 - len(sales_buf)) + sales_buf

        last_price = float(
            series_hist["sell_price"].ffill().iloc[-1]
            if series_hist["sell_price"].notna().any()
            else 0.0
        )
        state_val = str(meta_row["state_id"])
        q10 = float(self.residual_quantiles["q10"])
        q90 = float(self.residual_quantiles["q90"])
        interval_method = str(self.residual_quantiles["method"])

        daily_forecasts: list[dict[str, Any]] = []
        for _, cal_row in future_cal.iterrows():
            dt = pd.to_datetime(cal_row["date"])
            arr = np.array(sales_buf[-28:], dtype=np.float32)
            row_feats = {
                "day_of_week": int(dt.dayofweek),
                "day_of_month": int(dt.day),
                "month": int(dt.month),
                "year": int(dt.year),
                "is_weekend": int(dt.dayofweek >= 5),
                "is_holiday": int(cal_row["has_event"]),
                "snap": int(cal_row.get(f"snap_{state_val}", 0)),
                "lag_1": float(arr[-1]),
                "lag_7": float(arr[-7]),
                "lag_14": float(arr[-14]),
                "lag_28": float(arr[-28]),
                "rolling_mean_7": float(arr[-7:].mean()),
                "rolling_mean_14": float(arr[-14:].mean()),
                "rolling_mean_28": float(arr.mean()),
                "rolling_std_7": float(arr[-7:].std(ddof=1)),
                "rolling_std_28": float(arr.std(ddof=1)),
                "sell_price": last_price,
                "price_change": 0.0,
                "store_code": int(meta_enc["store_code"].iloc[0]),
                "cat_code": int(meta_enc["cat_code"].iloc[0]),
                "dept_code": int(meta_enc["dept_code"].iloc[0]),
                "state_code": int(meta_enc["state_code"].iloc[0]),
                "item_code": int(meta_enc["item_code"].iloc[0]),
            }
            x_row = pd.DataFrame([row_feats])[self.feature_list]
            pred = max(0.0, float(self.model.predict(x_row)[0]))
            sales_buf.append(pred)

            item = DemandForecastItem(
                product_id=str(product_id),
                store_id=str(store_id),
                forecast_date=dt.strftime("%Y-%m-%d"),
                forecast_horizon_days=horizon_days,
                predicted_demand=round(pred, 3),
                prediction_lower=round(max(0.0, pred + q10), 3),
                prediction_upper=round(max(0.0, pred + q90), 3),
                interval_method=interval_method,
                model_name=self.metadata["model_name"],
                model_version=self.metadata["model_version"],
            )
            daily_forecasts.append(item.model_dump())

        total_demand = round(sum(d["predicted_demand"] for d in daily_forecasts), 2)
        return {
            "product_id": str(product_id),
            "store_id": str(store_id),
            "forecast_horizon_days": horizon_days,
            "predicted_demand": total_demand,
            "model_name": self.metadata["model_name"],
            "model_version": self.metadata["model_version"],
            "daily_forecasts": daily_forecasts,
        }


def predict_demand(
    product_id: str,
    store_id: str,
    horizon_days: int = 7,
) -> dict[str, Any]:
    """Convenience function for backend API and agent tool integration."""
    predictor = DemandForecastPredictor()
    return predictor.predict(
        product_id=product_id,
        store_id=store_id,
        horizon_days=horizon_days,
    )
