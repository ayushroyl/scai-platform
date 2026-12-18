# SCAI Platform — Four-Role User Manual

## 1. Authentication & Role Isolation
All users sign in at `/login`. The backend issues an HS256 JWT containing the user's `id`, and both backend RBAC and frontend `PermissionGuard` / `Sidebar.jsx` enforce role boundaries. Customers and distributors can only access their own records.

## 2. Admin / Executive Experience
- **Executive Overview (`/dashboard`):** Displays supply-chain KPIs, active shipments, and critical alerts.
- **ML & Simulator (`/analytics`):**
  - Run interactive Demand Forecast, Shipment Delay, Route Optimisation, and Anomaly Detection checks.
  - Manage the **ML Model Registry, Drift & Lifecycle Panel**: inspect all 6 capabilities, trigger candidate training (`Train Candidate`), review metrics/provenance, `Approve` / `Reject` / `Promote to Production` candidates, `Rollback` to prior verified versions (reason required), and configure the idle-time training scheduler.
- **AI Agents (`/agents`) & AI Approvals (`/recommendations`):** Monitor the 6 specialised agents and approve/reject agentic recommendations.
- **Settings (`/settings`):** Configure backend API URL, demo fallback toggle, and connectivity diagnostics.

## 3. Operator Experience
- **Orders (`/orders`):** Search, filter, inspect warehouse allocations, and manage customer order statuses.
- **Inventory (`/inventory`) & Replenishment (`/replenishment`):** Monitor `available_stock = on_hand - reserved - damaged`, review EOQ/ROP recommendations, approve purchase orders, and record verified PO receipts.
- **Shipments (`/shipments`) & Reconciliation (`/reconciliation`):** Track shipments using **Demo Tracking Mode** (6-stage local simulation) or opt-in **Real GPS Mode** (`navigator.geolocation` + `/api/shipments/{tracking_id}/gps`), update dispatch/destination coordinates, finalize dispatch manifests, record partial goods receipt checkpoints, reverse miscounted receipts, and investigate discrepancies.
- **Distributors (`/distributors`):** Register/verify partner distributors, manage distributor stock, and issue backup sourcing requests.
- **Disruptions (`/disruptions`):** Report calamities/delays (`REPORTED`), verify (`CONFIRMED`), run impact analysis, and execute human-approved recovery plans.
- **Notifications (`/notifications`):** View `Operations & Delivery` alerts, inspect failed deliveries, and retry delivery safely.

## 4. Partner Distributor Experience (`/distributor-portal`)
- Automatically routed to `/distributor-portal` upon login.
- View registered distributor profile, partnership status (`ACTIVE`, etc.), and reliability score.
- Update own product inventory (`PUT /api/distributor/me/inventory`) with non-negative stock validation.
- Review incoming backup sourcing requests, click **Accept & Reserve** (triggers atomic stock reservation) or **Reject**, and view assigned replacement shipments.
- View distributor-scoped notifications.

## 5. Customer Experience (`/customer`)
- Automatically routed to `/customer` upon login.
- Browse the product catalogue, choose your delivery hub/address, add items to the cart, and submit real orders (`POST /api/orders`).
- Track own shipments and replacement fulfilment shipments (`LiveTrackingPanel` in `/customer`) with revised ETA and notifications.
- Track order allocation status (`ALLOCATED`, `PARTIALLY_ALLOCATED`, `BACKORDERED`, `DISPATCHED`, `DELIVERED`, `CANCELLED`) and cancel eligible orders.
- Receive order, shipment delay, recovery, and delivery notifications via the header bell and `/notifications`.
