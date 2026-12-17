"""Central path resolution and project configuration for the data-science module."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DATA_SCIENCE_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = DATA_SCIENCE_ROOT.parent
WORKSPACE_ROOT = REPO_ROOT.parent


def _first_existing(candidates: list[Path], fallback: Path) -> Path:
    for path in candidates:
        if path.exists():
            return path
    return fallback


@dataclass(frozen=True)
class DataSciencePaths:
    """Resolved filesystem paths for datasets, models, reports, and plots."""

    root: Path = DATA_SCIENCE_ROOT
    datasets_dir: Path = DATA_SCIENCE_ROOT / "datasets"
    raw_dir: Path = DATA_SCIENCE_ROOT / "datasets" / "raw"
    processed_dir: Path = DATA_SCIENCE_ROOT / "datasets" / "processed"
    synthetic_dir: Path = DATA_SCIENCE_ROOT / "datasets" / "synthetic"
    models_dir: Path = DATA_SCIENCE_ROOT / "models"
    docs_dir: Path = DATA_SCIENCE_ROOT / "docs"
    figures_dir: Path = DATA_SCIENCE_ROOT / "docs" / "figures"

    @property
    def m5_dir(self) -> Path:
        env_val = os.getenv("M5_DATA_DIR")
        candidates = []
        if env_val:
            candidates.append(Path(env_val))
        if os.getenv("SCAI_DATA_DIR"):
            candidates.append(Path(os.environ["SCAI_DATA_DIR"]) / "m5")
            candidates.append(Path(os.environ["SCAI_DATA_DIR"]) / "m5-forecasting-accuracy")
        candidates.extend([
            self.raw_dir / "m5",
            WORKSPACE_ROOT / "datasets" / "m5-forecasting-accuracy",
        ])
        return _first_existing(candidates, self.raw_dir / "m5")

    @property
    def dataco_dir(self) -> Path:
        env_val = os.getenv("DATACO_DATA_DIR")
        candidates = []
        if env_val:
            candidates.append(Path(env_val))
        if os.getenv("SCAI_DATA_DIR"):
            candidates.append(Path(os.environ["SCAI_DATA_DIR"]) / "dataco")
            candidates.append(Path(os.environ["SCAI_DATA_DIR"]) / "DataCoSupplyChainDataset.csv")
        candidates.extend([
            self.raw_dir / "dataco",
            WORKSPACE_ROOT / "datasets" / "DataCoSupplyChainDataset.csv",
        ])
        return _first_existing(candidates, self.raw_dir / "dataco")

    @property
    def olist_dir(self) -> Path:
        env_val = os.getenv("OLIST_DATA_DIR")
        candidates = []
        if env_val:
            candidates.append(Path(env_val))
        if os.getenv("SCAI_DATA_DIR"):
            candidates.append(Path(os.environ["SCAI_DATA_DIR"]) / "olist")
            candidates.append(Path(os.environ["SCAI_DATA_DIR"]) / "olist_customers_dataset.csv")
        candidates.extend([
            self.raw_dir / "olist",
            WORKSPACE_ROOT / "datasets" / "olist_customers_dataset.csv",
        ])
        return _first_existing(candidates, self.raw_dir / "olist")

    def ensure_output_dirs(self) -> None:
        for d in (
            self.processed_dir,
            self.synthetic_dir,
            self.models_dir,
            self.docs_dir,
            self.figures_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


DEFAULT_PATHS = DataSciencePaths()
DEFAULT_RANDOM_SEED = 42
