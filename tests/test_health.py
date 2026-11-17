from fastapi.testclient import TestClient

from stone_estimator import __version__
from stone_estimator.main import app


def test_health_returns_ok_and_version() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}
