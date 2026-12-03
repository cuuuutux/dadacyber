"""users・user_tokens の読み書き(会員登録・メール確認)。"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

VERIFY_EMAIL = "verify_email"


@dataclass(frozen=True)
class UserRow:
    user_id: UUID
    email: str
    email_verified_at: datetime | None
    created_at: datetime


class UserRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def find_active_by_email(self, email: str, *, for_update: bool = False) -> UserRow | None:
        sql = """
            SELECT user_id, email, email_verified_at, created_at FROM users
            WHERE lower(email) = lower(:email) AND deleted_at IS NULL
        """
        if for_update:
            sql += " FOR UPDATE"
        row = self._db.execute(text(sql), {"email": email}).mappings().first()
        return UserRow(**row) if row else None

    def create_pending(
        self, email: str, password_hash: str, nickname: str, terms_version: str
    ) -> UUID:
        return self._db.execute(
            text(
                """
                INSERT INTO users (email, password_hash, nickname, terms_version, terms_agreed_at)
                VALUES (:email, :ph, :nickname, :tv, now())
                RETURNING user_id
                """
            ),
            {"email": email, "ph": password_hash, "nickname": nickname, "tv": terms_version},
        ).scalar_one()

    def overwrite_pending(
        self, user_id: UUID, email: str, password_hash: str, nickname: str, terms_version: str
    ) -> None:
        """確認前の仮登録を上書きする(基本設計書 8.1)。本登録済みの行は変えない。"""
        self._db.execute(
            text(
                """
                UPDATE users
                SET email = :email, password_hash = :ph, nickname = :nickname,
                    terms_version = :tv, terms_agreed_at = now(),
                    created_at = now(), updated_at = now()
                WHERE user_id = :id AND email_verified_at IS NULL AND deleted_at IS NULL
                """
            ),
            {
                "id": user_id,
                "email": email,
                "ph": password_hash,
                "nickname": nickname,
                "tv": terms_version,
            },
        )

    def mark_verified(self, user_id: UUID) -> None:
        self._db.execute(
            text(
                """
                UPDATE users SET email_verified_at = now(), updated_at = now()
                WHERE user_id = :id AND email_verified_at IS NULL AND deleted_at IS NULL
                """
            ),
            {"id": user_id},
        )

    # --- user_tokens ---

    def revoke_unused_tokens(self, user_id: UUID, purpose: str) -> None:
        """新しいリンクを出す前に、同じ用途の古いリンクを使えなくする(詳細設計書 9.7)。"""
        self._db.execute(
            text(
                """
                UPDATE user_tokens SET used_at = now()
                WHERE user_id = :id AND purpose = :p AND used_at IS NULL
                """
            ),
            {"id": user_id, "p": purpose},
        )

    def create_token(self, user_id: UUID, purpose: str, token_hash: str, minutes: int) -> None:
        self._db.execute(
            text(
                """
                INSERT INTO user_tokens (user_id, purpose, token_hash, expires_at)
                VALUES (:id, :p, :h, now() + make_interval(mins => :m))
                """
            ),
            {"id": user_id, "p": purpose, "h": token_hash, "m": minutes},
        )

    def consume_token(self, token_hash: str, purpose: str) -> UUID | None:
        """有効(期限内・未使用・用途が同じ・退会していない)なら使用済みにして user_id を返す。"""
        return self._db.execute(
            text(
                """
                UPDATE user_tokens t SET used_at = now()
                FROM users u
                WHERE t.token_hash = :h AND t.purpose = :p
                  AND t.used_at IS NULL AND t.expires_at > now()
                  AND u.user_id = t.user_id AND u.deleted_at IS NULL
                RETURNING t.user_id
                """
            ),
            {"h": token_hash, "p": purpose},
        ).scalar_one_or_none()
