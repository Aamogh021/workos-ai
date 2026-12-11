"""Phase 0 smoke tests for the scaffolded API."""

from fastapi.testclient import TestClient

from app.core.identity import get_current_identity
from app.main import create_app

client = TestClient(create_app())


def test_health_endpoint() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_identity_placeholder() -> None:
    # Phase 0: the identity dependency is a stub performing no authentication.
    identity = get_current_identity()

    assert identity.subject == "local-dev-user"
    assert identity.roles == ()
