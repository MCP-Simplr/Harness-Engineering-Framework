"""GET /health — a quick way to see that the service is running."""
from fastapi import APIRouter, Depends

from models.health import HealthResponse
from services.health.health_service import HealthService

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(service: HealthService = Depends(HealthService)) -> HealthResponse:
    return service.status()
