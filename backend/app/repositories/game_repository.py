"""game_sessions・answers・solves の読み書き。

他人のプレイは「存在しない」と同じに扱うため、必ず user_id で絞り込む(DES-16)。
"""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


class GameRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def create_session(self, user_id: UUID, mode: str, category_id: int | None) -> dict[str, Any]:
        return dict(
            self._db.execute(
                text(
                    """
                    INSERT INTO game_sessions (user_id, mode, category_id)
                    VALUES (:u, :m, :c) RETURNING session_id, mode, started_at
                    """
                ),
                {"u": user_id, "m": mode, "c": category_id},
            )
            .mappings()
            .one()
        )

    def find_own_session(
        self, session_id: UUID, user_id: UUID, *, for_update: bool = False
    ) -> dict[str, Any] | None:
        sql = """
            SELECT g.session_id, g.mode, g.category_id, c.name AS category_name,
                   g.score, g.correct_count, g.end_reason, g.started_at
            FROM game_sessions g LEFT JOIN categories c ON c.category_id = g.category_id
            WHERE g.session_id = :s AND g.user_id = :u
        """
        if for_update:
            sql += " FOR UPDATE OF g"
        row = self._db.execute(text(sql), {"s": session_id, "u": user_id}).mappings().first()
        return dict(row) if row else None

    def answered_correctly_in_session(self, session_id: UUID, question_id: int) -> bool:
        return (
            self._db.execute(
                text(
                    """
                    SELECT 1 FROM answers
                    WHERE session_id = :s AND question_id = :q AND is_correct
                    """
                ),
                {"s": session_id, "q": question_id},
            ).first()
            is not None
        )

    def insert_answer(
        self,
        session_id: UUID,
        question_id: int,
        choice_id: int | None,
        submitted_text: str | None,
        is_correct: bool,
    ) -> int:
        # 経験者向けは時間を計らない(response_ms は NULL)
        return self._db.execute(
            text(
                """
                INSERT INTO answers (session_id, question_id, choice_id, submitted_text, is_correct)
                VALUES (:s, :q, :c, :t, :ok) RETURNING answer_id
                """
            ),
            {
                "s": session_id,
                "q": question_id,
                "c": choice_id,
                "t": submitted_text,
                "ok": is_correct,
            },
        ).scalar_one()

    def insert_solve(self, user_id: UUID, question_id: int, answer_id: int, points: int) -> bool:
        """初めての正解なら登録して True。同時に送られて先を越されたら False。"""
        inserted = self._db.execute(
            text(
                """
                INSERT INTO solves (user_id, question_id, answer_id, points_awarded)
                VALUES (:u, :q, :a, :p)
                ON CONFLICT (user_id, question_id) DO NOTHING
                RETURNING answer_id
                """
            ),
            {"u": user_id, "q": question_id, "a": answer_id, "p": points},
        ).first()
        return inserted is not None

    def add_score(self, session_id: UUID, points: int, correct: int) -> int:
        return self._db.execute(
            text(
                """
                UPDATE game_sessions
                SET score = score + :p, correct_count = correct_count + :c
                WHERE session_id = :s RETURNING score
                """
            ),
            {"s": session_id, "p": points, "c": correct},
        ).scalar_one()

    def finish_session(self, session_id: UUID, end_reason: str) -> None:
        self._db.execute(
            text(
                """
                UPDATE game_sessions SET end_reason = :r, ended_at = now()
                WHERE session_id = :s AND end_reason IS NULL
                """
            ),
            {"s": session_id, "r": end_reason},
        )

    def list_answers(self, session_id: UUID) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self._db.execute(
                text(
                    """
                    SELECT question_id, is_correct FROM answers
                    WHERE session_id = :s ORDER BY answered_at, answer_id
                    """
                ),
                {"s": session_id},
            ).mappings()
        ]

    def total_points(self, user_id: UUID) -> int:
        return self._db.execute(
            text("SELECT coalesce(sum(points_awarded), 0) FROM solves WHERE user_id = :u"),
            {"u": user_id},
        ).scalar_one()
