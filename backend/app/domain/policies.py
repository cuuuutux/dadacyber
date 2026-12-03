"""正誤判定・得点・称号のルール(クラス設計書の FlagVerifier・ScoringPolicy・TitlePolicy)。

DB を使わない純粋な関数にして、単体テストで確かめる(詳細設計書 10.1)。
"""

from collections.abc import Iterable
from dataclasses import dataclass

from ..core.security import equals, flag_hash

MAX_HINT_PENALTY = 30  # ヒントの減点は合計 -30 点まで(DES-11)


@dataclass(frozen=True)
class ChoiceAnswer:
    choice_id: int


@dataclass(frozen=True)
class TextAnswer:
    text: str


class FlagVerifier:
    """選択式は選んだ選択肢の正誤、文字入力は正解のハッシュと比べる。"""

    def __init__(self, pepper: bytes) -> None:
        self._pepper = pepper

    def verify_choice(self, selected_is_correct: bool) -> bool:
        return selected_is_correct

    def verify_text(self, text: str, expected_hash: str, is_case_sensitive: bool) -> bool:
        return equals(flag_hash(text, is_case_sensitive, self._pepper), expected_hash)


class ScoringPolicy:
    """経験者向けの得点: 初回正解のときだけ、配点 - ヒントの減点(0 未満にしない。DES-11)。"""

    @staticmethod
    def calculate(points: int, viewed_penalties: Iterable[int], first_solve: bool) -> int:
        if not first_solve:
            return 0
        penalty = min(sum(viewed_penalties), MAX_HINT_PENALTY)
        return max(points - penalty, 0)


@dataclass(frozen=True)
class Title:
    name: str
    min_score: int


class TitlePolicy:
    """得点から称号を決める。無効な称号は呼ぶ側で除いておく(指摘 NEW-SEC-07)。"""

    @staticmethod
    def title_for(score: int, titles: Iterable[Title]) -> str | None:
        best: Title | None = None
        for t in titles:
            if t.min_score <= score and (best is None or t.min_score > best.min_score):
                best = t
        return best.name if best else None


@dataclass(frozen=True)
class UserStats:
    total_points: int
    solved_count: int
    play_count: int
    cleared_categories: frozenset[int]


def badge_condition_met(condition_type: str, condition_value: int | None, stats: UserStats) -> bool:
    """バッジの条件(badges.condition_type)。

    - total_points: 合計得点が condition_value 以上
    - solved_count: 解いた問題数が condition_value 以上
    - play_count: 終えたプレイの回数が condition_value 以上
    - category_clear: condition_value の分野の公開中の問題をすべて解いた
    - streak: 数え方が決まっていない(指摘 NEW-ERR-08)ので、まだ付けない
    """
    value = condition_value or 0
    if condition_type == "total_points":
        return stats.total_points >= value
    if condition_type == "solved_count":
        return stats.solved_count >= value
    if condition_type == "play_count":
        return stats.play_count >= value
    if condition_type == "category_clear":
        return value in stats.cleared_categories
    return False
