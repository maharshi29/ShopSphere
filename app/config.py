from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    mode: Literal["development", "test", "production"] = "development"
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "api"]
    secret: str = Field(min_length=40, repr=False)
    postgres_password: str = Field(min_length=1, repr=False)
    pg_host: str = "127.0.0.1"
    pg_port: int = 5432
    pg_db: str = "shop"
    pg_user: str = "shop"
    redis_url: str = Field("redis://127.0.0.1:6379/0", repr=False)
    demo_password: str = Field("", repr=False)
    metrics_token: str = Field(min_length=24, repr=False)
    task_seconds: int = Field(120, ge=20, le=600)
    ttl: int = 45
    tax_bps: int = Field(500, ge=0, le=10000)
    standard: int = Field(5900, ge=0)
    express: int = Field(12900, ge=0)
    free_at: int = Field(150000, ge=0)
    return_days: int = Field(14, ge=0, le=3650)
    hold_minutes: int = Field(15, gt=0, le=1440)
    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = Field("", repr=False)
    sender: str = "orders@shopsphere.example"
    storage_url: str = ""
    storage_password: str = Field("", repr=False)
    bucket: str = "shopsphere"
    razor_key: str = Field("", repr=False)
    razor_secret: str = Field("", repr=False)
    webhook_secret: str = Field("", repr=False)

    @property
    def url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            self.pg_user,
            self.postgres_password,
            self.pg_host,
            self.pg_port,
            self.pg_db,
        )


cfg = Settings()
