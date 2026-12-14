import pytest
from rest_framework.test import APIClient

from core.constants import PROBLEM_CONTENT_TYPE


@pytest.mark.django_db
def test_health_reports_ok(client: APIClient) -> None:
    """The health endpoint answers 200 and carries a trace id header."""
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response["X-Request-ID"]


def test_errors_are_problem_json(client: APIClient) -> None:
    """Errors use RFC 9457 Problem Details with a stable code."""
    response = client.post("/api/v1/health", data="{bad", content_type="application/json")

    assert response.status_code == 400
    assert response["Content-Type"].startswith(PROBLEM_CONTENT_TYPE)
    assert response.json()["traceId"]
