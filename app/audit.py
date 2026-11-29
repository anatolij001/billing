"""Журнал изменений: кто, когда, что."""

import json

from sqlmodel import Session

from app.models import AuditLog, User


def record(
    session: Session,
    user: User | None,
    action: str,
    entity: str,
    entity_id: str | int = "",
    data: dict | None = None,
) -> None:
    entry = AuditLog(
        user_id=user.id if user else None,
        login=user.login if user else "",
        action=action,
        entity=entity,
        entity_id=str(entity_id),
        payload=json.dumps(data or {}, ensure_ascii=False, default=str),
    )
    session.add(entry)
