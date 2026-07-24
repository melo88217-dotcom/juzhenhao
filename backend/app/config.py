from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    app_name: str = "致雅传媒矩阵管理平台"
    database_url: str = "sqlite:///./backend/data/zhiyamedia.db"
    jwt_secret: str = ""
    matrix_asset_encryption_key: str = ""
    jwt_expire_minutes: int = 480
    bootstrap_admin_username: str = "admin"
    bootstrap_admin_password: str = ""
    seed_demo_data: bool = False
    storage_path: Path = Path("./storage")
    cors_origins: str = ""
    scheduler_enabled: bool = True
    scheduler_poll_seconds: int = 30
    daily_sync_hour: int = 6
    app_timezone: str = "Asia/Shanghai"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    def validate_security(self) -> None:
        if self.app_env != "development" and len(self.jwt_secret) < 32:
            raise RuntimeError("JWT_SECRET must contain at least 32 characters outside development")
        if self.app_env != "development" and not self.matrix_asset_encryption_key:
            raise RuntimeError("MATRIX_ASSET_ENCRYPTION_KEY is required outside development")
        if not 0 <= self.daily_sync_hour <= 23:
            raise RuntimeError("DAILY_SYNC_HOUR must be between 0 and 23")
        if self.scheduler_poll_seconds < 5:
            raise RuntimeError("SCHEDULER_POLL_SECONDS must be at least 5")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.validate_security()
    return settings
