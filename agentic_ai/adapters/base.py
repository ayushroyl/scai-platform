"""Shared path resolution, singleton caching, and safe adapter helpers."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_SCIENCE_DIR = REPO_ROOT / "data-science"


def ensure_data_science_on_path() -> Path:
    """Ensure `scai-platform/data-science` is importable without duplicating ML code."""
    ds_str = str(DATA_SCIENCE_DIR)
    if ds_str not in sys.path:
        sys.path.insert(0, ds_str)
    return DATA_SCIENCE_DIR


def get_agentic_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return logger


class AdapterResult(dict[str, Any]):
    """Normalized adapter dictionary payload."""
