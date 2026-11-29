from constants import SERVICE_NAME
from services.health.health_service import HealthService


def test_status_reports_ok():
    response = HealthService().status()

    assert response.status == "ok"
    assert response.service == SERVICE_NAME
