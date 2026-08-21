from fastapi.testclient import TestClient

from src.enums.response_signal import ResponseSignal
from src.main import app


def test_health_reports_the_configured_provider() -> None:
    """Also proves the lifespan check passes with no credentials configured —
    resolving a provider must not require an API key."""
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["signal"] == ResponseSignal.SERVICE_HEALTHY.value
    assert body["llm_provider"]
