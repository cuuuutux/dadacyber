"""ランキング(RankingService。読み取り専用)。RANK-01・02。"""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from ..repositories.ranking_repository import RankingReadRepository


class RankingService:
    def __init__(self, db: Session) -> None:
        self._repo = RankingReadRepository(db)

    def get_ranking(self, page: int, per_page: int) -> dict[str, Any]:
        return {
            "items": self._repo.page(per_page, (page - 1) * per_page),
            "total": self._repo.count(),
            "page": page,
            "per_page": per_page,
        }

    def get_my_rank(self, user_id: UUID) -> dict[str, Any]:
        return self._repo.me(user_id)
