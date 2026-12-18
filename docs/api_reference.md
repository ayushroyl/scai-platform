# SCAI Platform — API Reference

Interactive OpenAPI/Swagger documentation is available locally when FastAPI is running at `http://localhost:8000/docs` (and ReDoc at `http://localhost:8000/redoc`).

All protected endpoints require an `Authorization: Bearer <JWT>` header obtained from `POST /api/auth/login`. Role guards:
- **Public:** `/api/health`, `/api/auth/login`
- **Authenticated (`current_user`):** All signed-in users (`admin`, `operator`, `distributor`, `customer`, `viewer`)
- **Writer (`writer`):** `admin`, `operator`
- **Admin (`admin_only`):** `admin` only

## 1. Authentication & Health
| Method | Route | Role | Purpose |
|---|---|---|---|
| `GET` | `/api/health` | Public | Database connectivity check |
| `POST` | `/api/auth/login` | Public | OAuth2 form login (`username`, `password`) with 429 rate limiting |
| `GET` | `/api/auth/me` | Authenticated | Current user `id`, `username`, `role` |

## 2. Shipments & Operations
| Method | Route | Role | Purpose |
|---|---|---|---|
| `POST` | `/api/shipments` | `writer` | Create shipment + emit WS event |
| `GET` | `/api/shipments` | Authenticated | List shipments (filter by `status`, paginated) |
| `GET` | `/api/shipments/{tracking_id}` / `/api/track/{tracking_id}` | Authenticated | Get shipment details |
| `PATCH` | `/api/shipments/{tracking_id}/status` | `writer` | Transition shipment status + notify customer/operators |
| `PATCH` | `/api/shipments/{tracking_id}/locations` | `writer` | Set verified origin/destination coordinates & revised ETA |
| `POST` | `/api/shipments/{tracking_id}/gps/start` / `stop` | `writer` | Opt-in start/stop real GPS tracking for active shipment |
| `POST` | `/api/shipments/{tracking_id}/gps` | `writer` | Record validated real GPS reading (rejects stale/out-of-bounds) |
| `GET` | `/api/shipments/{tracking_id}/gps/history` | Authenticated (owner/`writer`) | Retrieve real GPS telemetry history |
| `GET` | `/api/shipments/{tracking_id}/history` | Authenticated | Shipment event timeline |
| `GET` | `/api/dashboard/stats` | Authenticated | Shipment status counts |
| `GET` | `/api/disruptions` / `PATCH /api/disruptions/{event_id}` | Auth / `writer` | Legacy disruption list & status update |
| `GET` / `POST` / `PUT` | `/api/inventory`, `/api/inventory/{inventory_id}` | Auth / `writer` | Warehouse inventory management |
| `GET` | `/api/suppliers` | Authenticated | Supplier reliability list |
| `POST` | `/api/analytics/demand-forecast` | Authenticated | Run XGBoost demand forecast |
| `POST` | `/api/analytics/shipment-delay` | Authenticated | Run shipment delay prediction |
| `POST` | `/api/analytics/route-optimisation` | Authenticated | Run OR-Tools VRPTW route optimisation |
| `POST` | `/api/analytics/anomaly-check` | Authenticated | Run Isolation Forest anomaly check |

## 3. Customer Orders (`backend/app/api/orders.py`)
| Method | Route | Role | Purpose |
|---|---|---|---|
| `GET` | `/api/products` | Authenticated | Browse product catalogue |
| `GET` | `/api/inventory/availability` | Authenticated | Check available stock (`on_hand - reserved - damaged`) |
| `POST` | `/api/orders` | Authenticated (not `viewer`) | Place order with atomic multi-warehouse allocation |
| `GET` | `/api/orders/my-orders` | Authenticated | Customer's own orders |
| `GET` | `/api/orders` | `writer` | All customer orders (filterable/paginated) |
| `GET` | `/api/orders/{order_id}` | Owner or `writer` | Order detail |
| `GET` | `/api/orders/{order_id}/allocations` | Owner or `writer` | Warehouse allocation lines |
| `POST` | `/api/orders/{order_id}/cancel` | Owner or `writer` | Cancel eligible order & release reservations |
| `PATCH` | `/api/orders/{order_id}/delivery-location` | Owner or `writer` | Update customer delivery address & coordinates pre-dispatch |
| `PATCH` | `/api/orders/{order_id}/status` | `writer` | Update order fulfilment status |

