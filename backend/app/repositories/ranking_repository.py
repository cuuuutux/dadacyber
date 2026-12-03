"""ランキングの読み取り(RankingReadRepository)。合計得点は solves から計算する。"""

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

_TOTALS = """
    WITH totals AS (
        SELECT user_id, sum(points_awarded)::int AS total_points, count(*)::int AS solved_count
        FROM solves GROUP BY user_id
    )
"""
# 無効にした称号は使わない(指摘 NEW-SEC-07)
_TITLE = """
    (SELECT t.name FROM titles t
     WHERE t.mode = 'expert' AND t.is_active AND t.min_score <= tot.total_points
     ORDER BY t.min_score DESC LIMIT 1)
"""


class RankingReadRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def count(self) -> int:
        return self._db.execute(text("SELECT count(DISTINCT user_id) FROM solves")).scalar_one()

    def page(self, limit: int, offset: int) -> list[dict[str, Any]]:
        # user_id・メールアドレスは返さない(R-05)。同点は同じ順位
        sql = (
            _TOTALS
            + f"""
            SELECT rank() OVER (ORDER BY tot.total_points DESC)::int AS rank,
                   u.nickname, tot.total_points, tot.solved_count, {_TITLE} AS title
            FROM totals tot JOIN users u ON u.user_id = tot.user_id
            ORDER BY tot.total_points DESC, tot.solved_count DESC, u.user_id
            LIMIT :limit OFFSET :offset
            """
        )
        return [
            dict(r)
            for r in self._db.execute(text(sql), {"limit": limit, "offset": offset}).mappings()
        ]

    def me(self, user_id: UUID) -> dict[str, Any]:
        sql = (
            _TOTALS
            + f"""
            , me AS (
                SELECT coalesce((SELECT total_points FROM totals WHERE user_id = :u), 0)
                    AS total_points,
                       EXISTS (SELECT 1 FROM totals WHERE user_id = :u) AS has_solves
            )
            SELECT CASE WHEN tot.has_solves THEN
                       1 + (SELECT count(*) FROM totals t2 WHERE t2.total_points > tot.total_points)
                   END::int AS rank,
                   tot.total_points, {_TITLE} AS title
            FROM me tot
            """
        )
        return dict(self._db.execute(text(sql), {"u": user_id}).mappings().one())
