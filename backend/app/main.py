from contextlib import asynccontextmanager
import sys
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

# Ensure scai-platform root (containing agentic_ai/ and data-science/) is importable
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.api import (
    agentic,
    auth,
    disruptions,
    distributors,
    ml_lifecycle,
    notifications,
    operations,
    orders,
    reconciliation,
    replenishment,
    shipments,
    simulations,
)
from app.core.config import settings
from app.db.database import get_db
from app.services import websocket
from app.services.replenishment_scheduler import replenishment_scheduler
from app.services.training_scheduler import training_scheduler


@asynccontextmanager
async def lifespan(_app: FastAPI):
    replenishment_scheduler.start()
    training_scheduler.start()
    try:
        yield
    finally:
        training_scheduler.stop()
        replenishment_scheduler.stop()


app = FastAPI(title="SCAI Platform", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "ngrok-skip-browser-warning"],
)
app.include_router(auth.router)
app.include_router(shipments.router)
app.include_router(agentic.router)
app.include_router(operations.router)
app.include_router(orders.router)
app.include_router(distributors.router)
app.include_router(replenishment.router)
app.include_router(disruptions.router)
app.include_router(reconciliation.router)
app.include_router(notifications.router)
app.include_router(ml_lifecycle.router)
app.include_router(simulations.router)
app.include_router(websocket.router)


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable")
    return {"status": "ok", "database": "connected"}
