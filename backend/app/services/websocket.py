import asyncio
from dataclasses import dataclass, field
import time
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.security import websocket_user_context
from app.db.database import SessionLocal
from app.models.distributors import PartnerDistributor
from app.models.orders import CustomerOrder
from app.models.shipment import Shipment
from app.models.user import User

router = APIRouter()


@dataclass(eq=False)
class _Subscriber:
    queue: asyncio.Queue
    user_id: int
    role: str
    assigned_warehouse_id: int | None = None
    subscribed_shipments: set[str] = field(default_factory=set)


subscribers: set[asyncio.Queue] = set()
_session_subscribers: dict[asyncio.Queue, _Subscriber] = {}
user_subscribers: dict[int, set[asyncio.Queue]] = {}
_main_loop: asyncio.AbstractEventLoop | None = None


def _resolve_shipment_scope(tracking_id: str) -> dict[str, int | None] | None:
    with SessionLocal() as db:
        shipment = db.scalar(select(Shipment).where(Shipment.tracking_id == tracking_id))
        if shipment is None:
            return None
        customer_user_id: int | None = None
        if shipment.order_id is not None:
            ord_obj = db.get(CustomerOrder, shipment.order_id)
            if ord_obj is not None:
                customer_user_id = ord_obj.customer_user_id
        distributor_owner_id: int | None = None
        if shipment.partner_distributor_id is not None:
            dist = db.get(PartnerDistributor, shipment.partner_distributor_id)
            if dist is not None:
                distributor_owner_id = dist.owner_user_id
        return {
            "assigned_driver_id": shipment.assigned_driver_id,
            "customer_user_id": customer_user_id,
            "distributor_owner_id": distributor_owner_id,
            "origin_warehouse_id": shipment.origin_warehouse_id,
        }


def _can_deliver_shipment_event(
    sub: _Subscriber, tracking_id: str, scope: dict[str, int | None] | None
) -> bool:
    if sub.subscribed_shipments and tracking_id not in sub.subscribed_shipments:
        return False
    if sub.role == "admin":
        return scope is not None
    if scope is None:
        return False
    if sub.role in {"operator", "viewer"}:
        return (
            sub.assigned_warehouse_id is not None
            and scope["origin_warehouse_id"] == sub.assigned_warehouse_id
        )
    if sub.role == "driver":
        return scope["assigned_driver_id"] == sub.user_id
    if sub.role == "customer":
        return scope["customer_user_id"] == sub.user_id
    if sub.role == "distributor":
        return scope["distributor_owner_id"] == sub.user_id
    return False


def _authorize_ws_subscription(user_id: int, tracking_id: str) -> tuple[bool, str]:
    from app.services.tracking import ensure_shipment_access, find_shipment

    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None:
            return False, "Invalid user"
        try:
            shipment = find_shipment(db, tracking_id)
            ensure_shipment_access(db, shipment, user)
            return True, "ok"
        except HTTPException as exc:
            return False, str(exc.detail)


def _enqueue(queue: asyncio.Queue, message: dict[str, Any]) -> None:
    if queue.full():
        while not queue.empty():
            queue.get_nowait()
        queue.put_nowait({"event": "resync"})
    else:
        queue.put_nowait(message)


def _refresh_subscriber_warehouse_scopes(user_ids: set[int]) -> dict[int, int | None]:
    if not user_ids:
        return {}
    with SessionLocal() as db:
        rows = db.execute(
            select(User.id, User.assigned_warehouse_id).where(User.id.in_(user_ids))
        ).all()
        return {uid: wh_id for uid, wh_id in rows}


