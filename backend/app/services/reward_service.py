"""称号(TitlePolicy)とバッジの付与(BadgeService)。3.16 レベルアップの判定。"""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from ..domain.policies import TitlePolicy, UserStats, badge_condition_met
from ..repositories.reward_repository import RewardRepository


class TitleService:
    def __init__(self, db: Session) -> None:
        self._repo = RewardRepository(db)

    def title_for(self, mode: str, score: int) -> str | None:
        return TitlePolicy.title_for(score, self._repo.active_titles(mode))


class BadgeService:
    def __init__(self, db: Session) -> None:
        self._repo = RewardRepository(db)

    def award(self, user_id: UUID, session_id: UUID | None) -> list[dict[str, Any]]:
        """条件を満たした、まだ持っていないバッジを付ける。新しく付けたものを返す。"""
        candidates = self._repo.unearned_badges(user_id)
        if not candidates:
            return []
        raw = self._repo.user_stats(user_id)
        stats = UserStats(
            total_points=raw["total_points"],
            solved_count=raw["solved_count"],
            play_count=raw["play_count"],
            cleared_categories=frozenset(self._repo.cleared_categories(user_id)),
        )
        new_badges = []
        for b in candidates:
            if badge_condition_met(
                b["condition_type"], b["condition_value"], stats
            ) and self._repo.award(user_id, b["badge_id"], session_id):
                new_badges.append({"badge_id": b["badge_id"], "name": b["name"]})
        return new_badges
