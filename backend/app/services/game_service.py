"""プレイの開始・回答・終了・結果(GAME-01・03・04・05)の経験者向け。

入門者向けのミニゲーム(出題・HP・残り時間・ゲスト)は、Redis を使う別の作業で追加する。
"""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from ..config import settings
from ..core.errors import ApiError, not_found, validation_error
from ..domain.policies import FlagVerifier, ScoringPolicy
from ..repositories.challenge_repository import ChallengeReadRepository
from ..repositories.game_repository import GameRepository
from ..repositories.reward_repository import RewardRepository
from .reward_service import BadgeService, TitleService


def _mini_game_not_ready() -> ApiError:
    return ApiError(501, "NOT_IMPLEMENTED", "入門者向けのミニゲームはまだ使えません")


def _session_finished() -> ApiError:
    return ApiError(409, "SESSION_FINISHED", "このプレイは終了しています")


@dataclass(frozen=True)
class AnswerInput:
    question_id: int
    choice_id: int | None
    text: str | None


class GameService:
    def __init__(self, db: Session) -> None:
        self._db = db
        self._games = GameRepository(db)
        self._challenges = ChallengeReadRepository(db)
        self._titles = TitleService(db)
        self._badges = BadgeService(db)
        self._rewards = RewardRepository(db)

    # --- GAME-01 ---

    def start(self, user_id: UUID, mode: str, category_id: int | None) -> dict[str, Any]:
        if mode == "beginner":
            if category_id is not None:
                raise validation_error("category_id", "beginner では送らない")
            raise _mini_game_not_ready()
        if category_id is None:
            raise validation_error("category_id", "expert では必須")
        if not self._challenges.category_exists(category_id):
            raise not_found()
        created = self._games.create_session(user_id, mode, category_id)
        self._db.commit()
        return created

    # --- GAME-03(SubmissionService の流れ。詳細設計書 6.3) ---

    def submit(self, user_id: UUID, session_id: UUID, answer: AnswerInput) -> dict[str, Any]:
        if (answer.choice_id is None) == (answer.text is None):
            raise validation_error("choice_id", "choice_id と text のどちらか一方だけを送る")
        session = self._games.find_own_session(session_id, user_id, for_update=True)
        if session is None:
            raise not_found()
        if session["end_reason"] is not None:
            raise _session_finished()
        if session["mode"] != "expert":
            raise _mini_game_not_ready()

        q = self._challenges.find_for_judge(answer.question_id)
        # 非公開・削除済み・入門者向け・ほかの分野の問題は、どれも 404(区別しない)
        if q is None or q.category_id != session["category_id"]:
            raise not_found()

        verifier = FlagVerifier(settings.flag_pepper_bytes)
        if q.answer_type == "choice":
            if answer.choice_id is None:
                raise validation_error("choice_id", "選択式の問題では必須")
            selected = self._challenges.choice_is_correct(q.question_id, answer.choice_id)
            if selected is None:
                raise validation_error("choice_id", "この問題の選択肢ではない")
            is_correct = verifier.verify_choice(selected)
        else:
            if answer.text is None or q.flag_hash is None:
                raise validation_error("text", "文字入力の問題では必須")
            is_correct = verifier.verify_text(answer.text, q.flag_hash, q.is_case_sensitive)

        already_correct_here = is_correct and self._games.answered_correctly_in_session(
            session_id, q.question_id
        )
        answer_id = self._games.insert_answer(
            session_id, q.question_id, answer.choice_id, answer.text, is_correct
        )

        first_solve = False
        points_awarded = 0
        if is_correct and not self._challenges.is_solved(user_id, q.question_id):
            points = ScoringPolicy.calculate(
                q.points, self._challenges.viewed_penalties(user_id, q.question_id), True
            )
            first_solve = self._games.insert_solve(user_id, q.question_id, answer_id, points)
            points_awarded = points if first_solve else 0

        # 同じプレイで同じ問題に何度正解しても、正解数は 1 回だけ数える
        correct_inc = 1 if is_correct and not already_correct_here else 0
        score = self._games.add_score(session_id, points_awarded, correct_inc)
        new_badges = self._badges.award(user_id, session_id) if first_solve else []
        self._db.commit()

        # 経験者向けで使わない項目(is_timeout・correct_choice_id・hp・remaining_ms)は
        # キーごと省略する(版 2.1)。不正解のときは解説も返さない
        result: dict[str, Any] = {
            "is_correct": is_correct,
            "points_awarded": points_awarded,
            "first_solve": first_solve,
            "score": score,
            "game_over": False,
            "new_badges": new_badges,
        }
        if is_correct:
            result["explanation"] = q.explanation
        return result

    # --- GAME-04 ---

    def finish(self, user_id: UUID, session_id: UUID) -> dict[str, Any]:
        session = self._games.find_own_session(session_id, user_id, for_update=True)
        if session is None:
            raise not_found()
        if session["end_reason"] is not None:
            raise _session_finished()
        # 終了の理由はサーバーが決める。HP 切れ・時間切れはブラウザから指定させない
        reason = "finish" if session["mode"] == "expert" else "quit"
        self._games.finish_session(session_id, reason)
        self._badges.award(user_id, session_id)
        self._db.commit()
        return self.result(user_id, session_id)

    # --- GAME-05 ---

    def result(self, user_id: UUID, session_id: UUID) -> dict[str, Any]:
        session = self._games.find_own_session(session_id, user_id)
        if session is None:
            raise not_found()
        if session["mode"] == "expert":
            # 経験者向けの称号は、ランキング・マイページと同じく合計得点で決める
            title = self._titles.title_for("expert", self._games.total_points(user_id))
        else:
            title = self._titles.title_for("beginner", session["score"])
        return {
            "session_id": session["session_id"],
            "mode": session["mode"],
            "category_name": session["category_name"],
            "score": session["score"],
            "correct_count": session["correct_count"],
            "end_reason": session["end_reason"],
            "title": title,
            "new_badges": self._rewards.badges_of_session(session_id),
            "answers": self._games.list_answers(session_id),
        }
