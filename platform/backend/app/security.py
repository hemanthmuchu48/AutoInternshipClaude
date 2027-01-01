"""Password hashing (stdlib scrypt), session tokens (JWT in an httpOnly cookie) and a small rate limiter."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import User

COOKIE_NAME = 'ai_session'
_SCRYPT = {'n': 2 ** 14, 'r': 8, 'p': 1, 'dklen': 64}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode('utf-8'), salt=salt, **_SCRYPT)
    return 'scrypt$' + base64.b64encode(salt).decode() + '$' + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_b64, digest_b64 = stored.split('$')
        if scheme != 'scrypt':
            return False
        digest = hashlib.scrypt(password.encode('utf-8'), salt=base64.b64decode(salt_b64), **_SCRYPT)
        return hmac.compare_digest(digest, base64.b64decode(digest_b64))
    except Exception:
        return False


def create_token(user: User) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    payload = {'sub': str(user.id), 'ver': user.token_version, 'iat': now,
               'exp': now + dt.timedelta(hours=settings.token_hours)}
    return jwt.encode(payload, settings.secret_key, algorithm='HS256')


def set_session_cookie(response, token: str) -> None:  # noqa: ANN001
    response.set_cookie(COOKIE_NAME, token, httponly=True, secure=settings.cookie_secure, samesite='lax',
                        max_age=settings.token_hours * 3600, path='/')


def clear_session_cookie(response) -> None:  # noqa: ANN001
    response.delete_cookie(COOKIE_NAME, path='/')


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    auth = request.headers.get('Authorization', '')
    if not token and auth.lower().startswith('bearer '):
        token = auth[7:]
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'Please sign in.')
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=['HS256'])
        user = db.get(User, int(payload['sub']))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'Your session has expired. Please sign in again.')
    if not user or not user.is_active or payload.get('ver') != user.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'Your session has expired. Please sign in again.')
    return user


class RateLimiter:
    """In-memory sliding window per key. Fine for one process; use a shared store when scaling out."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_seconds:
                q.popleft()
            if len(q) >= limit:
                retry = int(window_seconds - (now - q[0])) + 1
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                    f'Too many requests. Try again in {retry} seconds.',
                                    headers={'Retry-After': str(retry)})
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else 'unknown'
