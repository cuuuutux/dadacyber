"""問題の API(Q-01〜04)。Q-05(配布ファイル)は保存先が決まってから作る(指摘 NEW-ERR-01)。"""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.auth import CurrentUser, optional_user, require_user
from ..core.csrf import verify_csrf
from ..database import get_db
from ..services.challenge_service import ChallengeService, HintService

router = APIRouter(tags=["questions"])


class CategoryItem(BaseModel):
    category_id: int
    name: str
    question_count: int
    solved_count: int | None


class CategoryList(BaseModel):
    items: list[CategoryItem]


class QuestionItem(BaseModel):
    question_id: int
    title: str | None
    level: int | None
    points: int
    answer_type: str
    has_attachments: bool
    hint_count: int
    solved: bool
    solver_count: int


class QuestionList(BaseModel):
    items: list[QuestionItem]


class ChoiceOut(BaseModel):
    choice_id: int
    label: str


class AttachmentOut(BaseModel):
    attachment_id: int
    file_name: str
    size_bytes: int
    sha256: str


class HintOut(BaseModel):
    hint_id: int
    penalty: int
    viewed: bool
    body: str | None


class QuestionDetail(BaseModel):
    question_id: int
    category_id: int
    title: str | None
    level: int | None
    body: str
    answer_type: str
    points: int
    is_case_sensitive: bool | None
    choices: list[ChoiceOut]
    attachments: list[AttachmentOut]
    hints: list[HintOut]
    solved: bool
    explanation: str | None


class HintView(BaseModel):
    hint_id: int
    body: str
    penalty: int


Db = Annotated[Session, Depends(get_db)]
Member = Annotated[CurrentUser, Depends(require_user)]


@router.get("/categories")
def list_categories(
    db: Db, user: Annotated[CurrentUser | None, Depends(optional_user)]
) -> CategoryList:
    """Q-01: ログインしていなければ solved_count は null。"""
    items = ChallengeService(db).list_categories(user.user_id if user else None)
    return CategoryList(items=[CategoryItem(**i) for i in items])


@router.get("/categories/{category_id}/questions")
def list_questions(category_id: int, db: Db, user: Member) -> QuestionList:
    """Q-02"""
    items = ChallengeService(db).list_questions(category_id, user.user_id)
    return QuestionList(items=[QuestionItem(**i) for i in items])


@router.get("/questions/{question_id}")
def question_detail(question_id: int, db: Db, user: Member) -> QuestionDetail:
    """Q-03: 正解(is_correct・flag_hash)は含めない。"""
    return QuestionDetail(**ChallengeService(db).detail(question_id, user.user_id))


@router.post("/questions/{question_id}/hints/{hint_id}/view", dependencies=[Depends(verify_csrf)])
def view_hint(question_id: int, hint_id: int, db: Db, user: Member) -> HintView:
    """Q-04"""
    return HintView(**HintService(db).unlock(question_id, hint_id, user.user_id))
