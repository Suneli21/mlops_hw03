from fastapi.testclient import TestClient
from nimbusdesk.main import create_app


def test_liveness():
    client = TestClient(create_app())
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_readiness():
    client = TestClient(create_app())
    response = client.get("/health/ready")

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "ready"
    assert data["dependencies"] == {"database": True, "qdrant": True}


def test_health():
    client = TestClient(create_app())
    response = client.get("/health")

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "ok"
    assert data["application"] == "NimbusDesk"
    assert "version" in data
    assert "environment" in data