## 4. Partner Distributors & Backup Sourcing (`backend/app/api/distributors.py`)
| Method | Route | Role | Purpose |
|---|---|---|---|
| `POST` / `GET` | `/api/distributors`, `/api/distributors/{id}` | `writer` | Register, list, inspect partner distributors |
| `POST` | `/api/distributors/import-csv` | `writer` | Bulk import partner distributors |
| `PATCH` | `/api/distributors/{id}` | `writer` | Update distributor profile/status |
| `GET` / `PUT` | `/api/distributors/{id}/inventory` | `writer` | Manage distributor product stock |
| `GET` / `POST` | `/api/sourcing/recommendations`, `/api/sourcing-requests` | `writer` | Discover nearby distributors & create sourcing requests |
| `POST` | `/api/sourcing-requests/{id}/approve|reject|cancel` | `writer` | Operator sourcing request lifecycle |
| `GET` | `/api/distributor/me`, `/api/distributor/me/inventory` | `distributor` | Own distributor profile & inventory |
| `PUT` | `/api/distributor/me/inventory` | `distributor` | Transactional own-stock update |
| `GET` | `/api/distributor/me/sourcing-requests` | `distributor` | Own incoming sourcing requests |
| `POST` | `/api/distributor/me/sourcing-requests/{id}/accept|reject` | `distributor` | Atomic stock reservation accept or reject |

## 5. Replenishment (`backend/app/api/replenishment.py`)
| Method | Route | Role | Purpose |
|---|---|---|---|
| `GET` | `/api/replenishment/overview`, `/api/replenishment/analysis` | `writer` | ROP/EOQ/safety-stock evaluation |
| `POST` / `GET` | `/api/replenishment/recommendations`, `/{id}/approve|reject` | `writer` | Generate, approve (creates PO), or reject recommendations |
| `GET` / `POST` | `/api/purchase-orders`, `/api/purchase-orders/{po_id}/receive` | `writer` | List POs and record atomic verified PO receipts |
| `POST` / `GET` / `PUT` | `/api/replenishment/monitor`, `/monitor/status`, `/config` | `writer` | Manual trigger, status, and scheduler config |

## 6. Disruptions & Recovery (`backend/app/api/disruptions.py`)
| Method | Route | Role | Purpose |
|---|---|---|---|
| `GET` / `POST` | `/api/disruptions/incidents/overview`, `/api/disruptions/incidents` | `writer` | Incident KPIs & idempotent disruption reporting |
| `GET` / `POST` / `PATCH` | `/api/disruptions/incidents/{id}`, `/verify`, `/lifecycle` | `writer` | Inspect, verify (`CONFIRMED`), transition lifecycle |
| `POST` / `GET` | `/api/disruptions/incidents/{id}/impact`, `/recovery-plans` | `writer` | Impact analysis & ranked recovery plan generation |
| `POST` / `GET` | `/api/recovery/plans/{id}/approve|reject|execute`, `/api/recovery/executions` | `writer` | Human-approved recovery execution & audit log |

## 7. Shipment Reconciliation (`backend/app/api/reconciliation.py`)
| Method | Route | Role | Purpose |
|---|---|---|---|
| `GET` | `/api/reconciliation/overview`, `/api/reconciliation/metrics` | `writer` | Reconciliation KPIs & discrepancy metrics |
| `POST` / `GET` | `/api/reconciliation/manifests`, `/{manifest_id}` | `writer` | Finalize single/multi-product dispatch manifests |
| `POST` | `/api/reconciliation/receipts`, `/{receipt_id}/reverse` | `writer` | Idempotent partial receipts (credits good stock only) & audited reversals |
| `GET` / `PATCH` | `/api/reconciliation/records`, `/{recon_id}/investigate` | `writer` | Inspect reconciliations & update discrepancy investigation |

