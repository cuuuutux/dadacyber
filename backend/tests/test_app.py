from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_app_starts() -> None:
    res = client.get("/openapi.json")
    assert res.status_code == 200
