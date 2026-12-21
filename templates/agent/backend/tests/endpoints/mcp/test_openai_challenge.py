from fastapi.testclient import TestClient

from config import get_settings
from main import app

PATH = "/.well-known/openai-apps-challenge"


def test_serves_the_exact_token_as_plain_text_without_sign_in(monkeypatch):
    monkeypatch.setattr(get_settings(), "openai_apps_challenge", "token-123\n")

    response = TestClient(app).get(PATH)

    assert response.status_code == 200
    assert response.text == "token-123"
    assert response.headers["content-type"].startswith("text/plain")


def test_is_not_found_until_a_token_is_set():
    assert TestClient(app).get(PATH).status_code == 404
