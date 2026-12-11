"""Identity abstraction with JWT bearer authentication and a dev fallback.

`Identity` is the principal type every route depends on via
`CurrentIdentity`, so existing routes need no signature changes:

- When an `Authorization: Bearer <token>` header is present, it is
  decoded/validated by `JWTAuthProvider` (invalid/expired → HTTP 401).
- When no header is sent *and* `ALLOW_DEV_FALLBACK_IDENTITY` is enabled,
  the deterministic local-dev identity from `get_current_identity` is
  used (keeping unauthenticated local curl/tests working). The fallback
  is resolved through `Depends(get_current_identity)`, so existing
  dependency overrides of `get_current_identity` keep working.
- With the fallback disabled and no header, requests get HTTP 401.

No real user store is consulted here: claims (`sub`, `org_id`, `email`,
`roles`) are trusted once the signature validates. Provisioning rows for
dev identities is handled by `app.db.seed` / the dev-token endpoint.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import NAMESPACE_URL, UUID, uuid5

import jwt
from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings

_DEV_ORG_ID = uuid5(NAMESPACE_URL, "workos-ai:local-dev-organization")
_DEV_USER_ID = uuid5(NAMESPACE_URL, "workos-ai:local-dev-user")
_DEV_EMAIL = "local-dev@workos.local"

_UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


@dataclass(frozen=True, slots=True)
class Identity:
    """The authenticated principal."""

    subject: str
    roles: tuple[str, ...] = ()
    org_id: UUID | None = None
    user_id: UUID | None = None
    email: str | None = None


def get_current_identity() -> Identity:
    """Return the deterministic local-dev identity (no authentication).

    Kept as the fastest dependency/override seam for tests and as the
    dev-fallback identity; the request-aware path is
    `get_current_identity_dependency`.
    """
    return Identity(
        subject="local-dev-user",
        org_id=_DEV_ORG_ID,
        user_id=_DEV_USER_ID,
        email=_DEV_EMAIL,
    )


class BaseAuthProvider(ABC):
    """Interface for authentication providers."""

    @abstractmethod
    def authenticate(self, authorization: str | None) -> Identity:
        """Authenticate an `Authorization` header value into an Identity.

        Implementations raise HTTP 401 for missing/invalid credentials.
        """


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers=_UNAUTHORIZED_HEADERS,
    )


def _parse_uuid_claim(value: object, claim: str) -> UUID:
    if not isinstance(value, str):
        raise _unauthorized(f"Invalid '{claim}' claim.")
    try:
        return UUID(value)
    except ValueError as exc:
        raise _unauthorized(f"Invalid '{claim}' claim.") from exc


class JWTAuthProvider(BaseAuthProvider):
    """Authenticates `Authorization: Bearer <jwt>` tokens via PyJWT."""

    def __init__(self, secret_key: str, algorithm: str = "HS256") -> None:
        self._secret_key = secret_key
        self._algorithm = algorithm

    def authenticate(self, authorization: str | None) -> Identity:
        """Decode and validate a Bearer JWT into an `Identity`."""
        if authorization is None:
            raise _unauthorized("Missing Authorization header.")

        parts = authorization.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise _unauthorized(
                "Invalid Authorization header; expected 'Bearer <token>'."
            )

        try:
            claims = jwt.decode(
                parts[1],
                self._secret_key,
                algorithms=[self._algorithm],
            )
        except jwt.PyJWTError as exc:
            raise _unauthorized("Invalid or expired token.") from exc

        if "sub" not in claims:
            raise _unauthorized("Token is missing the 'sub' claim.")
        user_id = _parse_uuid_claim(claims["sub"], "sub")

        org_raw = claims.get("org_id")
        org_id = None if org_raw is None else _parse_uuid_claim(org_raw, "org_id")

        email_raw = claims.get("email")
        if email_raw is not None and not isinstance(email_raw, str):
            raise _unauthorized("Invalid 'email' claim.")
        email = email_raw

        roles_raw = claims.get("roles", [])
        if isinstance(roles_raw, str):
            roles = (roles_raw,) if roles_raw else ()
        elif isinstance(roles_raw, list) and all(
            isinstance(role, str) for role in roles_raw
        ):
            roles = tuple(roles_raw)
        else:
            raise _unauthorized("Invalid 'roles' claim.")

        return Identity(
            subject=email or str(user_id),
            roles=roles,
            org_id=org_id,
            user_id=user_id,
            email=email,
        )


def get_auth_provider(settings: Settings) -> BaseAuthProvider:
    """Create the configured authentication provider."""
    return JWTAuthProvider(settings.jwt_secret_key, settings.jwt_algorithm)


def get_current_identity_dependency(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    dev_identity: Annotated[Identity, Depends(get_current_identity)],
) -> Identity:
    """Resolve the caller identity for a request.

    Bearer tokens are always validated when present; the dev fallback is
    used only when no `Authorization` header was sent and the setting
    allows it.
    """
    authorization = request.headers.get("authorization")
    if authorization is not None:
        return get_auth_provider(settings).authenticate(authorization)
    if settings.allow_dev_fallback_identity:
        return dev_identity
    raise _unauthorized("Authentication required.")


def require_roles(*allowed_roles: str) -> Callable[..., Identity]:
    """Build a dependency requiring at least one of `allowed_roles`.

    `"admin"` bypasses the check. Lack of a matching role → HTTP 403.
    Usage: `identity: Annotated[Identity, Depends(require_roles("admin"))]`
    (or simply annotate the parameter with the returned dependency).
    """

    def _require_roles(identity: CurrentIdentity) -> Identity:
        if (
            not allowed_roles
            or "admin" in identity.roles
            or set(allowed_roles) & set(identity.roles)
        ):
            return identity
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Requires one of the following roles: {', '.join(allowed_roles)}."
            ),
        )

    return _require_roles


# Convenience alias for route signatures:
#   def some_route(identity: CurrentIdentity) -> ...
CurrentIdentity = Annotated[Identity, Depends(get_current_identity_dependency)]
