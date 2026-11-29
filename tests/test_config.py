import pytest

from app.config import INSECURE_SECRET, Settings


def test_dev_settings_ok():
    Settings(environment="dev").validate_for_prod()


def test_prod_rejects_default_secret():
    settings = Settings(environment="prod", secret_key=INSECURE_SECRET, cookie_secure=True)
    with pytest.raises(RuntimeError):
        settings.validate_for_prod()


def test_prod_rejects_short_secret():
    settings = Settings(environment="prod", secret_key="short", cookie_secure=True)
    with pytest.raises(RuntimeError):
        settings.validate_for_prod()


def test_prod_requires_secure_cookie():
    settings = Settings(environment="prod", secret_key="x" * 40, cookie_secure=False)
    with pytest.raises(RuntimeError):
        settings.validate_for_prod()


def test_prod_accepts_valid_settings():
    Settings(environment="prod", secret_key="x" * 40, cookie_secure=True).validate_for_prod()
