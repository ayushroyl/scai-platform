# Phase 8: Intelligent Customer, Operator and Distributor Notification System

## 1. Architecture Overview
Phase 8 implements a central, event-driven notification pipeline on top of the extended `CustomerNotification` and `NotificationPreference` models:

`Business Event → Notification Service → Recipient & Preference Resolution → DB Persistence (Idempotent) → User-Scoped WebSocket Push → Frontend Bell & Notification Centre`

## 2. Event Catalogue & Categories
Defined in `backend/app/services/notifications.py` (`EVENT_CATALOGUE`):
- **Categories:** `ORDER`, `INVENTORY`, `SHIPMENT`, `DISRUPTION`, `RECONCILIATION`, `RECOVERY`, `REPLENISHMENT`, `DISTRIBUTOR`, `SYSTEM`
- **Priorities:** `LOW`, `NORMAL`, `HIGH`, `CRITICAL`
- **Delivery States:** `PENDING`, `SENT`, `DELIVERED`, `FAILED`, `RETRYING`, `READ`, `NOT_CONFIGURED`

## 3. Event Triggers & Business Integrity
- Integrated into `orders.py`, `distributors.py`, `disruptions.py`, `reconciliation.py`, and `tracking.py`.
- Notifications are persisted with `idempotency_key` deduplication inside the business transaction (never committed if the business transaction rolls back).
- Unchanged shipment statuses/ETAs do not generate duplicate notifications.
- Notification retries (`POST /api/notifications/{id}/retry`) only re-attempt delivery and never repeat business operations.

## 4. WebSocket Authentication & Delivery (`backend/app/services/websocket.py`)
- `/ws/events` and `/ws/shipments` authenticate JWT tokens via `websocket_user_context(token)`, deriving `(user_id, role, expires)` strictly from the validated token.
- Active sessions are tracked per user (`user_subscribers[user_id]`), supporting multiple concurrent sessions per user and isolated user-targeted pushes.
- Clients retrieve missed notifications on reconnect via `GET /api/notifications`.
- **Limitation:** `user_subscribers` is in-memory per FastAPI worker process; multi-worker deployments would require a shared pub/sub broker (e.g., Redis) for cross-worker WebSocket fan-out.

## 5. Optional Email & SMS Configuration
- Disabled by default; reads `SCAI_SMTP_HOST` / `SCAI_SMS_WEBHOOK_URL` from environment variables.
- When unconfigured, `external_status` is explicitly recorded as `NOT_CONFIGURED` without pretending external delivery succeeded.

## 6. Database Changes
- Migration `backend/alembic/versions/e5f6a7b8c9d0_phase8_notifications.py` (`down_revision = "d4e5f6a7b8c9"`):
  - Extended `customer_notifications` with `event_id`, `event_type`, `priority`, `disruption_id`, `distributor_id`, `related_entity_type`, `related_entity_id`, `action_url`, `channel`, `delivery_status`, `delivery_attempts`, `last_delivery_error`, `external_status`, `idempotency_key`, `read_at`, `updated_at`, and indexes.
  - Added `notification_preferences`.

## 7. API Endpoints (`backend/app/api/notifications.py`)
- **Current User:** `GET /api/notifications`, `GET /api/notifications/unread-count`, `GET /api/notifications/{id}`, `PATCH /api/notifications/{id}/read`, `PATCH /api/notifications/read-all`, `GET /api/notifications/preferences`, `PATCH /api/notifications/preferences`.
- **Operator / Admin:** `GET /api/notifications/operations`, `GET /api/notifications/delivery-status`, `POST /api/notifications/{id}/retry`.
- **Distributor:** `GET /api/notifications/distributor`.

## 8. Frontend (`frontend/src/components/Navbar.jsx`, `frontend/src/pages/Notifications.jsx`)
- Replaced hardcoded demo bell alerts in `Navbar.jsx` with live unread count, WebSocket subscription, and click-to-read navigation.
- Added `/notifications` route with `My Notifications`, `Operations & Delivery`, and `Preferences` tabs.
