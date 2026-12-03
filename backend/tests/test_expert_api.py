"""経験者向けの流れ: 管理者が問題を登録・公開 → 会員が一覧・詳細・ヒント・回答 → ランキング。"""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import Seed

ADMIN = "/api/v1/admin/questions"


def _setup(client: TestClient, seed: Seed) -> dict[str, Any]:
    admin_id, admin_token = seed.admin()
    cat = seed.category()
    client.cookies.set("admin_session", admin_token)
    choice_q = client.post(
        ADMIN,
        json={
            "mode": "expert",
            "category_id": cat,
            "answer_type": "choice",
            "title": "Base64 とは",
            "level": 1,
            "body": "Base64 は何?",
            "explanation": "エンコード方式",
            "points": 100,
            "choices": [
                {"label": "暗号", "is_correct": False},
                {"label": "エンコード", "is_correct": True},
            ],
            "hints": [{"body": "暗号ではない"}],
        },
    )
    assert choice_q.status_code == 201, choice_q.text
    text_q = client.post(
        ADMIN,
        json={
            "mode": "expert",
            "category_id": cat,
            "answer_type": "text",
            "title": "デコード",
            "level": 2,
            "body": "RkxBRw== をデコード",
            "explanation": "FLAG",
            "points": 50,
            "flag": "FLAG{base64}",
            "is_case_sensitive": False,
        },
    )
    assert text_q.status_code == 201
    ids = [choice_q.json()["question_id"], text_q.json()["question_id"]]
    for qid in ids:
        res = client.put(f"{ADMIN}/{qid}/publication", json={"is_published": True})
        assert res.status_code == 200
    client.cookies.delete("admin_session")
    return {"admin_id": admin_id, "category_id": cat, "choice_q": ids[0], "text_q": ids[1]}


def test_flag_is_hashed_and_audited(client: TestClient, seed: Seed) -> None:
    ctx = _setup(client, seed)
    stored = seed.one("SELECT flag_hash FROM questions WHERE question_id = :q", q=ctx["text_q"])
    assert stored and "FLAG" not in stored
    logs = seed.one("SELECT string_agg(detail::text, ' ') FROM admin_audit_logs")
    assert "base64" not in logs
    assert seed.one("SELECT count(*) FROM admin_audit_logs") == 4


def test_admin_api_requires_admin(client: TestClient, seed: Seed) -> None:
    _, user_token = seed.user()
    client.cookies.set("session", user_token)
    assert client.get(ADMIN).status_code == 401


def test_admin_validation(client: TestClient, seed: Seed) -> None:
    _, token = seed.admin()
    client.cookies.set("admin_session", token)
    res = client.post(
        ADMIN,
        json={
            "mode": "expert",
            "category_id": 999,
            "answer_type": "choice",
            "title": "x",
            "body": "x",
            "explanation": "x",
            "points": 1,
            "choices": [{"label": "a", "is_correct": True}],
        },
    )
    assert res.status_code == 422
    fields = {d["field"] for d in res.json()["error"]["details"]}
    assert {"level", "choices", "category_id"} <= fields


