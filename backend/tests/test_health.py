from pathlib import Path

from fastapi.testclient import TestClient

from boeclaro.api.main import create_app

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_health_returns_ok() -> None:
    app = create_app(PROJECT_ROOT / "config.example.yaml")

    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
