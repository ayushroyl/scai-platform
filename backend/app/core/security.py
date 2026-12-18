from datetime import datetime, timedelta, timezone
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.db.database import get_db, SessionLocal
from app.models.user import User

hasher = PasswordHasher()
DUMMY_HASH = hasher.hash('not-a-real-user-password')
oauth2 = OAuth2PasswordBearer(tokenUrl='/api/auth/login')

def verify_password(password, password_hash):
    try:
        return hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False

def issue_token(user):
    now = datetime.now(timezone.utc)
    return jwt.encode({'sub': str(user.id), 'iat': now, 'exp': now + timedelta(minutes=settings.access_token_minutes)}, settings.jwt_secret, algorithm='HS256')

def unauthorized():
    return HTTPException(401, 'Invalid or expired credentials', headers={'WWW-Authenticate': 'Bearer'})

def decode_token(token):
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=['HS256'], options={'require': ['sub', 'exp', 'iat']})
        return int(claims['sub']), float(claims['exp'])
    except (jwt.PyJWTError, ValueError, TypeError):
        raise unauthorized()

def current_user(token: str = Depends(oauth2), db: Session = Depends(get_db)):
    user_id, _ = decode_token(token)
    user = db.get(User, user_id)
    if not user:
        raise unauthorized()
    return user

def writer(user: User = Depends(current_user)):
    if user.role not in {'admin', 'operator'}:
        raise HTTPException(403, 'Insufficient permissions')
    return user


VALID_ROLES: frozenset[str] = frozenset({
    'admin',
    'operator',
    'driver',
    'distributor',
    'customer',
    'viewer',
})

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    'admin': frozenset({
        'user.manage',
        'system.configure',
        'shipment.view_all',
        'shipment.view_assigned',
        'shipment.assign_driver',
        'shipment.update_status',
        'shipment.share_location',
        'shipment.report_disruption',
        'inventory.manage',
        'distributor.inventory.manage',
        'distributor.request.accept',
        'order.manage',
        'order.create',
        'order.view_own',
        'reconciliation.manage',
        'replenishment.manage',
        'recovery.create',
        'recovery.approve',
        'model.view',
        'model.promote',
        'model.rollback',
        'notification.view',
    }),
    'operator': frozenset({
        'shipment.view_all',
        'shipment.view_assigned',
        'shipment.assign_driver',
        'shipment.update_status',
        'shipment.share_location',
        'shipment.report_disruption',
        'inventory.manage',
        'distributor.inventory.manage',
        'order.manage',
        'reconciliation.manage',
        'replenishment.manage',
        'recovery.create',
        'recovery.approve',
        'model.view',
        'notification.view',
    }),
    'driver': frozenset({
        'shipment.view_assigned',
        'shipment.update_status',
        'shipment.share_location',
        'shipment.report_disruption',
        'notification.view',
    }),
    'distributor': frozenset({
        'distributor.inventory.manage',
        'distributor.request.accept',
        'shipment.view_assigned',
        'shipment.update_status',
        'notification.view',
    }),
    'customer': frozenset({
        'order.create',
        'order.view_own',
        'shipment.view_assigned',
        'notification.view',
    }),
    'viewer': frozenset({
        'shipment.view_all',
        'model.view',
        'notification.view',
    }),
}


def has_permission(user: User, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(user.role, frozenset())


def require_permission(permission: str):
    def _dependency(user: User = Depends(current_user)) -> User:
        if not has_permission(user, permission):
            raise HTTPException(
                403, f"Insufficient permissions: missing '{permission}'"
            )
        return user

    return _dependency


def admin_only(user: User = Depends(current_user)) -> User:
    if user.role != 'admin':
        raise HTTPException(403, 'Administrator privileges required')
    return user

def websocket_user_context(token: str) -> tuple[int, str, float, int | None]:
    user_id, expires = decode_token(token)
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if not user:
            raise unauthorized()
        return user.id, user.role, expires, user.assigned_warehouse_id


def websocket_identity(token):
    _, _, expires, _ = websocket_user_context(token)
    return expires
