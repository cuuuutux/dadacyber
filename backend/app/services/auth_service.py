"""会員登録とメール確認(AUTH-02〜04。基本設計書 8.1・詳細設計書 9.7)。

ログイン・ログアウト・パスワード再設定は 3.6 で追加する。
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..core.errors import ApiError
from ..core.security import PasswordHasher, new_token, sha256_hex
from ..repositories.user_repository import VERIFY_EMAIL, UserRepository

TOKEN_MINUTES = 30  # リンクの有効期限(詳細設計書 9.7)
PENDING_OVERWRITE_AFTER = timedelta(hours=24)  # 確認前の仮登録を上書きできるまでの時間

# 応答のあとに送るメール(to, subject, body)。ルーターが BackgroundTasks に渡す
Mail = tuple[str, str, str]


@dataclass(frozen=True)
class RegisterInput:
    email: str
    password: str
    nickname: str
    terms_version: str


class AuthService:
    def __init__(
        self,
        db: Session,
        hasher: PasswordHasher,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._db = db
        self._users = UserRepository(db)
        self._hasher = hasher
        self._now = now

    def register(self, data: RegisterInput) -> list[Mail]:
        """どの場合も同じ応答(202)にする。送るメールの一覧を返す。"""
        if data.terms_version != settings.terms_version:
            raise ApiError(
                422,
                "VALIDATION_ERROR",
                "利用規約が新しくなっています。画面を開き直してください",
                [{"field": "terms_version", "reason": "outdated"}],
            )
        # 登録済みかどうかで応答時間が変わらないよう、先に必ずハッシュを計算する
        password_hash = self._hasher.hash(data.password)

        existing = self._users.find_active_by_email(data.email, for_update=True)
        if existing is None:
            try:
                with self._db.begin_nested():
                    user_id = self._users.create_pending(
                        data.email, password_hash, data.nickname, data.terms_version
                    )
            except IntegrityError:
                # 同時に同じメールアドレスで登録された。先の登録を優先し、何も送らない
                self._db.commit()
                return []
            mails = [self._issue_verify_mail(user_id, data.email)]
        elif existing.email_verified_at is not None:
            mails = [_already_registered_mail(existing.email)]
        elif self._now() - existing.created_at < PENDING_OVERWRITE_AFTER:
            # 24 時間以内の仮登録は上書きせず、確認メールだけを出し直す。
            # すぐに上書きすると、他人が先にパスワードを差し替えられる(指摘 NEW-SEC-01)
            mails = [self._issue_verify_mail(existing.user_id, existing.email)]
        else:
            self._users.overwrite_pending(
                existing.user_id, data.email, password_hash, data.nickname, data.terms_version
            )
            mails = [self._issue_verify_mail(existing.user_id, data.email)]
        self._db.commit()
        return mails

    def verify_email(self, token: str) -> None:
        user_id = self._users.consume_token(sha256_hex(token), VERIFY_EMAIL)
        if user_id is None:
            # 存在しない・期限切れ・使用済みを区別しない
            raise ApiError(400, "TOKEN_INVALID", "リンクが正しくないか、期限が切れています")
        self._users.mark_verified(user_id)
        self._db.commit()

    def resend_verification(self, email: str) -> list[Mail]:
        existing = self._users.find_active_by_email(email, for_update=True)
        if existing is None or existing.email_verified_at is not None:
            self._db.commit()
            return []
        mails = [self._issue_verify_mail(existing.user_id, existing.email)]
        self._db.commit()
        return mails

    def _issue_verify_mail(self, user_id: UUID, email: str) -> Mail:
        self._users.revoke_unused_tokens(user_id, VERIFY_EMAIL)
        token = new_token()
        self._users.create_token(user_id, VERIFY_EMAIL, sha256_hex(token), TOKEN_MINUTES)
        requested = self._now().astimezone().strftime("%Y-%m-%d %H:%M")
        link = f"{settings.app_base_url}/verify-email?token={token}"
        body = (
            "ダダサイバー攻撃への登録ありがとうございます。\n"
            f"次のリンクを {TOKEN_MINUTES} 分以内に開くと、登録が完了します。\n\n"
            f"{link}\n\n"
            f"このメールは {requested} の登録の申し込みで送りました。\n"
            "心当たりがない場合や、自分で申し込んだ時刻と違う場合は、リンクを開かずに"
            "このメールを捨ててください。\n"
        )
        return (email, "【ダダサイバー攻撃】メールアドレスの確認", body)


def _already_registered_mail(email: str) -> Mail:
    body = (
        "このメールアドレスは、すでにダダサイバー攻撃に登録されています。\n"
        "パスワードを忘れた場合は、ログイン画面の「パスワードを忘れた」から再設定してください。\n"
        "心当たりがない場合は、このメールを捨ててください。\n"
    )
    return (email, "【ダダサイバー攻撃】すでに登録されています", body)
