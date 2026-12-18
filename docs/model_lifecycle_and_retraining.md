# SCAI Platform — Automatic Model Lifecycle & Retraining

## 1. Capability Classification
- **Retrainable ML Models:**
  - `demand_forecasting` (`ML_SUPERVISED`, XGBoost)
  - `shipment_delay` (`ML_SUPERVISED`, RandomForest classifier + regressor)
  - `anomaly_detection` (`ML_UNSUPERVISED`, Isolation Forest + StandardScaler)
- **Non-Retrainable Deterministic / OR Capabilities:**
  - `supplier_reliability` (deterministic weighted scoring on verified outcomes)
  - `inventory_optimisation` (deterministic EOQ, Safety Stock, ROP, ABC/XYZ)
  - `route_optimisation` (OR-Tools VRPTW solver)

## 2. Retraining & Promotion Workflow
```mermaid
flowchart LR
    Prod["Current Production (models/{name}/)"] --> Val["Validate Data (Schema, Leakage, Min Samples)"]
    Val -->|Insufficient| Skip["SKIPPED_INSUFFICIENT_DATA"]
    Val -->|Valid| Train["Isolated Candidate Training (model_registry/{name}/{version}/)"]
    Train --> Eval["Chronological Evaluation & Baseline Comparison"]
    Eval -->|Worse / Failed| Rej["REJECTED (Production Untouched)"]
    Eval -->|Passed| Pend["PENDING_APPROVAL"]
    Pend -->|Admin Approve| App["APPROVED"]
    App -->|Admin Promote + Checksum + Adapter Reload| Dep["DEPLOYED"]
    Dep -->|Admin Rollback| RB["ROLLED_BACK (Previous Version Restored)"]
```

## 3. Idle-Time Training Scheduler (`backend/app/services/training_scheduler.py`)
Controlled by `TrainingSchedulerConfig` and environment variables:
- `SCAI_TRAINING_ENABLED` (default `true`)
- `SCAI_TRAINING_START_TIME` / `SCAI_TRAINING_END_TIME` (default `00:00`–`04:00`)
- `SCAI_TRAINING_TIMEZONE` (default `UTC`)
- `SCAI_TRAINING_CHECK_INTERVAL_SECONDS` (default `300`)
- `SCAI_TRAINING_MIN_IDLE_SECONDS` (default `600`)
- `SCAI_TRAINING_CPU_THRESHOLD` (default `40.0%`)
- `SCAI_TRAINING_RAM_THRESHOLD` (default `70.0%`)
- `SCAI_TRAINING_MAX_CONCURRENT_JOBS` (default `1`)

If any condition fails, the scheduler postpones execution, records `last_postponement_reason`, and never interrupts active API requests.

## 4. PSI Drift Monitoring & Governance
- `evaluate_model_drift(...)` computes Population Stability Index (PSI) with configurable thresholds (`< 0.10` `NORMAL`, `0.10–0.25` `WARNING`, `>= 0.25` `CRITICAL`) and explicitly distinguishes feature drift from ground-truth degradation.
- **Admin-Only Governance:** Only `admin` users can start manual training, approve/reject candidates, promote approved versions, roll back to prior versions, or modify scheduler config.
- **Limitations:** Promotion locking (`_PROMOTION_LOCK`) and scheduler threads are single-worker scoped; multi-worker deployments require PostgreSQL `SELECT ... FOR UPDATE` / advisory locks.
