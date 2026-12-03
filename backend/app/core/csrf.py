"""CSRF トークン(ダブルサブミット方式。詳細設計書 AUTH-01・9.2)。"""

from typing import Annotated

from fastapi import Cookie, Header

from .errors import ApiError
from .security import equals

CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"


def verify_csrf(
    csrf_cookie: Annotated[str | None, Cookie(alias=CSRF_COOKIE)] = None,
    csrf_header: Annotated[str | None, Header(alias=CSRF_HEADER)] = None,
) -> None:
    """GET 以外の API で使う。ヘッダーと Cookie が同じ値かを確かめる。"""
    if not csrf_cookie or not csrf_header or not equals(csrf_cookie, csrf_header):
        raise ApiError(403, "CSRF_FAILED", "画面を開き直してから、もう一度送ってください")
