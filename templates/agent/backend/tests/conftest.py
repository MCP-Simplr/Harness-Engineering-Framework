"""Shared test setup."""
#{db}
import os

# main.py reads Settings on import. These tests never connect, so any well-formed URL will do.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:5432/test")
#{/db}
