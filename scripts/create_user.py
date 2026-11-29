"""Создание пользователя (в MVP — одна админская учётка).

Пример:
    uv run python -m scripts.create_user --login admin --name "Админ"
Пароль читается со stdin без эха либо из BILLING_NEW_PASSWORD.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from sqlmodel import Session, select

from app.db import get_engine
from app.models import User
from app.security import hash_password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Создать или обновить пользователя")
    parser.add_argument("--login", required=True)
    parser.add_argument("--name", default="")
    parser.add_argument("--role", default="admin", choices=("admin", "owner"))
    args = parser.parse_args(argv)

    password = os.environ.get("BILLING_NEW_PASSWORD")
    if not password:
        password = getpass.getpass("Пароль: ")
        repeat = getpass.getpass("Повторите: ")
        if password != repeat:
            print("Пароли не совпадают", file=sys.stderr)
            return 1
    if len(password) < 10:
        print("Пароль короче 10 символов", file=sys.stderr)
        return 1

    with Session(get_engine()) as session:
        user = session.exec(select(User).where(User.login == args.login)).first()
        if user is None:
            user = User(login=args.login, full_name=args.name, role=args.role)
        user.password_hash = hash_password(password)
        user.full_name = args.name or user.full_name
        user.role = args.role
        user.is_active = True
        session.add(user)
        session.commit()
        print(f"Пользователь {args.login} сохранён")
    return 0


if __name__ == "__main__":
    sys.exit(main())
