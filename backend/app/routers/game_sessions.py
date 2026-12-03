"""ゲームの API(GAME-01・03・04・05)。経験者向けだけ。"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..core.auth import CurrentUser, has_guest_cookie, optional_user, require_user
from ..core.csrf import verify_csrf
from ..core.errors import ApiError
from ..database import get_db
from ..services.game_service import AnswerInput, GameService

router = APIRouter(prefix="/game-sessions", tags=["game"])

Db = Annotated[Session, Depends(get_db)]
Member = Annotated[CurrentUser, Depends(require_user)]


class StartIn(BaseModel):
    mode: Literal["beginner", "expert"]
    category_id: int | None = None


class StartOut(BaseModel):
    session_id: UUID
    mode: str
    started_at: datetime


class AnswerIn(BaseModel):
    question_id: int
    choice_id: int | None = None
    text: str | None = Field(default=None, max_length=200)


class BadgeOut(BaseModel):
    badge_id: int
    name: str


class AnswerOut(BaseModel):
    is_correct: bool
    points_awarded: int
    first_solve: bool
    score: int
    game_over: bool
    new_badges: list[BadgeOut]
    explanation: str | None = None


class AnswerSummary(BaseModel):
    question_id: int
    is_correct: bool


class ResultOut(BaseModel):
    session_id: UUID
    mode: str
    category_name: str | None
    score: int
    correct_count: int
    end_reason: str | None
    title: str | None
    new_badges: list[BadgeOut]
    answers: list[AnswerSummary]


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(verify_csrf)])
def start(
    body: StartIn,
    db: Db,
    user: Annotated[CurrentUser | None, Depends(optional_user)],
    is_guest: Annotated[bool, Depends(has_guest_cookie)],
) -> StartOut:
    """GAME-01"""
    if user is None:
        if is_guest and body.mode == "expert":
            raise ApiError(403, "GUEST_NOT_ALLOWED", "経験者向けは会員登録すると遊べます")
        raise ApiError(401, "UNAUTHENTICATED", "ログインしてください")
    return StartOut(**GameService(db).start(user.user_id, body.mode, body.category_id))


@router.post(
    "/{session_id}/answers",
    response_model_exclude_none=True,
    dependencies=[Depends(verify_csrf)],
)
def answer(session_id: UUID, body: AnswerIn, db: Db, user: Member) -> AnswerOut:
    """GAME-03: 正誤はサーバーで判定する(R-11)。"""
    result = GameService(db).submit(
        user.user_id, session_id, AnswerInput(body.question_id, body.choice_id, body.text)
    )
    return AnswerOut(**result)


@router.post("/{session_id}/finish", dependencies=[Depends(verify_csrf)])
def finish(session_id: UUID, db: Db, user: Member) -> ResultOut:
    """GAME-04"""
    return ResultOut(**GameService(db).finish(user.user_id, session_id))


@router.get("/{session_id}")
def result(session_id: UUID, db: Db, user: Member) -> ResultOut:
    """GAME-05: 他人のプレイは 404(IDOR 対策)。"""
    return ResultOut(**GameService(db).result(user.user_id, session_id))