## 8. Notifications & WebSockets (`backend/app/api/notifications.py`, `services/websocket.py`)
| Method | Route | Role | Purpose |
|---|---|---|---|
| `GET` | `/api/notifications`, `/unread-count`, `/{id}` | Authenticated (owner) | Own notifications & missed-event retrieval |
| `PATCH` | `/api/notifications/{id}/read`, `/read-all` | Authenticated (not `viewer`) | Mark read |
| `GET` / `PATCH` | `/api/notifications/preferences` | Authenticated (not `viewer`) | Channel & category preferences |
| `GET` / `POST` | `/api/notifications/operations`, `/delivery-status`, `/{id}/retry` | `writer` | Operator alert monitoring & delivery-only retry |
| `GET` | `/api/notifications/distributor` | `distributor` / `writer` | Distributor-scoped notifications |
| `WS` | `/ws/events`, `/ws/shipments` | Authenticated JWT | User-scoped notifications (`/ws/events`) & shipment invalidations |

## 9. Agentic AI & ML Lifecycle (`backend/app/api/agentic.py`, `ml_lifecycle.py`)
| Method | Route | Role | Purpose |
|---|---|---|---|
| `POST` / `GET` | `/api/events`, `/api/workflows`, `/api/agents`, `/api/recommendations` | Auth / `writer` | Event ingestion, workflow history, agent execution & approvals |
| `GET` | `/api/ml/models`, `/{model_name}`, `/versions`, `/pending-approval` | Authenticated | Model registry, versions, metrics & provenance |
| `GET` | `/api/ml/training/jobs`, `/monitoring`, `/monitoring/drift`, `/scheduler/status` | Authenticated | Training jobs, PSI drift & scheduler status |
| `POST` / `PATCH` | `/api/ml/training/{model_name}/start`, `/versions/{v}/approve|reject|promote`, `/rollback`, `/scheduler/config` | `admin` only | Admin-gated candidate training, approval, atomic promotion, rollback & scheduler config |

