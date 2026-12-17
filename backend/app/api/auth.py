from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.security import current_user, issue_token, verify_password, unauthorized, DUMMY_HASH
from app.db.database import get_db
from app.models.user import User

router = APIRouter(prefix='/api/auth', tags=['Authentication'])

@router.post('/login')
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == form.username.strip().lower()))
    if len(form.password) > 1024 or not verify_password(form.password, user.password_hash if user else DUMMY_HASH) or not user:
        raise unauthorized()
    return {'access_token': issue_token(user), 'token_type': 'bearer', 'role': user.role}

@router.get('/me')
def me(user: User = Depends(current_user)):
    return {'id': user.id, 'username': user.username, 'role': user.role}
