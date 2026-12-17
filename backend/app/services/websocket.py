import asyncio
import time
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, HTTPException
from starlette.concurrency import run_in_threadpool
from app.core.config import settings
from app.core.security import websocket_identity

router = APIRouter()
subscribers = set()

async def publish(event, tracking_id):
    message = {'event': event, 'tracking_id': tracking_id}
    for queue in tuple(subscribers):
        if queue.full():
            # Events are invalidation notices, not the source of truth.
            while not queue.empty():
                queue.get_nowait()
            queue.put_nowait({'event': 'resync'})
        else:
            queue.put_nowait(message)

@router.websocket('/ws/shipments')
@router.websocket('/ws/events')
async def shipment_socket(ws: WebSocket):
    origin = ws.headers.get('origin')
    if origin and origin not in settings.origins:
        await ws.close(code=1008)
        return
    await ws.accept()
    queue = asyncio.Queue(maxsize=50)
    try:
        auth = await asyncio.wait_for(ws.receive_json(), timeout=5)
        if not isinstance(auth, dict) or not isinstance(auth.get('token'), str):
            await ws.close(code=1008)
            return
        expires = await run_in_threadpool(websocket_identity, auth['token'])
        subscribers.add(queue)
        await ws.send_json({'event': 'ready'})
        while time.time() < expires:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=min(15, max(0.01, expires-time.time())))
            except asyncio.TimeoutError:
                event = {'event': 'heartbeat'}
            if time.time() >= expires:
                break
            await asyncio.wait_for(ws.send_json(event), timeout=5)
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
