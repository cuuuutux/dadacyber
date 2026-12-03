"""API のテスト用の準備。

DB を使うテストは、環境変数 TEST_DATABASE_URL の DB(使い捨て)に対して行う。
未設定のときは飛ばす。共有の DB(Neon)を指定しないこと(テストのたびに中身を消す)。
"""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.core.mail import get_mail_sender
from app.core.security import new_token, sha256_hex
from app.database import get_db
from app.main import app

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL が未設定のため、DB を使うテストを飛ばします")
    eng = create_engine(TEST_DATABASE_URL)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    old = settings.migration_database_url
    settings.migration_database_url = TEST_DATABASE_URL
    try:
        command.upgrade(cfg, "head")
    finally:
        settings.migration_database_url = old
    yield eng
    eng.dispose()


TABLES = (
    "admin_audit_logs, user_badges, badges, titles, solves, hint_views, answers, game_sessions,"
    " attachments, hints, choices, questions, terms, categories, user_tokens, admin_sessions,"
    " user_sessions, admins, users"
)


class FakeMailSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append((to, subject, body))


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()

    def _get_db() -> Iterator[Session]:
        s = factory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db
    yield session
    session.close()
    app.dependency_overrides.clear()


@pytest.fixture
def mails(db: Session) -> FakeMailSender:
    sender = FakeMailSender()
    app.dependency_overrides[get_mail_sender] = lambda: sender
    return sender


@pytest.fixture
def client(db: Session) -> TestClient:
    c = TestClient(app)
    token = c.get("/api/v1/auth/csrf").json()["csrf_token"]
    c.headers["X-CSRF-Token"] = token
    return c


@dataclass
class Seed:
    db: Session

    def one(self, sql: str, **params: Any) -> Any:
        result = self.db.execute(text(sql), params)
        value = result.scalar() if result.returns_rows else None
        self.db.commit()
        return value

    def user(self, email: str = "a@example.com", nickname: str = "あい") -> tuple[Any, str]:
        """本登録済みの会員と、そのログイン状態の Cookie の値。"""
        user_id = self.one(
            """
            INSERT INTO users (email, password_hash, nickname, email_verified_at,
                terms_version, terms_agreed_at)
            VALUES (:e, 'x', :n, now(), '2026-11', now()) RETURNING user_id
            """,
            e=email,
            n=nickname,
        )
        return user_id, self.session_for(user_id)

    def session_for(self, user_id: Any) -> str:
        token = new_token()
        self.one(
            """
            INSERT INTO user_sessions (session_token_hash, user_id, expires_at)
            VALUES (:h, :u, now() + interval '1 hour')
            """,
            h=sha256_hex(token),
            u=user_id,
        )
        return token

    def admin(self) -> tuple[int, str]:
        admin_id = self.one(
            "INSERT INTO admins (login_id, password_hash) VALUES ('admin', 'x') RETURNING admin_id"
        )
        token = new_token()
        self.one(
            """
            INSERT INTO admin_sessions (session_token_hash, admin_id, expires_at)
            VALUES (:h, :a, now() + interval '1 hour')
            """,
            h=sha256_hex(token),
            a=admin_id,
        )
        return admin_id, token

    def category(self, name: str = "エンコード", order: int = 1) -> int:
        return self.one(
            "INSERT INTO categories (name, sort_order) VALUES (:n, :o) RETURNING category_id",
            n=name,
            o=order,
        )


@pytest.fixture
def seed(db: Session) -> Seed:
    return Seed(db)
