"""GET /.well-known/openai-apps-challenge: OpenAI reads it to check that you control this server's address."""
from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse

from config import get_settings
from constants import OPENAI_CHALLENGE_PATH

router = APIRouter(tags=["mcp"])


@router.get(OPENAI_CHALLENGE_PATH, response_class=PlainTextResponse)
def openai_challenge() -> PlainTextResponse:
    """The exact token as plain text, as OpenAI requires; 404 until OPENAI_APPS_CHALLENGE is set."""
    token = get_settings().openai_apps_challenge.strip()
    if not token:
        raise HTTPException(status_code=404, detail="Not Found")
    return PlainTextResponse(token)
