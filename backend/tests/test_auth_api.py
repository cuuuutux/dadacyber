"""会員登録・メール確認(AUTH-01〜04)。"""

import re

from fastapi.testclient import TestClient

from tests.conftest import FakeMailSender, Seed

REGISTER = "/api/v1/auth/register"
BODY = {
    "email": "Taro@Example.com",
    "password": "password123",
    "nickname": "たろう",
    "agree_terms": True,
    "terms_version": "2026-11",
}


def _token(mail: tuple[str, str, str]) -> str:
    m = re.search(r"token=([\w-]+)", mail[2])
    assert m
    return m.group(1)


def test_csrf_required(client: TestClient, mails: FakeMailSender) -> None:
    res = client.post(REGISTER, json=BODY, headers={"X-CSRF-Token": "wrong"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "CSRF_FAILED"


def test_register_verify_flow(client: TestClient, mails: FakeMailSender, seed: Seed) -> None:
    res = client.post(REGISTER, json=BODY)
    assert res.status_code == 202
    assert len(mails.sent) == 1
    token = _token(mails.sent[0])

    # パスワードはハッシュで、リンクの値もハッシュで保存される
    assert seed.one("SELECT password_hash FROM users").startswith("$argon2id$")
    assert seed.one("SELECT count(*) FROM user_tokens WHERE token_hash = :t", t=token) == 0

    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    assert seed.one("SELECT email_verified_at IS NOT NULL FROM users")
    # 同じリンクは 2 回使えない
    again = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert again.status_code == 400
    assert again.json()["error"]["code"] == "TOKEN_INVALID"


def test_registered_email_gets_same_response(
    client: TestClient, mails: FakeMailSender, seed: Seed
) -> None:
    seed.user(email="taro@example.com")
    res = client.post(REGISTER, json=BODY)  # 大文字・小文字の違いだけ
    assert res.status_code == 202
    assert res.json()["message"]
    assert "すでに登録" in mails.sent[0][1]
    assert seed.one("SELECT count(*) FROM users") == 1


def test_pending_not_overwritten_within_24h(
    client: TestClient, mails: FakeMailSender, seed: Seed
) -> None:
    client.post(REGISTER, json=BODY)
    first_hash = seed.one("SELECT password_hash FROM users")
    first_token = _token(mails.sent[0])

    client.post(REGISTER, json={**BODY, "password": "attacker-pass"})
    # 24 時間以内の仮登録のパスワードは差し替えない(指摘 NEW-SEC-01)
    assert seed.one("SELECT password_hash FROM users") == first_hash
    # 古いリンクは使えなくなり、新しいリンクで確認できる
    assert client.post("/api/v1/auth/verify-email", json={"token": first_token}).status_code == 400
    ok = client.post("/api/v1/auth/verify-email", json={"token": _token(mails.sent[1])})
    assert ok.status_code == 200


def test_stale_pending_is_overwritten(
    client: TestClient, mails: FakeMailSender, seed: Seed
) -> None:
    client.post(REGISTER, json=BODY)
    seed.one("UPDATE users SET created_at = now() - interval '25 hours' RETURNING 1")
    client.post(REGISTER, json={**BODY, "nickname": "じろう"})
    assert seed.one("SELECT nickname FROM users") == "じろう"


def test_validation(client: TestClient, mails: FakeMailSender) -> None:
    for bad in (
        {**BODY, "password": "short"},
        {**BODY, "password": "x" * 129},
        {**BODY, "nickname": "１２３４５６７８９０１２３"},
        {**BODY, "nickname": "   "},
        {**BODY, "agree_terms": False},
        {**BODY, "email": "not-an-email"},
    ):
        res = client.post(REGISTER, json=bad)
        assert res.status_code == 422, bad
        assert res.json()["error"]["code"] == "VALIDATION_ERROR"
        # 入力した値は応答に含めない
        assert "password" not in str(res.json()["error"]["details"][0].get("input", ""))
    assert mails.sent == []


def test_outdated_terms(client: TestClient, mails: FakeMailSender) -> None:
    res = client.post(REGISTER, json={**BODY, "terms_version": "2020-01"})
    assert res.status_code == 422


def test_resend(client: TestClient, mails: FakeMailSender, seed: Seed) -> None:
    client.post(REGISTER, json=BODY)
    res = client.post("/api/v1/auth/verify-email/resend", json={"email": "taro@example.com"})
    assert res.status_code == 202
    assert len(mails.sent) == 2
    # 登録されていないアドレスでも同じ応答で、メールは送らない
    res = client.post("/api/v1/auth/verify-email/resend", json={"email": "no@example.com"})
    assert res.status_code == 202
    assert len(mails.sent) == 2
