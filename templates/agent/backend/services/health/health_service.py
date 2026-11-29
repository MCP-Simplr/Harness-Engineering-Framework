"""Reports whether this service is up."""
from constants import SERVICE_NAME
from models.health import HealthResponse


class HealthService:
    """Add real checks here (e.g. that the database answers) as the service grows."""

    def status(self) -> HealthResponse:
        return HealthResponse(status="ok", service=SERVICE_NAME)
