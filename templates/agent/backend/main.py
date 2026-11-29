"""App wiring only: build the FastAPI app and include each endpoints router."""
import logging

from fastapi import FastAPI

from config import get_settings
from constants import SERVICE_NAME
from endpoints.health.health import router as health_router

logging.basicConfig(level=get_settings().log_level)

app = FastAPI(title=SERVICE_NAME)
app.include_router(health_router)