def test_member_flow(client: TestClient, seed: Seed) -> None:
    ctx = _setup(client, seed)
    user_id, token = seed.user()
    client.cookies.set("session", token)

    cats = client.get("/api/v1/categories").json()["items"]
    assert cats[0]["question_count"] == 2 and cats[0]["solved_count"] == 0

    listing = client.get(f"/api/v1/categories/{ctx['category_id']}/questions").json()["items"]
    assert [q["title"] for q in listing] == ["Base64 とは", "デコード"]
    assert listing[0]["hint_count"] == 1

    detail = client.get(f"/api/v1/questions/{ctx['choice_q']}").json()
    # 正解は応答に含まれない(R-11)
    assert all("is_correct" not in c for c in detail["choices"])
    assert "flag_hash" not in detail and detail["explanation"] is None
    assert detail["hints"][0]["body"] is None
    hint_id = detail["hints"][0]["hint_id"]

    hint = client.post(f"/api/v1/questions/{ctx['choice_q']}/hints/{hint_id}/view")
    assert hint.json() == {"hint_id": hint_id, "body": "暗号ではない", "penalty": 10}
    client.post(f"/api/v1/questions/{ctx['choice_q']}/hints/{hint_id}/view")
    assert seed.one("SELECT count(*) FROM hint_views") == 1

    start = client.post(
        "/api/v1/game-sessions", json={"mode": "expert", "category_id": ctx["category_id"]}
    )
    assert start.status_code == 201
    sid = start.json()["session_id"]
    answers = f"/api/v1/game-sessions/{sid}/answers"

    correct_choice = seed.one(
        "SELECT choice_id FROM choices WHERE question_id = :q AND is_correct", q=ctx["choice_q"]
    )
    wrong_choice = seed.one(
        "SELECT choice_id FROM choices WHERE question_id = :q AND NOT is_correct",
        q=ctx["choice_q"],
    )

    wrong = client.post(answers, json={"question_id": ctx["choice_q"], "choice_id": wrong_choice})
    body = wrong.json()
    assert body["is_correct"] is False and "explanation" not in body
    # 経験者向けで使わない項目はキーごと省略
    assert "hp" not in body and "correct_choice_id" not in body

    right = client.post(
        answers, json={"question_id": ctx["choice_q"], "choice_id": correct_choice}
    ).json()
    # 100 点 - ヒント 10 点
    assert right["is_correct"] and right["first_solve"] and right["points_awarded"] == 90
    assert right["explanation"] == "エンコード方式"

    again = client.post(
        answers, json={"question_id": ctx["choice_q"], "choice_id": correct_choice}
    ).json()
    assert again["points_awarded"] == 0 and not again["first_solve"] and again["score"] == 90

    text_ok = client.post(answers, json={"question_id": ctx["text_q"], "text": " flag{BASE64} "})
    assert text_ok.json()["points_awarded"] == 50

    result = client.post(f"/api/v1/game-sessions/{sid}/finish").json()
    assert result["end_reason"] == "finish"
    assert result["score"] == 140 and result["correct_count"] == 2
    assert len(result["answers"]) == 4
    assert client.post(f"/api/v1/game-sessions/{sid}/finish").status_code == 409
    finished = client.post(answers, json={"question_id": ctx["text_q"], "text": "x"})
    assert finished.json()["error"]["code"] == "SESSION_FINISHED"

    me = client.get("/api/v1/ranking/me").json()
    assert me == {"rank": 1, "total_points": 140, "title": None}


def test_answer_rules(client: TestClient, seed: Seed) -> None:
    ctx = _setup(client, seed)
    other_cat = seed.category("フォレンジック", 2)
    _, token = seed.user()
    client.cookies.set("session", token)
    sid = client.post(
        "/api/v1/game-sessions", json={"mode": "expert", "category_id": other_cat}
    ).json()["session_id"]
    answers = f"/api/v1/game-sessions/{sid}/answers"

    # ほかの分野の問題は 404
    res = client.post(answers, json={"question_id": ctx["text_q"], "text": "FLAG{base64}"})
    assert res.status_code == 404
    # choice_id と text の両方は 422
    res = client.post(answers, json={"question_id": ctx["text_q"], "choice_id": 1, "text": "a"})
    assert res.status_code == 422


def test_other_users_session_is_404(client: TestClient, seed: Seed) -> None:
    ctx = _setup(client, seed)
    _, token_a = seed.user("a@example.com")
    _, token_b = seed.user("b@example.com")
    client.cookies.set("session", token_a)
    sid = client.post(
        "/api/v1/game-sessions", json={"mode": "expert", "category_id": ctx["category_id"]}
    ).json()["session_id"]
    client.cookies.set("session", token_b)
    assert client.get(f"/api/v1/game-sessions/{sid}").status_code == 404
    assert client.post(f"/api/v1/game-sessions/{sid}/finish").status_code == 404


