from collections import defaultdict
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import (
    DUMMY_HASH,
    ROLE_PERMISSIONS,
    VALID_ROLES,
    current_user,
    hasher,
    issue_token,
    require_permission,
    unauthorized,
    verify_password,
)
from app.db.database import get_db
from app.models.user import User
from app.models.warehouse import Warehouse

router = APIRouter(prefix='/api/auth', tags=['Authentication'])

_LOGIN_FAILURES: dict[str, list[float]] = defaultdict(list)
_LOGIN_LOCK = threading.Lock()
_MAX_FAILURES_PER_MINUTE = 20


@router.post('/login')
def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    uname = form.username.strip().lower()
    client_host = request.client.host if request.client else 'unknown'
    rate_key = f'{uname}:{client_host}'
    now = time.monotonic()

    with _LOGIN_LOCK:
        recent = [ts for ts in _LOGIN_FAILURES[rate_key] if now - ts < 60.0]
        _LOGIN_FAILURES[rate_key] = recent
        if len(recent) >= _MAX_FAILURES_PER_MINUTE:
            raise HTTPException(429, 'Too many failed login attempts. Try again shortly.')

    user = db.scalar(select(User).where(User.username == uname))
    if (
        len(form.password) > 1024
        or not verify_password(form.password, user.password_hash if user else DUMMY_HASH)
        or not user
    ):
        with _LOGIN_LOCK:
            _LOGIN_FAILURES[rate_key].append(now)
        raise unauthorized()

    with _LOGIN_LOCK:
        _LOGIN_FAILURES.pop(rate_key, None)

    return {
        'access_token': issue_token(user),
        'token_type': 'bearer',
        'role': user.role,
        'permissions': sorted(ROLE_PERMISSIONS.get(user.role, frozenset())),
    }


@router.get('/me')
def me(user: User = Depends(current_user)):
    return {
        'id': user.id,
        'username': user.username,
        'role': user.role,
        'assigned_warehouse_id': user.assigned_warehouse_id,
        'permissions': sorted(ROLE_PERMISSIONS.get(user.role, frozenset())),
    }


class UserCreateBody(BaseModel):
    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=6, max_length=256)
    role: str
    assigned_warehouse_id: int | None = None


class UserRoleUpdateBody(BaseModel):
    role: str


class UserWarehouseUpdateBody(BaseModel):
    assigned_warehouse_id: int | None = None


@router.get('/drivers')
def list_drivers(
    db: Session = Depends(get_db),
    _user: User = Depends(require_permission('shipment.assign_driver')),
):
    drivers = db.scalars(
        select(User).where(User.role == 'driver').order_by(User.id.asc())
    ).all()
    return [{'id': d.id, 'username': d.username, 'role': d.role} for d in drivers]


@router.get('/users')
def list_users(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_permission('user.manage')),
):
    users = db.scalars(select(User).order_by(User.id.asc())).all()
    return [
        {
            'id': u.id,
            'username': u.username,
            'role': u.role,
            'assigned_warehouse_id': u.assigned_warehouse_id,
        }
        for u in users
    ]


@router.post('/users', status_code=201)
def create_user(
    payload: UserCreateBody,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_permission('user.manage')),
):
    role = payload.role.strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(422, f'Invalid role: {payload.role}')
    if payload.assigned_warehouse_id is not None:
        if db.get(Warehouse, payload.assigned_warehouse_id) is None:
            raise HTTPException(404, 'Assigned warehouse not found')
    uname = payload.username.strip().lower()
    existing = db.scalar(select(User).where(User.username == uname))
    if existing is not None:
        raise HTTPException(409, 'Username already exists')
    user = User(
        username=uname,
        password_hash=hasher.hash(payload.password),
        role=role,
        assigned_warehouse_id=payload.assigned_warehouse_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {
        'id': user.id,
        'username': user.username,
        'role': user.role,
        'assigned_warehouse_id': user.assigned_warehouse_id,
    }


@router.patch('/users/{user_id}/role')
def update_user_role(
    user_id: int,
    payload: UserRoleUpdateBody,
    db: Session = Depends(get_db),
    admin: User = Depends(require_permission('user.manage')),
):
    role = payload.role.strip().lower()
    if role not in VALID_ROLES:
        raise HTTPException(422, f'Invalid role: {payload.role}')
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, 'User not found')
    if target.id == admin.id and role != 'admin':
        raise HTTPException(400, 'Cannot demote your own admin account')
    target.role = role
    db.commit()
    db.refresh(target)
    return {
        'id': target.id,
        'username': target.username,
        'role': target.role,
        'assigned_warehouse_id': target.assigned_warehouse_id,
    }


@router.patch('/users/{user_id}/warehouse')
def update_user_warehouse(
    user_id: int,
    payload: UserWarehouseUpdateBody,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_permission('user.manage')),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, 'User not found')
    if payload.assigned_warehouse_id is not None:
        if db.get(Warehouse, payload.assigned_warehouse_id) is None:
            raise HTTPException(404, 'Assigned warehouse not found')
    target.assigned_warehouse_id = payload.assigned_warehouse_id
    db.commit()
    db.refresh(target)
    return {
        'id': target.id,
        'username': target.username,
        'role': target.role,
        'assigned_warehouse_id': target.assigned_warehouse_id,
    }
