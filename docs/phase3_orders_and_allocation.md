# SCAI Platform — Phase 3: Customer Orders & Inventory Allocation

> **Backend Service:** `backend/app/services/orders.py`, `backend/app/services/reservations.py`  
> **FastAPI Router:** `backend/app/api/orders.py`  
> **Frontend UI:** `frontend/src/pages/CustomerOrders.jsx`, `frontend/src/services/orderService.js`

---

## 1. Customer Order Lifecycle
1. Customer (or Operator/Admin) browses `GET /api/products` and submits `POST /api/orders` with one or more `{product_id, quantity}` items and an optional `idempotency_key`.
2. Orders are persisted in `customer_orders` and `customer_order_items` with preserved `ordered_qty`, `allocated_qty`, and `shortage_qty = ordered_qty - allocated_qty`.
3. Resulting order status reflects actual physical reservations:
   - `FULLY_ALLOCATED` — 100% of requested units reserved
   - `PARTIALLY_ALLOCATED` — some units reserved, `shortage_qty > 0` preserved
   - `BACKORDERED` — zero available stock (`total_allocated == 0`)
4. Valid operator transitions (`PATCH /api/orders/{order_id}/status`):
   - `PENDING -> CONFIRMED / PARTIALLY_ALLOCATED / FULLY_ALLOCATED / BACKORDERED / CANCELLED`
   - `FULLY_ALLOCATED / PARTIALLY_ALLOCATED -> CONFIRMED / DISPATCHED / CANCELLED`
   - `CONFIRMED -> DISPATCHED / CANCELLED`
   - `DISPATCHED -> DELIVERED` (terminal; `DELIVERED` and `CANCELLED` cannot transition or be cancelled)

---

## 2. Inventory Availability & Allocation Strategy
- **Authoritative Calculation:** `available_stock = max(0, on_hand_qty - reserved_qty - damaged_qty)` on operational `inventory` records.
- **Exclusions:** Never counts `incoming_qty` (unreceived POs), unreceived distributor stock, unverified shipment quantities, or synthetic CSV data.
- **Deterministic Multi-Warehouse Ranking:**
  1. Preferred `warehouse_id` (if specified)
  2. Warehouses able to fulfill the full `ordered_qty` in one location (avoids unnecessary fragmentation)
  3. Highest `available_stock` descending
  4. Shortest `lead_time_days` ascending

---

## 3. Atomic Reservations & Cancellation
- `reserve_inventory_atomic(..., auto_commit=False)` executes conditional SQL updates:
  `UPDATE inventory SET reserved_qty = reserved_qty + :qty, available_stock = on_hand_qty - (reserved_qty + :qty) - damaged_qty WHERE id = :id AND (on_hand_qty - reserved_qty - damaged_qty) >= :qty`.
- `create_customer_order()` commits the entire order, all line items, all warehouse reservations, and the `CustomerNotification` record in a single database transaction.
- `cancel_customer_order()` releases `ACTIVE` reservations via conditional `UPDATE ... WHERE status = 'ACTIVE'` to prevent double-release and restores `inventory.reserved_qty` / `available_stock`.

---

## 4. API Endpoints & RBAC
- `GET /api/products` (`current_user`)
- `GET /api/inventory/availability` (`current_user`)
- `POST /api/orders` (`customer`, `operator`, `admin` — `viewer` rejected with `403`)
- `GET /api/orders/my-orders` (`current_user` — own orders only)
- `GET /api/orders` (`operator`, `admin` — paginated & filterable)
- `GET /api/orders/{order_id}` & `GET /api/orders/{order_id}/allocations` (`operator`, `admin`, or order owner)
- `POST /api/orders/{order_id}/cancel` (`operator`, `admin`, or order owner; rejects `DISPATCHED`/`DELIVERED`/`CANCELLED` with `409`)
- `PATCH /api/orders/{order_id}/status` (`operator`, `admin`)

---

## 5. Agentic AI Integration & Known Limitations
- `InventoryAgent` consumes `order_id`, `reserved_qty`, `order_shortage_qty`, and `allocations` in `task.payload` without modifying DB stock directly.
- `DistributionAgent` prepares `order_shortage_handover` for Phase 4 backup distributor sourcing.
- **Known Limitations:** Local verification runs against SQLite (`PRAGMA foreign_keys=ON` enabled at runtime); PostgreSQL production deployment should be verified against a live PostgreSQL instance. WebSocket push for `CustomerNotification` and backup distributor sourcing belong to subsequent phases.
