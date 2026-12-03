"""認証の API(AUTH-01〜04)。"""

from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from pydantic import BaseModel, EmailStr, Field, StringConstraints
from sqlalchemy.orm import Session

from ..config import settings
from ..core.csrf import CSRF_COOKIE, verify_csrf
from ..core.mail import MailSender, get_mail_sender
from ..core.security import PASSWORD_MAX, PASSWORD_MIN, Argon2PasswordHasher, new_token
from ..database import get_db
from ..services.auth_service import AuthService, Mail, RegisterInput

router = APIRouter(prefix="/auth", tags=["auth"])

SENT_MESSAGE = "確認メールを送りました。メールのリンクを開いて登録を完了してください"


class CsrfOut(BaseModel):
    csrf_token: str


class MessageOut(BaseModel):
    message: str


class RegisterIn(BaseModel):
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=PASSWORD_MIN, max_length=PASSWORD_MAX)
    nickname: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)]
    agree_terms: Literal[True]
    terms_version: str = Field(min_length=1, max_length=20)


class VerifyEmailIn(BaseModel):
    token: str = Field(min_length=1, max_length=128)


class ResendIn(BaseModel):
    email: EmailStr = Field(max_length=254)


def get_auth_service(db: Annotated[Session, Depends(get_db)]) -> AuthService:
    return AuthService(db, Argon2PasswordHasher())


def _send_later(tasks: BackgroundTasks, sender: MailSender, mails: list[Mail]) -> None:
    for to, subject, body in mails:
        tasks.add_task(sender.send, to, subject, body)


@router.get("/csrf")
def get_csrf(response: Response) -> CsrfOut:
    """AUTH-01: 同じ値を Cookie にも入れる(ダブルサブミット)。HttpOnly は付けない。"""
    token = new_token()
    response.set_cookie(CSRF_COOKIE, token, secure=settings.cookie_secure, samesite="lax", path="/")
    return CsrfOut(csrf_token=token)


@router.post("/register", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(verify_csrf)])
def register(
    body: RegisterIn,
    tasks: BackgroundTasks,
    service: Annotated[AuthService, Depends(get_auth_service)],
    sender: Annotated[MailSender, Depends(get_mail_sender)],
) -> MessageOut:
    """AUTH-02: 登録済みかどうかに関係なく、同じ応答を返す(ユーザー列挙対策)。"""
    mails = service.register(
        RegisterInput(
            email=body.email.strip(),
            password=body.password,
            nickname=body.nickname,
            terms_version=body.terms_version,
        )
    )
    _send_later(tasks, sender, mails)
    return MessageOut(message=SENT_MESSAGE)


@router.post("/verify-email", dependencies=[Depends(verify_csrf)])
def verify_email(
    body: VerifyEmailIn, service: Annotated[AuthService, Depends(get_auth_service)]
) -> MessageOut:
    """AUTH-03"""
    service.verify_email(body.token)
    return MessageOut(message="本登録が完了しました")


@router.post(
    "/verify-email/resend",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(verify_csrf)],
)
def resend_verification(
    body: ResendIn,
    tasks: BackgroundTasks,
    service: Annotated[AuthService, Depends(get_auth_service)],
    sender: Annotated[MailSender, Depends(get_mail_sender)],
) -> MessageOut:
    """AUTH-04: 登録の有無に関係なく同じ応答。"""
    _send_later(tasks, sender, service.resend_verification(body.email.strip()))
    return MessageOut(message=SENT_MESSAGE)
