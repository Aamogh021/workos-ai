"""Phase 0/1 smoke tests for health endpoints and the identity stub."""

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.identity import get_current_identity
from app.db.session import get_session
from app.main import create_app

client = TestClient(create_app())


def test_health_endpoint() -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_identity_placeholder() -> None:
    # The identity dependency is a stub performing no authentication.
    identity = get_current_identity()

    assert identity.subject == "local-dev-user"
    assert identity.roles == ()


def _client_with_fake_session(session: AsyncSession) -> TestClient:
    """Build a TestClient whose DB dependency yields the given fake session."""
    app = create_app()

    async def fake_get_session() -> AsyncGenerator[AsyncSession, None]:
        yield session

    app.dependency_overrides[get_session] = fake_get_session
    return TestClient(app)


def test_db_health_ok() -> None:
    fake_session = AsyncMock(spec=AsyncSession)
    session_client = _client_with_fake_session(fake_session)

    response = session_client.get("/api/v1/health/db")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_db_health_unavailable() -> None:
    fake_session = AsyncMock(spec=AsyncSession)
    fake_session.execute = AsyncMock(side_effect=SQLAlchemyError("boom"))
    session_client = _client_with_fake_session(fake_session)

    response = session_client.get("/api/v1/health/db")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}


def test_cors_preflight_allows_dev_origin() -> None:
    cors_client = TestClient(create_app(Settings(_env_file=None)))

    response = cors_client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_cors_preflight_allows_chrome_extension_origin() -> None:
    cors_client = TestClient(create_app(Settings(_env_file=None)))
    origin = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"

    response = cors_client.options(
        "/api/v1/auth/me",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
