"""問題の一覧・詳細(ChallengeService)とヒントの開示(HintService)。Q-01〜04。"""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from ..core.errors import not_found
from ..repositories.challenge_repository import ChallengeReadRepository


class ChallengeService:
    def __init__(self, db: Session) -> None:
        self._repo = ChallengeReadRepository(db)

    def list_categories(self, user_id: UUID | None) -> list[dict[str, Any]]:
        return self._repo.list_categories(user_id)

    def list_questions(self, category_id: int, user_id: UUID) -> list[dict[str, Any]]:
        if not self._repo.category_exists(category_id):
            raise not_found()
        return self._repo.list_questions(category_id, user_id)

    def detail(self, question_id: int, user_id: UUID) -> dict[str, Any]:
        """開いてもサーバーの状態は変えない(版 2.1 / ERR-05)。"""
        q = self._repo.find_question(question_id)
        if q is None:
            raise not_found()
        solved = self._repo.is_solved(user_id, question_id)
        is_text = q["answer_type"] == "text"
        return {
            "question_id": q["question_id"],
            "category_id": q["category_id"],
            "title": q["title"],
            "level": q["level"],
            "body": q["body"],
            "answer_type": q["answer_type"],
            "points": q["points"],
            # 選択式では使わないので null(文字入力のときだけ画面に出す)
            "is_case_sensitive": q["is_case_sensitive"] if is_text else None,
            "choices": [] if is_text else self._repo.list_choices(question_id),
            "attachments": self._repo.list_attachments(question_id),
            "hints": self._repo.list_hints(question_id, user_id),
            "solved": solved,
            # 解説は解いた後だけ
            "explanation": q["explanation"] if solved else None,
        }


class HintService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = ChallengeReadRepository(db)

    def unlock(self, question_id: int, hint_id: int, user_id: UUID) -> dict[str, Any]:
        """何度呼んでも同じ結果。減点は初回正解のときに、それまでに見たヒントで計算する。"""
        if self._repo.find_question(question_id) is None:
            raise not_found()
        hint = self._repo.find_hint(question_id, hint_id)
        if hint is None:
            raise not_found()
        self._repo.record_hint_view(user_id, hint_id)
        self._db.commit()
        return hint
