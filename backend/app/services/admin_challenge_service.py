"""問題の登録・公開(AdminChallengeService)。ADM-03・04・05・08。

作り直し(ADM-07)・軽い修正(ADM-06)・削除(ADM-09)・配布ファイル(ADM-10・11)は後で追加する。
"""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from ..config import settings
from ..core.errors import ApiError, not_found
from ..core.security import flag_hash
from ..domain.policies import MAX_HINT_PENALTY
from ..repositories.admin_challenge_repository import ChallengeWriteRepository

BEGINNER_FORMATS = ("word_to_meaning", "meaning_to_word", "example_to_word", "true_false")
MAX_HINTS = 3


@dataclass(frozen=True)
class ChoiceInput:
    label: str
    is_correct: bool


@dataclass(frozen=True)
class HintInput:
    body: str
    penalty: int = 10


@dataclass(frozen=True)
class QuestionInput:
    mode: str
    answer_type: str
    title: str
    body: str
    explanation: str
    points: int
    category_id: int | None = None
    term_id: int | None = None
    format: str | None = None
    level: int | None = None
    flag: str | None = None
    is_case_sensitive: bool = True
    choices: list[ChoiceInput] = field(default_factory=list)
    hints: list[HintInput] = field(default_factory=list)


def validate_question(q: QuestionInput) -> list[dict[str, str]]:
    """モードと項目の組み合わせ・選択肢の数・正解の数を確かめる。問題があれば理由の一覧を返す。"""
    errors: list[dict[str, str]] = []

    def err(f: str, reason: str) -> None:
        errors.append({"field": f, "reason": reason})

    if q.mode == "beginner":
        if q.category_id is not None:
            err("category_id", "beginner では送らない")
        if q.term_id is None:
            err("term_id", "beginner では必須")
        if q.format not in BEGINNER_FORMATS:
            err("format", f"beginner では {', '.join(BEGINNER_FORMATS)} のどれか")
        if q.answer_type != "choice":
            err("answer_type", "beginner は choice のみ")
        if q.hints:
            err("hints", "ヒントは expert のみ")
    else:
        if q.category_id is None:
            err("category_id", "expert では必須")
        if q.term_id is not None or q.format is not None:
            err("term_id", "expert では term_id・format を送らない")
        if q.level is None:
            err("level", "expert では必須(1〜5)")

    if q.answer_type == "text":
        if not q.flag or not q.flag.strip():
            err("flag", "text では必須")
        if q.choices:
            err("choices", "text では送らない")
    else:
        if q.flag is not None:
            err("flag", "choice では送らない")
        if not 2 <= len(q.choices) <= 4:
            err("choices", "選択肢は 2〜4 個")
        if sum(c.is_correct for c in q.choices) != 1:
            err("choices", "正解はちょうど 1 個")

    if len(q.hints) > MAX_HINTS:
        err("hints", f"ヒントは {MAX_HINTS} 個まで")
    if sum(h.penalty for h in q.hints) > MAX_HINT_PENALTY:
        err("hints", f"減点の合計は {MAX_HINT_PENALTY} 点まで")
    return errors


