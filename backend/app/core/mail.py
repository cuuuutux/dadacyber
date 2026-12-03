"""メール送信(DES-04)。

応答の時間で登録の有無が分からないよう、送信は応答のあとに行う(詳細設計書 9.7)。
注意: Vercel Functions では応答のあとに処理が止められることがある(指摘 NEW-SEC-02)。
本番の送り方(waitUntil・キュー)は配信の構成と合わせて決める。
"""

import logging
import smtplib
from email.message import EmailMessage
from typing import Protocol

from ..config import settings

logger = logging.getLogger(__name__)


class MailSender(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpMailSender:
    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"] = settings.mail_from
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
                if settings.smtp_port == 587:
                    smtp.starttls()
                if settings.smtp_user:
                    smtp.login(settings.smtp_user, settings.smtp_password)
                smtp.send_message(msg)
        except (OSError, smtplib.SMTPException):
            # 宛先・本文(リンクの値)はログに書かない(詳細設計書 9.8)
            logger.exception("メールを送れませんでした")


class NullMailSender:
    """SMTP の設定がないとき。送らずに、送らなかったことだけを記録する。"""

    def send(self, to: str, subject: str, body: str) -> None:
        logger.info("SMTP が未設定のため、メールを送りませんでした(%s)", subject)


def get_mail_sender() -> MailSender:
    return SmtpMailSender() if settings.smtp_host else NullMailSender()
