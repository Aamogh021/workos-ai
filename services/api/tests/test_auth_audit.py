"""Offline tests for JWT authentication, RBAC, and the audit-log API.

Tokens are minted locally with PyJWT and all DB access uses a fake
session, so no network or live database is required.
"""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.core.config import Settings, get_settings
from app.core.identity import (
    Identity,
    JWTAuthProvider,
    get_current_identity,
    require_roles,
)
from app.db.session import get_session
from app.main import create_app
from app.models.audit_log import AuditLog
from app.models.organization import Organization
from app.models.user import User

SECRET = "test-secret-key-for-unit-tests-only-32b"
ORG_A = UUID("11111111-1111-1111-1111-111111111111")
USER_1 = UUID("33333333-3333-3333-3333-333333333333")


def _settings(**overrides: Any) -> Settings:
    kwargs: dict[str, Any] = {"_env_file": None, "jwt_secret_key": SECRET}
    kwargs.update(overrides)
    return Settings(**kwargs)


def _token(
    *,
    roles: list[str] | None = None,
    org_id: UUID = ORG_A,
    user_id: UUID = USER_1,
    email: str = "ada@example.com",
    expires_in_seconds: int = 3600,
    secret: str = SECRET,
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "org_id": str(org_id),
        "email": email,
        "roles": roles if roles is not None else ["member"],
        "iat": now,
        "exp": now + timedelta(seconds=expires_in_seconds),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class _FakeResult:
    def __init__(
        self, *, user: User | None = None, logs: list[AuditLog] | None = None
    ) -> None:
        self._user = user
        self._logs = logs or []

    def scalar_one_or_none(self) -> User | None:
        return self._user

    def scalars(self) -> "_FakeResult":
        return self

    def all(self) -> list[AuditLog]:
        return list(self._logs)


class FakeSession:
    """Fake async session capturing statements and writes."""

    def __init__(
        self,
        *,
        existing_user: User | None = None,
        organization: Organization | None = None,
        logs: list[AuditLog] | None = None,
    ) -> None:
        self._existing_user = existing_user
        self._organization = organization
        self._logs = logs or []
        self.statements: list[object] = []
        self.added: list[object] = []
        self.committed = False
        self.rolled_back = False

    async def execute(self, statement: object) -> _FakeResult:
        self.statements.append(statement)
        return _FakeResult(user=self._existing_user, logs=self._logs)

    async def get(self, model: object, object_id: UUID) -> Organization | None:
        if model is Organization:
            return self._organization
        return None

    def add(self, obj: object) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True


def _client(settings: Settings, session: FakeSession | None = None) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    if session is not None:

        async def fake_get_session() -> AsyncGenerator[object, None]:
            yield session

        app.dependency_overrides[get_session] = fake_get_session
    return TestClient(app)


def _audit_log(org_id: UUID, action: str) -> AuditLog:
    return AuditLog(
        id=uuid4(),
        org_id=org_id,
        user_id=USER_1,
        action=action,
        resource_type="document",
        resource_id=None,
        details_json={},
        created_at=datetime.now(UTC),
    )


# --- JWT provider (unit) -----------------------------------------------------


def test_jwt_provider_decodes_claims() -> None:
    provider = JWTAuthProvider(SECRET, "HS256")
    token = _token(roles=["finance", "member"])

    identity = provider.authenticate(f"Bearer {token}")

    assert identity.user_id == USER_1
    assert identity.org_id == ORG_A
    assert identity.email == "ada@example.com"
    assert identity.roles == ("finance", "member")


def test_jwt_provider_rejects_expired_token() -> None:
    provider = JWTAuthProvider(SECRET, "HS256")
    token = _token(expires_in_seconds=-60)

    with pytest.raises(HTTPException) as exc_info:
        provider.authenticate(f"Bearer {token}")

    assert exc_info.value.status_code == 401


def test_jwt_provider_rejects_invalid_signature_and_header() -> None:
    provider = JWTAuthProvider(SECRET, "HS256")

    with pytest.raises(HTTPException) as exc_info:
        provider.authenticate(
            f"Bearer {_token(secret='wrong-secret-key-for-unit-tests-32b')}"
        )
    assert exc_info.value.status_code == 401

    with pytest.raises(HTTPException) as exc_info:
        provider.authenticate("Token abc123")
    assert exc_info.value.status_code == 401

    with pytest.raises(HTTPException) as exc_info:
        provider.authenticate(None)
    assert exc_info.value.status_code == 401


# --- require_roles (unit) ------------------------------------------------------


def test_require_roles_denies_and_admin_bypasses() -> None:
    finance_only = require_roles("finance")
    member = Identity(subject="m", roles=("member",), org_id=ORG_A, user_id=USER_1)
    admin = Identity(subject="a", roles=("admin",), org_id=ORG_A, user_id=USER_1)

    with pytest.raises(HTTPException) as exc_info:
        finance_only(member)  # type: ignore[arg-type]
    assert exc_info.value.status_code == 403

    assert finance_only(admin) is admin  # type: ignore[arg-type]
    assert (
        finance_only(
            Identity(subject="f", roles=("finance",))  # type: ignore[arg-type]
        ).subject
        == "f"
    )


# --- Settings defaults ---------------------------------------------------------


def test_auth_settings_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.app_env == "development"
    assert settings.jwt_algorithm == "HS256"
    assert settings.allow_dev_fallback_identity is True


# --- /auth/me + fallback toggle -------------------------------------------------


def test_me_uses_dev_fallback_when_no_token_and_enabled() -> None:
    client = _client(_settings(allow_dev_fallback_identity=True))
    dev_identity = get_current_identity()

    response = client.get("/api/v1/auth/me")

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_id"] == str(dev_identity.user_id)
    assert payload["org_id"] == str(dev_identity.org_id)
    assert payload["email"] == dev_identity.email
    assert payload["roles"] == []


def test_me_rejects_missing_token_when_fallback_disabled() -> None:
    client = _client(_settings(allow_dev_fallback_identity=False))

    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401


def test_me_accepts_valid_token_even_with_fallback_disabled() -> None:
    client = _client(_settings(allow_dev_fallback_identity=False))

    response = client.get("/api/v1/auth/me", headers=_bearer(_token(roles=["finance"])))

    assert response.status_code == 200
    payload = response.json()
    assert payload["user_id"] == str(USER_1)
    assert payload["org_id"] == str(ORG_A)
    assert payload["email"] == "ada@example.com"
    assert payload["roles"] == ["finance"]


@pytest.mark.parametrize("expires_in_seconds", [-60, 3600])
def test_me_rejects_invalid_bearer_even_with_fallback_enabled(
    expires_in_seconds: int,
) -> None:
    client = _client(_settings(allow_dev_fallback_identity=True))
    secret = SECRET if expires_in_seconds > 0 else SECRET
    token = _token(expires_in_seconds=expires_in_seconds, secret=secret)
    if expires_in_seconds > 0:
        # Tamper with the signature of an otherwise valid, unexpired token.
        token = _token(secret="wrong-secret-key-for-unit-tests-32b")

    response = client.get("/api/v1/auth/me", headers=_bearer(token))

    assert response.status_code == 401


# --- /auth/dev-token --------------------------------------------------------------


def test_dev_token_mints_token_and_upserts_user() -> None:
    session = FakeSession()
    client = _client(_settings(), session)

    response = client.post(
        "/api/v1/auth/dev-token",
        json={
            "email": "finance@example.com",
            "roles": ["finance"],
            "org_id": str(ORG_A),
            "user_id": str(USER_1),
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["token_type"] == "bearer"
    assert payload["user_id"] == str(USER_1)
    assert payload["org_id"] == str(ORG_A)

    claims = jwt.decode(payload["access_token"], SECRET, algorithms=["HS256"])
    assert claims["sub"] == str(USER_1)
    assert claims["org_id"] == str(ORG_A)
    assert claims["email"] == "finance@example.com"
    assert claims["roles"] == ["finance"]

    users = [obj for obj in session.added if isinstance(obj, User)]
    assert len(users) == 1
    assert users[0].email == "finance@example.com"
    assert users[0].org_id == ORG_A
    assert session.committed


def test_dev_token_reuses_existing_user() -> None:
    existing = User(
        id=USER_1,
        org_id=ORG_A,
        email="ada@example.com",
        role="member",
        is_active=True,
    )
    session = FakeSession(existing_user=existing)
    client = _client(_settings(), session)

    response = client.post(
        "/api/v1/auth/dev-token",
        json={
            "email": "ada@example.com",
            "roles": ["executive"],
            "org_id": str(ORG_A),
        },
    )

    assert response.status_code == 200
    assert response.json()["user_id"] == str(USER_1)
    # Existing row is reused (role updated), no new User inserted.
    assert [obj for obj in session.added if isinstance(obj, User)] == []
    assert existing.role == "executive"


def test_dev_token_disabled_in_production() -> None:
    session = FakeSession()
    client = _client(_settings(app_env="production"), session)

    response = client.post(
        "/api/v1/auth/dev-token",
        json={"email": "ada@example.com", "roles": ["admin"]},
    )

    assert response.status_code == 404
    assert session.statements == []
    assert session.added == []


# --- /audit-logs --------------------------------------------------------------------


def test_audit_logs_requires_admin_or_executive() -> None:
    session = FakeSession(logs=[_audit_log(ORG_A, "agent.chat")])
    client = _client(_settings(allow_dev_fallback_identity=False), session)

    member_response = client.get(
        "/api/v1/audit-logs", headers=_bearer(_token(roles=["member"]))
    )
    assert member_response.status_code == 403
    assert session.statements == []

    executive_response = client.get(
        "/api/v1/audit-logs", headers=_bearer(_token(roles=["executive"]))
    )
    assert executive_response.status_code == 200
    assert [item["action"] for item in executive_response.json()] == ["agent.chat"]


def test_audit_logs_scoped_to_caller_org_with_action_filter() -> None:
    session = FakeSession(logs=[_audit_log(ORG_A, "agent.chat")])
    client = _client(_settings(allow_dev_fallback_identity=False), session)

    response = client.get(
        "/api/v1/audit-logs?action=agent.chat&limit=10&offset=0",
        headers=_bearer(_token(roles=["admin"])),
    )

    assert response.status_code == 200
    assert len(session.statements) == 1
    compiled = session.statements[0].compile(  # type: ignore[attr-defined]
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
    )
    sql = str(compiled)
    assert "audit_logs.org_id" in sql
    assert str(ORG_A) in sql
    assert "agent.chat" in sql
    assert "ORDER BY" in sql.upper()
