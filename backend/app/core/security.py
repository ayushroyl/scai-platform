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

def websocket_identity(token):
    user_id, expires = decode_token(token)
    with SessionLocal() as db:
        if not db.get(User, user_id):
            raise unauthorized()
    return expires
