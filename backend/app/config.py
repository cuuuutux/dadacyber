from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "dev"
    # Neon の接続プーラー経由の URL(アプリ用)
    database_url: str = "postgresql+psycopg://localhost/dadacyber"
    # マイグレーション用(プーラーではない直接の接続)
    migration_database_url: str | None = None
    cors_origins: str = "http://localhost:3000"

    # メールのリンクの先(画面の URL)
    app_base_url: str = "http://localhost:3000"
    # 同意してもらう利用規約の版(画面から送られた版がこれと違えば断る)
    terms_version: str = "2026-11"
    # 文字入力の正解の HMAC に使うペッパー(32 バイト以上。詳細設計書 9.1)。本番では必須
    flag_pepper: str = ""

    # メール送信(DES-04: 専用の Gmail を SMTP で使う。手元は mailpit)。空なら送らない
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    mail_from: str = "no-reply@localhost"

    @property
    def is_dev(self) -> bool:
        return self.app_env in ("dev", "test")

    @property
    def cookie_secure(self) -> bool:
        # 手元(http://localhost)では Secure を付けると Cookie が送られないため外す
        return not self.is_dev

    @property
    def flag_pepper_bytes(self) -> bytes:
        if self.flag_pepper:
            return self.flag_pepper.encode()
        if self.is_dev:
            return b"dev-only-flag-pepper-do-not-use-in-production"
        raise RuntimeError("FLAG_PEPPER が設定されていません")


settings = Settings()