async def publish(event: str, tracking_id: Any) -> None:
    message = {"event": event, "tracking_id": tracking_id}
    is_shipment_event = isinstance(tracking_id, str) and event.startswith("shipment:")
    scope: dict[str, int | None] | None = None
    if is_shipment_event:
        scope = await run_in_threadpool(_resolve_shipment_scope, tracking_id)
        scoped_uids = {
            sub.user_id
            for sub in _session_subscribers.values()
            if sub.role in {"operator", "viewer"}
        }
        if scoped_uids:
            fresh_wh = await run_in_threadpool(
                _refresh_subscriber_warehouse_scopes, scoped_uids
            )
            for sub in _session_subscribers.values():
                if sub.user_id in fresh_wh:
                    sub.assigned_warehouse_id = fresh_wh[sub.user_id]

    for sub in tuple(_session_subscribers.values()):
        if is_shipment_event and not _can_deliver_shipment_event(sub, tracking_id, scope):
            continue
        try:
            _enqueue(sub.queue, message)
        except Exception:
            continue


async def publish_disruption_event(
    event: str,
    *,
    disruption_id: int,
    warehouse_id: int | None,
    tracking_id: str | None = None,
    severity_level: str | None = None,
    lifecycle_status: str | None = None,
) -> None:
    """Broadcast disruption alerts ONLY to admins and operators assigned to warehouse_id."""
    scoped_uids = {
        sub.user_id
        for sub in _session_subscribers.values()
        if sub.role == "operator"
    }
    if scoped_uids:
        fresh_wh = await run_in_threadpool(_refresh_subscriber_warehouse_scopes, scoped_uids)
        for sub in _session_subscribers.values():
            if sub.user_id in fresh_wh:
                sub.assigned_warehouse_id = fresh_wh[sub.user_id]

    frame: dict[str, Any] = {
        "event": event,
        "disruption_id": disruption_id,
        "warehouse_id": warehouse_id,
        "tracking_id": tracking_id,
        "severity_level": severity_level,
        "lifecycle_status": lifecycle_status,
    }
    for sub in tuple(_session_subscribers.values()):
        if sub.role == "admin":
            pass
        elif sub.role == "operator":
            if warehouse_id is None or sub.assigned_warehouse_id != warehouse_id:
                continue
        else:
            continue
        try:
            _enqueue(sub.queue, frame)
        except Exception:
            continue


def dispatch_ws_disruption_event(
    event: str,
    *,
    disruption_id: int,
    warehouse_id: int | None,
    tracking_id: str | None = None,
    severity_level: str | None = None,
    lifecycle_status: str | None = None,
) -> None:
    """Thread-safe sync helper to push a disruption event over WebSocket."""
    if not _session_subscribers:
        return
    loop = _main_loop
    if loop is not None and loop.is_running():
        try:
            asyncio.run_coroutine_threadsafe(
                publish_disruption_event(
                    event,
                    disruption_id=disruption_id,
                    warehouse_id=warehouse_id,
                    tracking_id=tracking_id,
                    severity_level=severity_level,
                    lifecycle_status=lifecycle_status,
                ),
                loop,
            )
        except Exception:
            pass


async def publish_user_notification(user_id: int, notification: dict[str, Any]) -> bool:
    """Push a persisted notification frame only to active WebSocket sessions of user_id."""
    queues = tuple(user_subscribers.get(user_id, ()))
    if not queues:
        return False
    frame = {"event": "notification", "notification": notification}
    delivered = False
    for queue in queues:
        try:
            _enqueue(queue, frame)
            delivered = True
        except Exception:
            continue
    return delivered


def dispatch_ws_notification(user_id: int, notification: dict[str, Any]) -> bool:
    """Thread-safe sync helper to push a notification over WebSocket if user has active sessions."""
    queues = tuple(user_subscribers.get(user_id, ()))
    if not queues:
        return False

    loop = _main_loop
    if loop is not None and loop.is_running():
        try:
            fut = asyncio.run_coroutine_threadsafe(
                publish_user_notification(user_id, notification), loop
            )
            return bool(fut.result(timeout=1.0))
        except Exception:
            return False

    delivered = False
    frame = {"event": "notification", "notification": notification}
    for queue in queues:
        try:
            if not queue.full():
                queue.put_nowait(frame)
                delivered = True
        except Exception:
            continue
    return delivered


