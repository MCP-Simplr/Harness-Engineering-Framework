"""The only place this service reads environment variables. Every field here is listed in .env.example."""
from functools import lru_cache

#{mcp}
from pydantic import SecretStr
#{/mcp}
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Each field is read from the env var of the same name, upper-cased (e.g. log_level <- LOG_LEVEL)."""

    # Locally, values can also come from backend/.env (never committed). Deployed, they come from Secret Manager.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    log_level: str = "INFO"
#{db}
    database_url: str
#{/db}
#{mcp}
    # Your mcp-simplr project key (simplr_owner_...): checks each caller's sign-in. Required to serve /mcp.
    simplr_project_key: SecretStr = SecretStr("")
    # Set by the mcp-simplr deploy to your project's address (its run.app URL or your own domain). Leave it empty
    # locally: the server then names its own address.
    mcp_simplr_public_url: str = ""
    # The token OpenAI shows when you submit your plugin, served publicly to prove you control this address.
    openai_apps_challenge: str = ""
#{/mcp}


@lru_cache
def get_settings() -> Settings:
    """Read the settings once; a missing required value fails here with the setting's name."""
    return Settings()
