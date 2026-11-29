"""Аутентификация и права: пароль argon2, сессия в подписанной cookie."""

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlmodel import Session, select

from app.db import get_session
from app.models import BillingObject, User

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