@router.websocket("/ws/shipments")
@router.websocket("/ws/events")
async def shipment_socket(ws: WebSocket):
    global _main_loop
    try:
        _main_loop = asyncio.get_running_loop()
    except RuntimeError:
        pass

    origin = ws.headers.get("origin")
    if origin and origin not in settings.origins:
        await ws.close(code=1008)
        return
    await ws.accept()
    queue: asyncio.Queue = asyncio.Queue(maxsize=50)
    user_id: int | None = None
    try:
        auth = await asyncio.wait_for(ws.receive_json(), timeout=5)
        if not isinstance(auth, dict) or not isinstance(auth.get("token"), str):
            await ws.close(code=1008)
            return
        user_id, role, expires, assigned_warehouse_id = await run_in_threadpool(
            websocket_user_context, auth["token"]
        )
        sub = _Subscriber(
            queue=queue,
            user_id=user_id,
            role=role,
            assigned_warehouse_id=assigned_warehouse_id,
        )
        subscribers.add(queue)
        _session_subscribers[queue] = sub
        if ws.url.path.endswith("/ws/events"):
            user_subscribers.setdefault(user_id, set()).add(queue)
        await ws.send_json({"event": "ready", "user_id": user_id, "role": role})

        recv_task: asyncio.Task | None = None
        queue_task: asyncio.Task | None = None
        while time.time() < expires:
            remaining = max(0.01, expires - time.time())
            if recv_task is None:
                recv_task = asyncio.create_task(ws.receive_json())
            if queue_task is None:
                queue_task = asyncio.create_task(queue.get())

            done, _ = await asyncio.wait(
                {recv_task, queue_task},
                timeout=min(15.0, remaining),
                return_when=asyncio.FIRST_COMPLETED,
            )

            if time.time() >= expires:
                break

            if not done:
                await asyncio.wait_for(ws.send_json({"event": "heartbeat"}), timeout=5)
                continue

            if queue_task in done:
                event = queue_task.result()
                queue_task = None
                await asyncio.wait_for(ws.send_json(event), timeout=5)

            if recv_task in done:
                msg = recv_task.result()
                recv_task = None
                if isinstance(msg, dict):
                    action = str(msg.get("action") or "").lower()
                    tid = msg.get("tracking_id")
                    if action == "subscribe" and isinstance(tid, str) and tid.strip():
                        tid = tid.strip()
                        ok, detail = await run_in_threadpool(
                            _authorize_ws_subscription, user_id, tid
                        )
                        if ok:
                            sub.subscribed_shipments.add(tid)
                            await ws.send_json({"event": "subscribed", "tracking_id": tid})
                        else:
                            await ws.send_json(
                                {
                                    "event": "subscription_denied",
                                    "tracking_id": tid,
                                    "detail": detail,
                                }
                            )
                    elif action == "unsubscribe" and isinstance(tid, str):
                        sub.subscribed_shipments.discard(tid.strip())
                        await ws.send_json({"event": "unsubscribed", "tracking_id": tid.strip()})
                    elif action == "ping":
                        await ws.send_json({"event": "pong"})

        for pending in (recv_task, queue_task):
            if pending is not None and not pending.done():
                pending.cancel()
        await ws.close(code=1008)
    except (HTTPException, ValueError, asyncio.TimeoutError):
        try:
            await ws.close(code=1008)
        except (RuntimeError, WebSocketDisconnect):
            pass
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
    finally:
        subscribers.discard(queue)
        _session_subscribers.pop(queue, None)
        if user_id is not None and user_id in user_subscribers:
            user_subscribers[user_id].discard(queue)
            if not user_subscribers[user_id]:
                user_subscribers.pop(user_id, None)
