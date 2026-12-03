"""経験者向けの問題の読み取り(ChallengeReadRepository。詳細設計書 6.2)。

利用者に見せるのは「公開中・削除されていない・経験者向け」の問題だけ。
choices.is_correct と questions.flag_hash は、判定(SubmissionService)以外には渡さない(R-11)。
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

VISIBLE = "q.mode = 'expert' AND q.is_published AND q.deleted_at IS NULL"


@dataclass(frozen=True)
class QuestionForJudge:
    question_id: int
    category_id: int
    answer_type: str
    points: int
    explanation: str
    flag_hash: str | None
    is_case_sensitive: bool


class ChallengeReadRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def _all(self, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        return [dict(r) for r in self._db.execute(text(sql), params).mappings().all()]

    def list_categories(self, user_id: UUID | None) -> list[dict[str, Any]]:
        return self._all(
            f"""
            SELECT c.category_id, c.name,
                   count(q.question_id) AS question_count,
                   CASE WHEN CAST(:uid AS uuid) IS NULL THEN NULL
                        ELSE count(s.question_id) END AS solved_count
            FROM categories c
            LEFT JOIN questions q ON q.category_id = c.category_id AND {VISIBLE}
            LEFT JOIN solves s ON s.question_id = q.question_id AND s.user_id = :uid
            GROUP BY c.category_id
            ORDER BY c.sort_order, c.category_id
            """,
            {"uid": user_id},
        )

    def category_exists(self, category_id: int) -> bool:
        return (
            self._db.execute(
                text("SELECT 1 FROM categories WHERE category_id = :id"), {"id": category_id}
            ).first()
            is not None
        )

    def list_questions(self, category_id: int, user_id: UUID) -> list[dict[str, Any]]:
        return self._all(
            f"""
            SELECT q.question_id, q.title, q.level, q.points, q.answer_type,
                   EXISTS (SELECT 1 FROM attachments a WHERE a.question_id = q.question_id)
                       AS has_attachments,
                   (SELECT count(*) FROM hints h WHERE h.question_id = q.question_id)
                       AS hint_count,
                   EXISTS (SELECT 1 FROM solves s
                           WHERE s.question_id = q.question_id AND s.user_id = :uid) AS solved,
                   (SELECT count(*) FROM solves s WHERE s.question_id = q.question_id)
                       AS solver_count
            FROM questions q
            WHERE q.category_id = :cid AND {VISIBLE}
            ORDER BY q.level, q.question_id
            """,
            {"cid": category_id, "uid": user_id},
        )

    def find_question(self, question_id: int) -> dict[str, Any] | None:
        row = (
            self._db.execute(
                text(
                    f"""
                    SELECT q.question_id, q.category_id, q.title, q.level, q.body,
                           q.answer_type, q.points, q.is_case_sensitive, q.explanation
                    FROM questions q WHERE q.question_id = :id AND {VISIBLE}
                    """
                ),
                {"id": question_id},
            )
            .mappings()
            .first()
        )
        return dict(row) if row else None

    def find_for_judge(self, question_id: int) -> QuestionForJudge | None:
        row = (
            self._db.execute(
                text(
                    f"""
                    SELECT q.question_id, q.category_id, q.answer_type, q.points,
                           q.explanation, q.flag_hash, q.is_case_sensitive
                    FROM questions q WHERE q.question_id = :id AND {VISIBLE}
                    """
                ),
                {"id": question_id},
            )
            .mappings()
            .first()
        )
        return QuestionForJudge(**row) if row else None

    def list_choices(self, question_id: int) -> list[dict[str, Any]]:
        # is_correct は選ばない(R-11)
        return self._all(
            "SELECT choice_id, label FROM choices WHERE question_id = :id ORDER BY sort_order",
            {"id": question_id},
        )

    def choice_is_correct(self, question_id: int, choice_id: int) -> bool | None:
        """その問題の選択肢でなければ None。"""
        return self._db.execute(
            text("SELECT is_correct FROM choices WHERE question_id = :q AND choice_id = :c"),
            {"q": question_id, "c": choice_id},
        ).scalar_one_or_none()

    def list_attachments(self, question_id: int) -> list[dict[str, Any]]:
        return self._all(
            """
            SELECT attachment_id, file_name, size_bytes, sha256 FROM attachments
            WHERE question_id = :id ORDER BY attachment_id
            """,
            {"id": question_id},
        )

    def list_hints(self, question_id: int, user_id: UUID) -> list[dict[str, Any]]:
        # 見ていないヒントの本文は返さない
        return self._all(
            """
            SELECT h.hint_id, h.penalty, (v.hint_id IS NOT NULL) AS viewed,
                   CASE WHEN v.hint_id IS NOT NULL THEN h.body END AS body
            FROM hints h
            LEFT JOIN hint_views v ON v.hint_id = h.hint_id AND v.user_id = :uid
            WHERE h.question_id = :id ORDER BY h.sort_order
            """,
            {"id": question_id, "uid": user_id},
        )

    def find_hint(self, question_id: int, hint_id: int) -> dict[str, Any] | None:
        row = (
            self._db.execute(
                text(
                    """
                    SELECT hint_id, body, penalty FROM hints
                    WHERE hint_id = :h AND question_id = :q
                    """
                ),
                {"h": hint_id, "q": question_id},
            )
            .mappings()
            .first()
        )
        return dict(row) if row else None

    def record_hint_view(self, user_id: UUID, hint_id: int) -> None:
        # 2 回目以降は記録を増やさない
        self._db.execute(
            text(
                """
                INSERT INTO hint_views (user_id, hint_id) VALUES (:u, :h)
                ON CONFLICT (user_id, hint_id) DO NOTHING
                """
            ),
            {"u": user_id, "h": hint_id},
        )

    def viewed_penalties(self, user_id: UUID, question_id: int) -> list[int]:
        return list(
            self._db.execute(
                text(
                    """
                    SELECT h.penalty FROM hint_views v JOIN hints h ON h.hint_id = v.hint_id
                    WHERE v.user_id = :u AND h.question_id = :q
                    """
                ),
                {"u": user_id, "q": question_id},
            ).scalars()
        )

    def is_solved(self, user_id: UUID, question_id: int) -> bool:
        return (
            self._db.execute(
                text("SELECT 1 FROM solves WHERE user_id = :u AND question_id = :q"),
                {"u": user_id, "q": question_id},
            ).first()
            is not None
        )
