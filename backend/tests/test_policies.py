"""DB を使わない単体テスト(詳細設計書 10.1: FlagVerifier・ScoringPolicy など)。"""

import pytest

from app.core.security import Argon2PasswordHasher, flag_hash, sha256_hex
from app.domain.policies import (
    FlagVerifier,
    ScoringPolicy,
    Title,
    TitlePolicy,
    UserStats,
    badge_condition_met,
)
from app.services.admin_challenge_service import (
    ChoiceInput,
    HintInput,
    QuestionInput,
    validate_question,
)

PEPPER = b"test-pepper"


class TestFlagVerifier:
    def test_strips_spaces(self) -> None:
        expected = flag_hash("FLAG{abc}", True, PEPPER)
        assert FlagVerifier(PEPPER).verify_text("  FLAG{abc}\n", expected, True)

    def test_case_sensitive(self) -> None:
        expected = flag_hash("FLAG{abc}", True, PEPPER)
        assert not FlagVerifier(PEPPER).verify_text("flag{abc}", expected, True)

    def test_case_insensitive(self) -> None:
        expected = flag_hash("FLAG{abc}", False, PEPPER)
        assert FlagVerifier(PEPPER).verify_text("flag{ABC}", expected, False)

    def test_pepper_matters(self) -> None:
        expected = flag_hash("FLAG{abc}", True, b"other")
        assert not FlagVerifier(PEPPER).verify_text("FLAG{abc}", expected, True)

    def test_hash_is_not_plain_sha256(self) -> None:
        assert flag_hash("FLAG{abc}", True, PEPPER) != sha256_hex("FLAG{abc}")

    def test_choice(self) -> None:
        assert FlagVerifier(PEPPER).verify_choice(True)
        assert not FlagVerifier(PEPPER).verify_choice(False)


class TestScoringPolicy:
    def test_points_minus_hints(self) -> None:
        assert ScoringPolicy.calculate(100, [10, 10], True) == 80

    def test_not_below_zero(self) -> None:
        assert ScoringPolicy.calculate(20, [10, 10, 10], True) == 0

    def test_penalty_capped_at_30(self) -> None:
        assert ScoringPolicy.calculate(100, [30, 30], True) == 70

    def test_only_first_solve(self) -> None:
        assert ScoringPolicy.calculate(100, [], False) == 0


class TestTitlePolicy:
    titles = [Title("見習い", 0), Title("中級", 100), Title("達人", 500)]

    @pytest.mark.parametrize(
        ("score", "name"), [(0, "見習い"), (99, "見習い"), (100, "中級"), (999, "達人")]
    )
    def test_title_for(self, score: int, name: str) -> None:
        assert TitlePolicy.title_for(score, self.titles) == name

    def test_no_title(self) -> None:
        assert TitlePolicy.title_for(10, [Title("中級", 100)]) is None


class TestBadgeCondition:
    stats = UserStats(
        total_points=250, solved_count=3, play_count=2, cleared_categories=frozenset({1})
    )

    @pytest.mark.parametrize(
        ("kind", "value", "met"),
        [
            ("total_points", 200, True),
            ("total_points", 300, False),
            ("solved_count", 3, True),
            ("play_count", 3, False),
            ("category_clear", 1, True),
            ("category_clear", 2, False),
            ("streak", 1, False),
        ],
    )
    def test_conditions(self, kind: str, value: int, met: bool) -> None:
        assert badge_condition_met(kind, value, self.stats) is met


def _expert(**kw: object) -> QuestionInput:
    base: dict = {
        "mode": "expert",
        "answer_type": "choice",
        "title": "t",
        "body": "b",
        "explanation": "e",
        "points": 100,
        "category_id": 1,
        "level": 1,
        "choices": [ChoiceInput("a", True), ChoiceInput("b", False)],
    }
    base.update(kw)
    return QuestionInput(**base)


class TestValidateQuestion:
    def test_ok(self) -> None:
        assert validate_question(_expert()) == []

    def test_expert_needs_level(self) -> None:
        assert {e["field"] for e in validate_question(_expert(level=None))} == {"level"}

    def test_exactly_one_correct(self) -> None:
        q = _expert(choices=[ChoiceInput("a", True), ChoiceInput("b", True)])
        assert validate_question(q)

    def test_text_needs_flag_and_no_choices(self) -> None:
        fields = {e["field"] for e in validate_question(_expert(answer_type="text"))}
        assert fields == {"flag", "choices"}

    def test_hint_penalty_total(self) -> None:
        q = _expert(hints=[HintInput("h", 20), HintInput("h", 20)])
        assert validate_question(q)

    def test_beginner_rules(self) -> None:
        q = _expert(mode="beginner", category_id=None, level=None, term_id=1, format="x")
        assert {e["field"] for e in validate_question(q)} == {"format"}


def test_password_hasher() -> None:
    hasher = Argon2PasswordHasher()
    h = hasher.hash("correct horse")
    assert h.startswith("$argon2id$")
    assert hasher.matches("correct horse", h)
    assert not hasher.matches("wrong", h)
    assert not hasher.matches("x", "not-a-hash")
