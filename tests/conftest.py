import os
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

os.environ.setdefault("BILLING_ENVIRONMENT", "dev")
os.environ.setdefault("BILLING_SECRET_KEY", "test-secret-key-0123456789-abcdefgh")

from app.db import get_session  # noqa: E402
from app.models import Accrual, BillingObject, Service, User  # noqa: E402
from app.security import hash_password  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    yield engine
    SQLModel.metadata.drop_all(engine)


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


@pytest.fixture
def admin(session):
    user = User(
        login="admin-test",
        full_name="Тестовый Админ",
        role="admin",
        password_hash=hash_password("test-password-123"),
    )
    session.add(user)
    session.commit()
    return user


@pytest.fixture
def owner(session):
    user = User(
        login="owner-test",
        full_name="Тестовый Собственник",
        role="owner",
        password_hash=hash_password("test-password-456"),
    )
    session.add(user)
    session.commit()
    return user


@pytest.fixture
def objects(session, owner):
    first = BillingObject(code="test-a", title="Объект А", payer_line="Тестов Т.Т., ул. Тестовая 1")
    second = BillingObject(
        code="test-b", title="Объект Б", payer_line="Тестов Т.Т., ул. Тестовая 2",
        owner_user_id=owner.id,
    )
    session.add(first)
    session.add(second)
    session.commit()
    services = []
    for obj in (first, second):
        for index, title in enumerate(("СВЕТ", "ВОДА")):
            service = Service(object_id=obj.id, code=title.lower(), title=title, sort_order=index)
            session.add(service)
            services.append(service)
    session.commit()
    return first, second, services


@pytest.fixture
def accrual(session, objects):
    first, _, services = objects
    light = services[0]
    row = Accrual(
        object_id=first.id,
        service_id=light.id,
        year=2025,
        month=1,
        prev=Decimal("0"),
        cur=Decimal("114"),
        consumption=Decimal("114"),
        rate=Decimal("6.53"),
        amount=Decimal("744.42"),
        rest=Decimal("0"),
    )
    session.add(row)
    session.commit()
    return row


@pytest.fixture
def client(engine):
    from app.main import create_app

    app = create_app()

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, login_name: str, password: str):
    return client.post("/login", data={"login": login_name, "password": password})


@pytest.fixture
def admin_client(client, admin):
    response = login(client, admin.login, "test-password-123")
    assert response.status_code == 200
    return client


@pytest.fixture
def owner_client(client, owner):
    response = login(client, owner.login, "test-password-456")
    assert response.status_code == 200
    return client
