# Phase 9: Automatic Model Retraining, Model Registry and Intelligent Model Lifecycle Management

## 1. Architecture & Eligibility Audit
- **Retrainable ML Models:**
  - `demand_forecasting` (`ML_SUPERVISED` — XGBoost regressor, evaluated on MAE, RMSE, WMAPE, RMSSE with chronological split).
  - `shipment_delay` (`ML_SUPERVISED` — RandomForest classifier & regressor, trained only on completed shipments without post-delivery leakage, evaluated on ROC-AUC, Precision, Recall, F1, Duration MAE).
  - `anomaly_detection` (`ML_UNSUPERVISED` — Isolation Forest + StandardScaler recalibration, evaluated on detection rate and threshold analysis without claiming supervised accuracy).
- **Non-Retrainable Deterministic / OR Capabilities:**
  - `supplier_reliability`: Deterministic weighted scoring recalculated on verified supplier outcomes; historical Olist sellers are kept distinct from operational partner distributors.
  - `inventory_optimisation`: Deterministic EOQ, Safety Stock, Reorder Point, and ABC/XYZ formulas.
  - `route_optimisation`: OR-Tools VRPTW combinatorial solver with explicit synthetic road-network labelling.

## 2. Database Registry & Artifact Management
- **Migration:** `backend/alembic/versions/f6a7b8c9d0e1_phase9_model_lifecycle.py` (`down_revision = "e5f6a7b8c9d0"`).
- **Tables:** `model_registry`, `model_versions`, `training_jobs`, `model_promotion_records`, `training_scheduler_config`.
- **Artifact Storage:** Candidate artifacts are isolated in `data-science/model_registry/{model_name}/{version}/` with SHA-256 checksums, feature schemas, provenance metadata, and dependency versions. Existing production artifacts in `data-science/models/{model_name}/` are never overwritten during candidate training.

## 3. Idle-Time Training Scheduler
- Implemented in `backend/app/services/training_scheduler.py` and started in FastAPI `lifespan`.
- Configurable via `TrainingSchedulerConfig` & environment variables (`SCAI_TRAINING_ENABLED`, `SCAI_TRAINING_START_TIME` default `00:00`, `SCAI_TRAINING_END_TIME` default `04:00`, `SCAI_TRAINING_TIMEZONE`, `SCAI_TRAINING_CHECK_INTERVAL_SECONDS` default `300`, `SCAI_TRAINING_MIN_IDLE_SECONDS` default `600`, `SCAI_TRAINING_CPU_THRESHOLD` default `40%`, `SCAI_TRAINING_RAM_THRESHOLD` default `70%`, `SCAI_TRAINING_MAX_CONCURRENT_JOBS` default `1`).
- Postpones training with persisted `last_postponement_reason` whenever outside the window, CPU/RAM exceeds thresholds, idle duration is insufficient, or another job is `RUNNING`.

## 4. Drift Detection, Approval, Promotion & Rollback
- **PSI Drift Monitoring:** `evaluate_model_drift(...)` uses configurable thresholds (`<0.10` NORMAL, `0.10–0.25` WARNING, `>=0.25` CRITICAL) and distinguishes input feature drift from ground-truth degradation.
- **Admin-Only Governance (`user.role == "admin"`):**
  - Candidates passing model-specific acceptance criteria enter `PENDING_APPROVAL`; inferior candidates are marked `REJECTED`.
  - Administrators approve (`POST /api/ml/models/{model_name}/versions/{version}/approve`), atomically promote with checksum & optimistic version guards (`POST /api/ml/models/{model_name}/versions/{version}/promote`), and roll back (`POST /api/ml/models/{model_name}/rollback`) with mandatory audit reasons.
  - Promotion and rollback clear adapter caches (`get_demand_adapter.cache_clear()`, `get_shipment_adapter.cache_clear()`, `get_anomaly_adapter.cache_clear()`) so adapters load only the active deployed model.

## 5. Known Limitations
- PostgreSQL (`psql`) is not installed in the local Windows environment; database-backed job claiming and concurrent promotion/inventory tests were executed against SQLite (`PRAGMA foreign_keys=ON`). Live PostgreSQL verification remains required before production deployment.
