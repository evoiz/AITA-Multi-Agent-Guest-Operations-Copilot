from fastapi.testclient import TestClient

from src.enums.response_signal import ResponseSignal
from src.main import app


def test_health_reports_mode_without_any_credentials(monkeypatch) -> None:
    """The lifespan must not require Temporal or an API key: with nothing
    running, /health still answers and reports the degraded state."""
    monkeypatch.setenv("MODEL_MODE", "fake")

    async def no_temporal() -> bool:
        return False

    import src.temporal.client as temporal_client

    monkeypatch.setattr(temporal_client, "try_connect", no_temporal)

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["signal"] == ResponseSignal.SERVICE_HEALTHY.value
    assert body["model_mode"] == "fake"
    assert body["temporal_connected"] is False
