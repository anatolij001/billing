from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_SECRET = "dev-only-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="BILLING_",
        extra="ignore",
    )

    database_url: str = "sqlite:///./billing.sqlite"
    secret_key: str = INSECURE_SECRET
    cookie_secure: bool = False
    session_max_age: int = 60 * 60 * 12
    app_name: str = "Коммуналка"
    environment: str = "dev"

    def validate_for_prod(self) -> None:
        """В prod нельзя стартовать с дев-секретом и без HTTPS-cookie."""
        if self.environment != "prod":
            return
        if self.secret_key == INSECURE_SECRET or len(self.secret_key) < 32:
            raise RuntimeError("BILLING_SECRET_KEY не задан или слишком короткий")
        if not self.cookie_secure:
            raise RuntimeError("В prod нужен BILLING_COOKIE_SECURE=1")


@lru_cache
def get_settings() -> Settings:
    return Settings()
