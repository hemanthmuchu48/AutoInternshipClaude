from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..models import Profile, User
from ..security import (clear_session_cookie, client_ip, create_token, current_user, hash_password, limiter,
                        set_session_cookie, verify_password)

router = APIRouter(prefix='/api/auth', tags=['auth'])


def _password_rules(v: str) -> str:
    if len(v) < 8:
        raise ValueError('Use at least 8 characters.')
    if v.lower() == v or v.upper() == v or not any(c.isdigit() for c in v):
        raise ValueError('Use upper- and lowercase letters and at least one number.')
    return v


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)
    name: str = Field('', max_length=120)

    _pw = field_validator('password')(_password_rules)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)

    _pw = field_validator('new_password')(_password_rules)


class DeleteAccountIn(BaseModel):
    password: str = Field(max_length=128)


def user_out(u: User) -> dict:
    return {'id': u.id, 'email': u.email, 'name': u.name, 'created_at': u.created_at.isoformat(),
            'ai_enabled': settings.ai_enabled}


@router.post('/register', status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    limiter.check(f'register:{client_ip(request)}', 10, 3600)
    email = body.email.lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, 'An account with this email already exists. Sign in instead.')
    user = User(email=email, password_hash=hash_password(body.password), name=body.name.strip())
    first, _, last = ' '.join(body.name.split()).partition(' ')
    user.profile = Profile(data={'email': email, 'firstName': first, 'lastName': last})
    db.add(user)
    db.commit()
    set_session_cookie(response, create_token(user))
    return user_out(user)


@router.post('/login')
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    limiter.check(f'login:{client_ip(request)}', 20, 900)
    limiter.check(f'login-email:{body.email.lower()}', 8, 900)
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash) or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'Email or password is incorrect.')
    set_session_cookie(response, create_token(user))
    return user_out(user)


@router.post('/logout')
def logout(response: Response):
    clear_session_cookie(response)
    return {'ok': True}


@router.get('/me')
def me(user: User = Depends(current_user)):
    return user_out(user)


@router.post('/change-password')
def change_password(body: ChangePasswordIn, response: Response, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    limiter.check(f'pw:{user.id}', 10, 3600)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, 'Your current password is incorrect.')
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1  # signs out other sessions
    db.commit()
    set_session_cookie(response, create_token(user))
    return {'ok': True}


@router.delete('/account')
def delete_account(body: DeleteAccountIn, response: Response, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, 'Password is incorrect.')
    folder = settings.upload_dir / str(user.id)
    db.delete(user)
    db.commit()
    shutil.rmtree(folder, ignore_errors=True)
    clear_session_cookie(response)
    return {'ok': True}
