from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    # Neon の接続プーラー経由の URL(アプリ用)
    database_url: str = "postgresql+psycopg://localhost/dadacyber"
    # マイグレーション用(プーラーではない直接の接続)
    migration_database_url: str | None = None
    cors_origins: str = "http://localhost:3000"


settings = Settings()
