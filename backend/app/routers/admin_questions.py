"""管理者の問題の API(ADM-03・04・05・08)。管理者のログイン(ADM-01)は 3.6 で追加する。"""

import ipaddress
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from ..core.auth import CurrentAdmin, require_admin
from ..core.csrf import verify_csrf
from ..database import get_db
from ..services.admin_challenge_service import (
    AdminChallengeService,
    ChoiceInput,
    HintInput,
    QuestionInput,
)

router = APIRouter(prefix="/admin/questions", tags=["admin"])

Db = Annotated[Session, Depends(get_db)]
Admin = Annotated[CurrentAdmin, Depends(require_admin)]
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ChoiceIn(BaseModel):
    label: NonEmpty
    is_correct: bool


class HintIn(BaseModel):
    body: NonEmpty
    penalty: int = Field(default=10, ge=0, le=30)


class QuestionIn(BaseModel):
    mode: Literal["beginner", "expert"]
    category_id: int | None = None
    term_id: int | None = None
    format: str | None = None
    answer_type: Literal["choice", "text"]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    level: int | None = Field(default=None, ge=1, le=5)
    body: NonEmpty
    explanation: NonEmpty
    points: int = Field(ge=0, le=32767)
    flag: str | None = Field(default=None, max_length=200)
    is_case_sensitive: bool = True
    choices: list[ChoiceIn] = Field(default_factory=list, max_length=4)
    hints: list[HintIn] = Field(default_factory=list, max_length=3)


class CreatedOut(BaseModel):
    question_id: int


class AdminQuestionItem(BaseModel):
    question_id: int
    mode: str
    category_name: str | None
    term_word: str | None
    title: str | None
    level: int | None
    body_preview: str
    points: int
    is_published: bool
    deleted_at: datetime | None
    previous_question_id: int | None


class AdminQuestionPage(BaseModel):
    items: list[AdminQuestionItem]
    total: int
    page: int
    per_page: int


class AdminChoice(BaseModel):
    choice_id: int
    label: str
    is_correct: bool
    sort_order: int


class AdminHint(BaseModel):
    hint_id: int
    body: str
    penalty: int
    sort_order: int


class AdminAttachment(BaseModel):
    attachment_id: int
    file_name: str
    size_bytes: int
    sha256: str


class QuestionStats(BaseModel):
    attempts: int
    correct_rate: float | None


class AdminQuestionDetail(BaseModel):
    """flag はハッシュも含めて返さない。"""

    question_id: int
    mode: str
    category_id: int | None
    term_id: int | None
    format: str | None
    answer_type: str
    title: str | None
    level: int | None
    body: str
    explanation: str
    points: int
    is_case_sensitive: bool
    is_published: bool
    previous_question_id: int | None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None
    choices: list[AdminChoice]
    hints: list[AdminHint]
    attachments: list[AdminAttachment]
    stats: QuestionStats


class PublicationIn(BaseModel):
    is_published: bool


class PublicationOut(BaseModel):
    question_id: int
    is_published: bool


def _ip(request: Request) -> str | None:
    # 接続元の取り方は配信の構成で決める(指摘 NEW-SEC-05)。IP の形でなければ記録しない
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


@router.get("")
def list_questions(
    db: Db,
    _: Admin,
    mode: Literal["beginner", "expert"] | None = None,
    category_id: int | None = None,
    published: bool | None = None,
    include_deleted: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AdminQuestionPage:
    """ADM-03"""
    return AdminQuestionPage(
        **AdminChallengeService(db).list(
            mode=mode,
            category_id=category_id,
            published=published,
            include_deleted=include_deleted,
            page=page,
            per_page=per_page,
        )
    )


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(verify_csrf)])
def create_question(body: QuestionIn, request: Request, db: Db, admin: Admin) -> CreatedOut:
    """ADM-04: 最初は非公開。"""
    data = QuestionInput(
        **body.model_dump(exclude={"choices", "hints"}),
        choices=[ChoiceInput(c.label, c.is_correct) for c in body.choices],
        hints=[HintInput(h.body, h.penalty) for h in body.hints],
    )
    question_id = AdminChallengeService(db).create(data, admin.admin_id, _ip(request))
    return CreatedOut(question_id=question_id)


@router.get("/{question_id}")
def question_detail(question_id: int, db: Db, _: Admin) -> AdminQuestionDetail:
    """ADM-05"""
    return AdminQuestionDetail(**AdminChallengeService(db).detail(question_id))


@router.put("/{question_id}/publication", dependencies=[Depends(verify_csrf)])
def set_publication(
    question_id: int, body: PublicationIn, request: Request, db: Db, admin: Admin
) -> PublicationOut:
    """ADM-08"""
    return PublicationOut(
        **AdminChallengeService(db).set_publication(
            question_id, body.is_published, admin.admin_id, _ip(request)
        )
    )
