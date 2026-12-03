"""称号(titles)とバッジ(badges・user_badges)。"""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..domain.policies import Title


class RewardRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def active_titles(self, mode: str) -> list[Title]:
        # 無効にした称号は使わない(指摘 NEW-SEC-07)
        rows = self._db.execute(
            text("SELECT name, min_score FROM titles WHERE mode = :m AND is_active"),
            {"m": mode},
        ).mappings()
        return [Title(r["name"], r["min_score"]) for r in rows]

    def unearned_badges(self, user_id: UUID) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self._db.execute(
                text(
                    """
                    SELECT b.badge_id, b.name, b.condition_type, b.condition_value
                    FROM badges b
                    WHERE NOT EXISTS (SELECT 1 FROM user_badges ub
                                      WHERE ub.badge_id = b.badge_id AND ub.user_id = :u)
                    ORDER BY b.badge_id
                    """
                ),
                {"u": user_id},
            ).mappings()
        ]

    def user_stats(self, user_id: UUID) -> dict[str, int]:
        return dict(
            self._db.execute(
                text(
                    """
                    SELECT
                      (SELECT coalesce(sum(points_awarded), 0) FROM solves WHERE user_id = :u)
                          AS total_points,
                      (SELECT count(*) FROM solves WHERE user_id = :u) AS solved_count,
                      (SELECT count(*) FROM game_sessions
                       WHERE user_id = :u AND end_reason IS NOT NULL) AS play_count
                    """
                ),
                {"u": user_id},
            )
            .mappings()
            .one()
        )

    def cleared_categories(self, user_id: UUID) -> set[int]:
        """公開中の経験者向けの問題を、すべて解いた分野。"""
        rows = self._db.execute(
            text(
                """
                SELECT q.category_id
                FROM questions q
                LEFT JOIN solves s ON s.question_id = q.question_id AND s.user_id = :u
                WHERE q.mode = 'expert' AND q.is_published AND q.deleted_at IS NULL
                GROUP BY q.category_id
                HAVING count(*) = count(s.question_id)
                """
            ),
            {"u": user_id},
        ).scalars()
        return set(rows)

    def award(self, user_id: UUID, badge_id: int, session_id: UUID | None) -> bool:
        return (
            self._db.execute(
                text(
                    """
                    INSERT INTO user_badges (user_id, badge_id, session_id)
                    VALUES (:u, :b, :s) ON CONFLICT (user_id, badge_id) DO NOTHING
                    RETURNING badge_id
                    """
                ),
                {"u": user_id, "b": badge_id, "s": session_id},
            ).first()
            is not None
        )

    def badges_of_session(self, session_id: UUID) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self._db.execute(
                text(
                    """
                    SELECT b.badge_id, b.name FROM user_badges ub
                    JOIN badges b ON b.badge_id = ub.badge_id
                    WHERE ub.session_id = :s ORDER BY ub.earned_at, b.badge_id
                    """
                ),
                {"s": session_id},
            ).mappings()
        ]