class AdminChallengeService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._repo = ChallengeWriteRepository(db)

    # --- ADM-03 ---

    def list(
        self,
        *,
        mode: str | None,
        category_id: int | None,
        published: bool | None,
        include_deleted: bool,
        page: int,
        per_page: int,
    ) -> dict[str, Any]:
        conditions = ["TRUE"]
        params: dict[str, Any] = {}
        if mode is not None:
            conditions.append("q.mode = :mode")
            params["mode"] = mode
        if category_id is not None:
            conditions.append("q.category_id = :category_id")
            params["category_id"] = category_id
        if published is not None:
            conditions.append("q.is_published = :published")
            params["published"] = published
        if not include_deleted:
            conditions.append("q.deleted_at IS NULL")
        where = " AND ".join(conditions)
        return {
            "items": self._repo.page(
                where, {**params, "limit": per_page, "offset": (page - 1) * per_page}
            ),
            "total": self._repo.count(where, params),
            "page": page,
            "per_page": per_page,
        }

    # --- ADM-04 ---

    def create(self, q: QuestionInput, admin_id: int, ip: str | None) -> int:
        errors = validate_question(q)
        if q.category_id is not None and not self._repo.category_exists(q.category_id):
            errors.append({"field": "category_id", "reason": "存在しない分野"})
        if q.term_id is not None and not self._repo.term_exists(q.term_id):
            errors.append({"field": "term_id", "reason": "存在しない用語"})
        if errors:
            raise ApiError(422, "VALIDATION_ERROR", "入力が正しくありません", errors)

        # flag は受け取ったらすぐハッシュにし、平文はどこにも書かない
        hashed = (
            flag_hash(q.flag, q.is_case_sensitive, settings.flag_pepper_bytes)
            if q.answer_type == "text" and q.flag
            else None
        )
        # 問題・選択肢・ヒントは 1 つのトランザクションで登録する
        question_id = self._repo.insert_question(
            {
                "mode": q.mode,
                "category_id": q.category_id,
                "term_id": q.term_id,
                "format": q.format,
                "answer_type": q.answer_type,
                "title": q.title,
                "level": q.level,
                "body": q.body,
                "explanation": q.explanation,
                "points": q.points,
                "flag_hash": hashed,
                "is_case_sensitive": q.is_case_sensitive,
                "created_by": admin_id,
            }
        )
        # 表示順は送られた配列の順にする
        for i, c in enumerate(q.choices, start=1):
            self._repo.insert_choice(question_id, c.label, c.is_correct, i)
        for i, h in enumerate(q.hints, start=1):
            self._repo.insert_hint(question_id, h.body, h.penalty, i)
        self._repo.audit(
            admin_id,
            "question.create",
            question_id,
            {"mode": q.mode, "title": q.title, "points": q.points},
            ip,
        )
        self._db.commit()
        return question_id

    # --- ADM-05 ---

    def detail(self, question_id: int) -> dict[str, Any]:
        q = self._repo.find(question_id)
        if q is None:
            raise not_found()
        return {
            **q,
            "choices": self._repo.choices(question_id),
            "hints": self._repo.hints(question_id),
            "attachments": self._repo.attachments(question_id),
            "stats": self._repo.stats(question_id),
        }

    # --- ADM-08 ---

    def set_publication(
        self, question_id: int, is_published: bool, admin_id: int, ip: str | None
    ) -> dict[str, Any]:
        q = self._repo.find(question_id, for_update=True)
        if q is None or q["deleted_at"] is not None:
            raise not_found()
        if is_published:
            missing = self._missing_for_publish(q)
            if missing:
                raise ApiError(
                    409,
                    "INCOMPLETE_QUESTION",
                    "公開に必要なものがそろっていません",
                    [{"field": f, "reason": r} for f, r in missing],
                )
        if q["is_published"] != is_published:
            self._repo.set_published(question_id, is_published)
            self._repo.audit(
                admin_id,
                "question.publish" if is_published else "question.unpublish",
                question_id,
                {"is_published": {"before": q["is_published"], "after": is_published}},
                ip,
            )
        self._db.commit()
        return {"question_id": question_id, "is_published": is_published}

    def _missing_for_publish(self, q: dict[str, Any]) -> list[tuple[str, str]]:
        missing: list[tuple[str, str]] = []
        if q["title"] is None:
            missing.append(("title", "題名がない"))
        if q["answer_type"] == "choice":
            choices = self._repo.choices(q["question_id"])
            if len(choices) < 2:
                missing.append(("choices", "選択肢が 2 個より少ない"))
            if sum(c["is_correct"] for c in choices) != 1:
                missing.append(("choices", "正解がちょうど 1 個ではない"))
        elif not q["has_flag"]:
            missing.append(("flag", "正解が登録されていない"))
        # 入門者向けは、もとの用語が公開中であること(指摘 NEW-CON-03)
        if q["mode"] == "beginner" and not self._repo.term_is_published(q["term_id"]):
            missing.append(("term_id", "用語が公開されていない"))
        return missing
