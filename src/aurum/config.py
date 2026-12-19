"""Application settings loaded from environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for Aurum."""

    app_name: str = "Aurum"
    environment: str = "development"
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_prefix="AURUM_",
        env_file=".env",
        extra="ignore",
    )


settings = Settings()
