# SCAI Platform — CP1 backend

FastAPI, SQLAlchemy, PostgreSQL, JWT, Argon2 and native WebSockets. Run commands from `backend/` with the virtual environment active.

1. Create PostgreSQL database `scai_db` owned by `scai_user` (or use your existing database).
2. Copy `.env.example` to `.env`, set your database URL and a random secret (`python -c "import secrets; print(secrets.token_urlsafe(48))"`). URL-encode special characters in database passwords.
3. `python -m pip install -r requirements.txt`
4. `alembic upgrade head`
5. `python -m app.seed_user admin admin`, `python -m app.seed_user operator operator`, `python -m app.seed_user viewer viewer`. Enter a distinct strong password when prompted.
6. `python -m uvicorn app.main:app --reload` (for local development only).
7. Swagger UI: http://127.0.0.1:8000/docs. Authorize with the seeded username and password. Login uses form fields `username` and `password`, not JSON.
8. `python -m pytest -q` runs an isolated SQLite smoke/integration test. It does not verify PostgreSQL concurrency or deployment.

## API

All shipment and dashboard endpoints require Bearer auth. Admin/operator may write; viewer is read-only. All three roles have organization-wide read access in this prototype. No public shipment tracking or user registration.

- GET `/api/health`
- POST `/api/auth/login` (form-urlencoded)
- GET `/api/auth/me`
- POST `/api/shipments` (JSON: `product_name`, `quantity`, `origin`, `destination`, optional timezone-aware `expected_delivery`)
- GET `/api/shipments?status=IN_TRANSIT&limit=100&offset=0` (all query fields optional)
- GET `/api/shipments/{tracking_id}` or `/api/track/{tracking_id}`
- PATCH `/api/shipments/{tracking_id}/status` (JSON: `status`, optional `location`, `remarks`; use same status with a new location to record a location-only event)
- GET `/api/shipments/{tracking_id}/history`
- GET `/api/dashboard/stats`

Normal flow: CREATED → DISPATCHED → IN_TRANSIT → OUT_FOR_DELIVERY → DELIVERED. Exceptions: DELAYED, MISSING, CANCELLED with defined transitions. See `app/services/tracking.py`. Shipment event and state changes are committed in a single transaction; PostgreSQL row locking serializes updates to each shipment.

## WebSocket contract

Connect `ws://localhost:8000/ws/shipments` and immediately send JSON `{"token":"<access_token>"}`. Server sends `{"event":"ready"}`. On `shipment:created`, `shipment:updated`, or `resync`, fetch fresh REST data. Heartbeats every 15 seconds. Reconnect and refetch after disconnection; expired tokens require login again. Frontend origins must be included in `CORS_ORIGINS` (comma-separated). Use HTTPS/WSS when deployed. Use a single Uvicorn worker for this prototype; in-process live notifications do not cross worker processes. For a separate laptop, bind to `0.0.0.0` only on a trusted network, set CORS and URLs to the host LAN IP, and allow the port in the firewall. Do not expose credentials over public unencrypted networks.

## Scope and limitations

Status/location reports are operator-entered; no GPS hardware, route estimation, or AI is implemented. WebSockets are best-effort invalidation messages, not durable notifications. This is a hackathon prototype: no refresh tokens, revocation, account provisioning API, production rate limiter, or tenant isolation. Verify the migration and tests against your PostgreSQL installation. Never commit `.env`, virtual environment, or secrets. Commit only work you understand and have actually completed, and use only if organizer AI-assistance rules allow it.
