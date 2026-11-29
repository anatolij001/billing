"""Аутентификация и права: пароль argon2, сессия в подписанной cookie."""

import time
from collections import defaultdict

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlmodel import Session, select

from app.db import get_session
from app.models import BillingObject, User


class LoginLimiter:
    """Не больше limit неудачных попыток за window секунд на пару «адрес + логин»."""

    def __init__(self, limit: int = 5, window: int = 300) -> None:
        self.limit = limit
        self.window = window
        self._failures: dict[str, list[float]] = defaultdict(list)

    def _prune(self, key: str, now: float) -> None:
        cutoff = now - self.window
        self._failures[key] = [moment for moment in self._failures[key] if moment > cutoff]

    def blocked(self, key: str) -> bool:
        now = time.monotonic()
        self._prune(key, now)
        return len(self._failures[key]) >= self.limit

    def fail(self, key: str) -> None:
        self._failures[key].append(time.monotonic())

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


login_limiter = LoginLimiter()

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError):
        return False


def get_current_user(
    request: Request, session: Session = Depends(get_session)
) -> User:
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"})
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        request.session.clear()
        raise HTTPException(status_code=status.HTTP_303_SEE_OTHER, headers={"Location": "/login"})
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Только для админа")
    return user


def available_objects(session: Session, user: User) -> list[BillingObject]:
    """Админ видит все объекты, owner — только свой."""
    statement = select(BillingObject).order_by(BillingObject.sort_order, BillingObject.id)
    objects = list(session.exec(statement))
    if user.role == "admin":
        return objects
    return [obj for obj in objects if obj.owner_user_id == user.id]


def get_object_for_user(session: Session, user: User, object_id: int) -> BillingObject:
    obj = session.get(BillingObject, object_id)
    if obj is None:
        raise HTTPException(status_code=404, detail="Объект не найден")
    if user.role != "admin" and obj.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Объект не найден")
    return obj
