"""Shared test setup."""
#{db}
import os

# main.py reads Settings on import. These tests never connect, so any well-formed URL will do.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:5432/test")
#{/db}
#{mcp}
import pytest
from pydantic import SecretStr

from config import get_settings


@pytest.fixture(autouse=True)
def _no_real_mcp_simplr_settings(monkeypatch):
    """A developer's backend/.env must never send a real project key anywhere from a test."""
    monkeypatch.setattr(get_settings(), "simplr_project_key", SecretStr("simplr_owner_test_dummy"))
    monkeypatch.setattr(get_settings(), "mcp_simplr_public_url", "")
    monkeypatch.setattr(get_settings(), "openai_apps_challenge", "")
#{/mcp}