def test_unpublished_question_is_404(client: TestClient, seed: Seed) -> None:
    ctx = _setup(client, seed)
    seed.one("UPDATE questions SET is_published = false RETURNING 1")
    _, token = seed.user()
    client.cookies.set("session", token)
    assert client.get(f"/api/v1/questions/{ctx['choice_q']}").status_code == 404
    assert client.get("/api/v1/categories").json()["items"][0]["question_count"] == 0


def test_guest_and_anonymous_cannot_start_expert(client: TestClient, seed: Seed) -> None:
    cat = seed.category()
    body = {"mode": "expert", "category_id": cat}
    assert client.post("/api/v1/game-sessions", json=body).status_code == 401
    client.cookies.set("guest", "g")
    res = client.post("/api/v1/game-sessions", json=body)
    assert res.json()["error"]["code"] == "GUEST_NOT_ALLOWED"


def test_ranking_titles_and_badges(client: TestClient, seed: Seed) -> None:
    ctx = _setup(client, seed)
    seed.one(
        "INSERT INTO titles (mode, name, min_score) VALUES ('expert', '見習い', 0) RETURNING 1"
    )
    seed.one(
        "INSERT INTO titles (mode, name, min_score, is_active)"
        " VALUES ('expert', '古い称号', 10, false) RETURNING 1"
    )
    seed.one(
        "INSERT INTO badges (name, description, condition_type, condition_value)"
        " VALUES ('はじめの一歩', '1 問解いた', 'solved_count', 1) RETURNING 1"
    )
    _, token_a = seed.user("a@example.com", "えー")
    _, token_b = seed.user("b@example.com", "びー")

    for token, text in ((token_a, "FLAG{base64}"), (token_b, "FLAG{base64}")):
        client.cookies.set("session", token)
        sid = client.post(
            "/api/v1/game-sessions", json={"mode": "expert", "category_id": ctx["category_id"]}
        ).json()["session_id"]
        res = client.post(
            f"/api/v1/game-sessions/{sid}/answers",
            json={"question_id": ctx["text_q"], "text": text},
        ).json()
        assert res["new_badges"] == [{"badge_id": 1, "name": "はじめの一歩"}]

    ranking = client.get("/api/v1/ranking").json()
    assert ranking["total"] == 2
    # 同点は同じ順位。無効な称号は使わない。user_id は返さない
    assert [i["rank"] for i in ranking["items"]] == [1, 1]
    assert {i["title"] for i in ranking["items"]} == {"見習い"}
    assert "user_id" not in ranking["items"][0]

    _, token_c = seed.user("c@example.com")
    client.cookies.set("session", token_c)
    assert client.get("/api/v1/ranking/me").json()["rank"] is None


def test_publish_requires_complete_question(client: TestClient, seed: Seed) -> None:
    _, token = seed.admin()
    term = seed.one(
        "INSERT INTO terms (word, description) VALUES ('XSS', '説明') RETURNING term_id"
    )
    client.cookies.set("admin_session", token)
    qid = client.post(
        ADMIN,
        json={
            "mode": "beginner",
            "term_id": term,
            "format": "word_to_meaning",
            "answer_type": "choice",
            "title": "XSS",
            "body": "XSS とは",
            "explanation": "e",
            "points": 100,
            "choices": [{"label": "a", "is_correct": True}, {"label": "b", "is_correct": False}],
        },
    ).json()["question_id"]
    # 用語が非公開のうちは公開できない(指摘 NEW-CON-03)
    res = client.put(f"{ADMIN}/{qid}/publication", json={"is_published": True})
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "INCOMPLETE_QUESTION"

    detail = client.get(f"{ADMIN}/{qid}").json()
    assert detail["stats"] == {"attempts": 0, "correct_rate": None}
    assert "flag_hash" not in detail and "has_flag" not in detail
    assert client.get(ADMIN, params={"mode": "beginner"}).json()["total"] == 1
