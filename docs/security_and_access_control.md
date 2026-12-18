# SCAI Platform — Security & Access Control

## 1. Authentication & Session Security
- **Password Hashing:** Argon2 via `argon2-cffi` (`backend/app/core/security.py`), with constant-time `DUMMY_HASH` verification when username is unknown.
- **JWT Tokens:** HS256 signed JWTs (`PyJWT`) requiring `sub`, `iat`, `exp` claims and a minimum 32-character `JWT_SECRET` (`backend/app/core/config.py`).
- **Login Brute-Force Rate Limiting:** Sliding-window throttling in `backend/app/api/auth.py` returns `429 Too Many Requests` after 20 consecutive failures per `(username, client_ip)` within 60 seconds.
- **CORS:** Restricted to configured `CORS_ORIGINS` (`http://localhost:5173,http://127.0.0.1:5173` by default).

## 2. Role-Based Access Control (RBAC) & Ownership Isolation
| Role | Permitted Capabilities |
|---|---|
| `admin` | Full operational access + exclusive user/role management (`user.manage`), system config, ML model training, approval, promotion, rollback & scheduler config |
| `operator` | Order management, inventory, shipments, driver assignment (`shipment.assign_driver`), disruptions, recovery approval, reconciliation, replenishment, distributor sourcing, operational alerts; **fail-closed** to `assigned_warehouse_id` (`NULL` = zero shipment access) |
| `driver` | Scoped strictly to assigned shipments (`assigned_driver_id == user.id`): view route, update transit status (`DISPATCHED`, `IN_TRANSIT`, `DELAYED`, `ARRIVED`), opt-in GPS sharing (`shipment.share_location`); blocked from `DELIVERED`/`CANCELLED` and goods receipts |
| `distributor` | Scoped strictly to own `PartnerDistributor` profile (`/api/distributor/me*`), own inventory, own sourcing requests, assigned replacement shipments & distributor notifications |
| `customer` | Scoped strictly to product browsing, own orders (`/api/orders/my-orders`), own shipments, eligible cancellations & own notifications |
| `viewer` | Read-only access to permitted dashboards and shipments; **fail-closed** to `assigned_warehouse_id` (`NULL` = zero shipment access); all write endpoints return `403` |

## 3. WebSocket, API & Input Protections
- **WebSocket Authentication & Ownership Scoping:** `/ws/events` and `/ws/shipments` require a valid JWT frame within 5 seconds of connect, validate `origin`, and derive `(user_id, role, expires)` via `websocket_user_context(token)`. Clients may send `{"action": "subscribe", "tracking_id": "..."}` which is checked against `ensure_shipment_access`; `publish()` resolves shipment ownership (`assigned_driver_id`, `customer_user_id`, `distributor_owner_id`) and delivers `shipment:*` events only to authorised sessions. Users cannot subscribe to arbitrary `user_id` or unassigned `tracking_id` channels.
- **SQL Injection & Path Traversal:** All database queries use parameterized SQLAlchemy expressions; ML artifact paths are validated against `REGISTRY_ARTIFACTS_DIR` (`_safe_model_path`) to block `..` path traversal.
- **Secret Handling:** Credentials and external notification keys (`SCAI_SMTP_HOST`, `SCAI_SMS_WEBHOOK_URL`) are read from environment variables and never exposed in API responses or frontend bundles.

## 4. Known Security & Operational Limitations
- No external penetration test has been conducted.
- PostgreSQL verification has not yet been performed (all automated tests executed against SQLite).
- WebSocket subscriber state and `_LOGIN_FAILURES` rate-limiting state are process-local (in-memory); multi-worker deployments require a shared event distribution mechanism (such as Redis pub/sub).
- Physical browser GPS behaviour requires a real browser/device test over HTTPS (or localhost).
- OSRM routing provides road geometry/distances without live traffic conditions.
- Operators and viewers with `assigned_warehouse_id = NULL` are fail-closed (no shipment access) until an administrator explicitly assigns a valid warehouse via `PATCH /api/auth/users/{user_id}/warehouse`.
- Driver calamity reports (`POST /api/disruptions/report`) are restricted strictly to the assigned `driver` account, store optional evidence files locally outside executable web roots (`backend/var/disruption_evidence/`), and deliver WebSocket + persisted alerts only to `admin` and `operator` accounts assigned to the shipment's `origin_warehouse_id`.
