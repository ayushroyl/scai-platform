from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.core.config import settings
from app.db.database import get_db
from app.api import auth, shipments
from app.services import websocket

app = FastAPI(title='SCAI Platform', version='0.1.0')
app.add_middleware(CORSMiddleware, allow_origins=settings.origins, allow_credentials=False, allow_methods=['GET','POST','PATCH'], allow_headers=['Authorization','Content-Type'])
app.include_router(auth.router)
app.include_router(shipments.router)
app.include_router(websocket.router)

@app.get('/api/health')
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text('SELECT 1'))
    except SQLAlchemyError:
        raise HTTPException(503, 'Database unavailable')
    return {'status': 'ok', 'database': 'connected'}
