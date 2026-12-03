"""パスワード・リンクの値・フラグのハッシュ(詳細設計書 9.1・9.7)。"""

import hashlib
import hmac
import secrets
from typing import Protocol

from argon2 import PasswordHasher as _Argon2
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

PASSWORD_MIN = 8
PASSWORD_MAX = 128  # 上限がないと Argon2id で負荷をかけられる(基本設計書 11.4)


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def matches(self, password: str, password_hash: str) -> bool: ...


class Argon2PasswordHasher:
    """Argon2id。メモリ 19 MiB・反復 2・並列 1(OWASP の最低ライン)。"""

    def __init__(self) -> None:
        self._hasher = _Argon2(time_cost=2, memory_cost=19 * 1024, parallelism=1)

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def matches(self, password: str, password_hash: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False


def new_token() -> str:
    """セッション ID・メールのリンクの値(乱数 32 バイト)。"""
    return secrets.token_urlsafe(32)


def sha256_hex(value: str) -> str:
    """DB には値そのものではなく、この SHA-256 を保存する。"""
    return hashlib.sha256(value.encode()).hexdigest()


def normalize_flag(flag: str, is_case_sensitive: bool) -> str:
    """前後の空白を除き、大文字小文字を区別しない問題は小文字にそろえる(GAME-03)。"""
    flag = flag.strip()
    return flag if is_case_sensitive else flag.lower()


def flag_hash(flag: str, is_case_sensitive: bool, pepper: bytes) -> str:
    """文字入力の正解の HMAC-SHA256(ペッパー付き)。登録(ADM-04)と判定(GAME-03)で同じ関数を使う。"""
    normalized = normalize_flag(flag, is_case_sensitive)
    return hmac.new(pepper, normalized.encode(), hashlib.sha256).hexdigest()


def equals(a: str, b: str) -> bool:
    """処理時間が変わらない比較。"""
    return hmac.compare_digest(a.encode(), b.encode())