## 8. Six-Role User Management, Driver Assignment & Ownership-Scoped WebSockets (Stages 1–2)
| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/auth/users` | `admin` (`user.manage`) | List all users and roles |
| `POST` | `/api/auth/users` | `admin` (`user.manage`) | Create user with one of 6 valid roles (`admin`, `operator`, `driver`, `distributor`, `customer`, `viewer`) |
| `PATCH` | `/api/auth/users/{user_id}/role` | `admin` (`user.manage`) | Update user role (self-demotion blocked) |
| `PATCH` | `/api/auth/users/{user_id}/warehouse` | `admin` (`user.manage`) | Assign or clear `assigned_warehouse_id` scope for fail-closed operator/viewer access |
| `GET` | `/api/auth/drivers` | `admin`, `operator` (`shipment.assign_driver`) | List available driver accounts for shipment assignment |
| `POST` | `/api/shipments/{tracking_id}/assign-driver` | `admin`, `operator` (`shipment.assign_driver`) | Assign or clear an authorised `driver` user on a shipment |
| `WS` | `/ws/events`, `/ws/shipments` | Authenticated JWT | Ownership-scoped shipment events (`subscribe`/`unsubscribe` per `tracking_id` validated via `ensure_shipment_access` before delivery) |

## 9. Stage 3 — Driver Calamity Reporting & Warehouse-Scoped Operator Alerts
| Method | Endpoint | Access | Description |
|---|---|---|---|
| `POST` | `/api/disruptions/report` | `driver` only (`shipment.report_disruption`) | Submit driver calamity/incident report for assigned shipment; idempotent; notifies warehouse-scoped operators & admins |
| `GET` | `/api/disruptions/my-reports` | `driver` only | List incident reports submitted by the authenticated driver |
| `GET` | `/api/disruptions/incidents` | `admin`, `operator` | List incidents with severity, category, status, date & search filters (fail-closed to operator's `assigned_warehouse_id`) |
| `GET` | `/api/disruptions/{incident_id}` | `admin`, scoped `operator`, reporting `driver` | Fetch incident details including `audit_history` |
| `PATCH` | `/api/disruptions/{incident_id}/status` | `admin`, scoped `operator` | Enforce auditable lifecycle transitions (`SUBMITTED -> ACKNOWLEDGED -> INVESTIGATING -> RESOLVED -> CLOSED`) |
| `POST` / `GET` | `/api/disruptions/{incident_id}/evidence` | Authorised `driver` / `operator` / `admin` | Secure local evidence upload (JPEG/PNG/WEBP/PDF, <=5 MB, UUID key) & authenticated download |
| `WS` | `/ws/events` (`DISRUPTION_REPORTED`, `DISRUPTION_ACKNOWLEDGED`, `DISRUPTION_STATUS_UPDATED`) | `admin`, assigned-warehouse `operator` | Near-real-time warehouse-scoped disruption alerts |

## 10. Stage 4 — Intelligent Recovery & Multi-Distributor Sourcing
| Method | Endpoint | Access | Description |
|---|---|---|---|
| `POST` / `GET` | `/api/disruptions/incidents/{disruption_id}/impact` | `admin`, scoped `operator` | Impact summary: affected shipments, orders, products, financial exposure, urgency & data completeness |
| `POST` / `GET` | `/api/disruptions/incidents/{disruption_id}/recovery-plans` | `admin`, scoped `operator` | Generates/lists ranked strategies (`BACKUP_DISTRIBUTOR_PARTIAL/FULL` with multi-distributor splits, `WAREHOUSE_TRANSFER`, `SUPPLIER_REPLENISHMENT`, `REROUTE_OR_TOOLS`, `WAIT_MONITOR`) |
| `POST` | `/api/recovery/plans/{plan_id}/approve` / `reject` | `admin`, scoped `operator` | Atomic human approval/rejection with optional `reason` |
| `POST` | `/api/recovery/plans/{plan_id}/execute` | `admin`, scoped `operator` | Atomic multi-distributor reservation, `BackupSourcingRequest` + linked replacement `Shipment` creation, and distributor notifications |

## 11. Stage 5 — Predictive Risk Intelligence & What-If Simulator
| Method | Endpoint | Access | Description |
|---|---|---|---|
| `GET` | `/api/risk/overview` | `admin`, scoped `operator`, scoped `viewer` | Unified predictive risk summary across shipments, inventory, distributors & warehouses |
| `GET` | `/api/risk/shipments`, `/inventory`, `/distributors` | `admin`, scoped `operator`, scoped `viewer` | Detailed ML + deterministic risk assessments (excludes future leakage; labels low-history partners `LOW DATA / INSUFFICIENT EVIDENCE`) |
| `POST` | `/api/simulations` | `admin`, scoped `operator` | Execute isolated What-if scenario (`TRANSPORTATION_CALAMITY`, `DISTRIBUTOR_FAILURE`, `DEMAND_SPIKE`, `WAREHOUSE_LOSS`, `SUPPLIER_DELAY`, `COMBINED`) |
| `GET` | `/api/simulations`, `/api/simulations/{sim_id}` | `admin`, scoped `operator`, scoped `viewer` | Retrieve saved simulation runs, snapshots, model versions & assumptions |
| `POST` | `/api/simulations/compare` | `admin`, scoped `operator`, scoped `viewer` | Side-by-side comparison of 2–10 simulation runs |

## 12. Stage 6 — Customer Experience & Shipment Chain-of-Custody
| Method | Endpoint | Access | Description |
|---|---|---|---|
| `POST` | `/api/shipments/{tracking_id}/confirm-loading` | Assigned `driver`, `operator`, `admin` | Pre-dispatch loading confirmation (`loaded_qty`, `damaged_qty`, `missing_qty`); flags operators on discrepancies |
| `GET` | `/api/shipments/{tracking_id}/custody` | Ownership-scoped `current_user` | Chronological chain-of-custody timeline; filters internal events and masks internal remarks for `customer` |
| `GET` | `/api/orders/{order_id}/fulfilment-summary` | Order-owning `customer`, `operator`, `admin` | Multi-shipment fulfilment, `ShipmentReconciliation` totals, original vs. revised ETA transparency, and customer confirmations |
| `POST` | `/api/orders/{order_id}/confirm-delivery` | Order-owning `customer`, `operator`, `admin` | Records customer receipt confirmation or discrepancy report (`CustomerDeliveryConfirmation`), preserving reconciliation and alerting operators on discrepancies |
