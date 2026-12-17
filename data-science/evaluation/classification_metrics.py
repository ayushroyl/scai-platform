"""Classification and regression metrics for shipment delay prediction."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    f1_score,
    mean_absolute_error,
    precision_score,
    recall_score,
    roc_auc_score,
    root_mean_squared_error,
)


def evaluate_delay_classifier(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float = 0.5,
) -> dict[str, float]:
    """Evaluate binary shipment delay classifier using Precision, Recall, F1, and ROC-AUC."""
    y_pred = (np.asarray(y_prob) >= threshold).astype(int)
    return {
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_prob)), 4),
    }


def evaluate_delay_regressor(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Evaluate delay duration estimation using MAE and RMSE."""
    return {
        "mae_days": round(float(mean_absolute_error(y_true, y_pred)), 4),
        "rmse_days": round(float(root_mean_squared_error(y_true, y_pred)), 4),
    }
