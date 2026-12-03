"""ランキングの API(RANK-01・02)。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.auth import CurrentUser, require_user
from ..database import get_db
from ..services.ranking_service import RankingService

router = APIRouter(prefix="/ranking", tags=["ranking"])


class RankingItem(BaseModel):
    rank: int
    nickname: str
    total_points: int
    solved_count: int
    title: str | None


class RankingPage(BaseModel):
    items: list[RankingItem]
    total: int
    page: int
    per_page: int


class MyRank(BaseModel):
    rank: int | None
    total_points: int
    title: str | None


@router.get("")
def ranking(
    db: Annotated[Session, Depends(get_db)],
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 20,
) -> RankingPage:
    """RANK-01"""
    return RankingPage(**RankingService(db).get_ranking(page, per_page))


@router.get("/me")
def my_rank(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[CurrentUser, Depends(require_user)],
) -> MyRank:
    """RANK-02: 1 問も解いていなければ rank は null。"""
    return MyRank(**RankingService(db).get_my_rank(user.user_id))
