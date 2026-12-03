"""Cookie からログイン中の利用者・管理者を調べる。

ログイン・ログアウト・期限の延長(3.6)は別の作業。ここでは、すでに発行された
セッションを読むだけにする。
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..database import get_db
from .errors import ApiError
from .security import sha256_hex

SESSION_COOKIE = "session"
ADMIN_SESSION_COOKIE = "admin_session"
GUEST_COOKIE = "guest"


@dataclass(frozen=True)
class CurrentUser:
    user_id: UUID
    nickname: str


@dataclass(frozen=True)
class CurrentAdmin:
    admin_id: int
    login_id: str


def _unauthenticated() -> ApiError:
    return ApiError(401, "UNAUTHENTICATED", "ログインしてください")


def optional_user(
    db: Annotated[Session, Depends(get_db)],
    session: Annotated[str | None, Cookie(alias=SESSION_COOKIE)] = None,
) -> CurrentUser | None:
    if not session:
        return None
    row = (
        db.execute(
            text(
                """
                SELECT u.user_id, u.nickname
                FROM user_sessions s JOIN users u ON u.user_id = s.user_id
                WHERE s.session_token_hash = :h
                  AND s.revoked_at IS NULL AND s.expires_at > now()
                  AND u.deleted_at IS NULL AND NOT u.is_suspended
                  AND u.email_verified_at IS NOT NULL
                """
            ),
            {"h": sha256_hex(session)},
        )
        .mappings()
        .first()
    )
    return CurrentUser(row["user_id"], row["nickname"]) if row else None


def require_user(user: Annotated[CurrentUser | None, Depends(optional_user)]) -> CurrentUser:
    if user is None:
        raise _unauthenticated()
    return user


def require_admin(
    db: Annotated[Session, Depends(get_db)],
    admin_session: Annotated[str | None, Cookie(alias=ADMIN_SESSION_COOKIE)] = None,
) -> CurrentAdmin:
    if not admin_session:
        raise _unauthenticated()
    row = (
        db.execute(
            text(
                """
                SELECT a.admin_id, a.login_id
                FROM admin_sessions s JOIN admins a ON a.admin_id = s.admin_id
                WHERE s.session_token_hash = :h
                  AND s.revoked_at IS NULL AND s.expires_at > now()
                  AND a.is_active
                """
            ),
            {"h": sha256_hex(admin_session)},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise _unauthenticated()
    return CurrentAdmin(row["admin_id"], row["login_id"])


def has_guest_cookie(guest: Annotated[str | None, Cookie(alias=GUEST_COOKIE)] = None) -> bool:
    return bool(guest)
