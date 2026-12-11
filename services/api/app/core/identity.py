"""Identity abstraction (placeholder — no authentication yet).

The interface is designed so routes can depend on `Identity` from the
start. **No authentication is performed**: `get_current_identity` returns
a fixed local-development identity with deterministic dev organization
and user IDs. A real provider will replace this in a later phase without
changing route signatures.

Note: the stub IDs are not provisioned rows in Postgres. A later auth /
seeding step must create the corresponding `Organization`/`User` rows
before live ingestion against a real database can satisfy foreign keys.
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import Depends

_DEV_ORG_ID = uuid5(NAMESPACE_URL, "workos-ai:local-dev-organization")
_DEV_USER_ID = uuid5(NAMESPACE_URL, "workos-ai:local-dev-user")


@dataclass(frozen=True, slots=True)
class Identity:
    """The authenticated principal, once authentication exists."""

    subject: str
    roles: tuple[str, ...] = ()
    org_id: UUID | None = None
    user_id: UUID | None = None


def get_current_identity() -> Identity:
    """Phase 0/2 placeholder dependency — performs no authentication."""
    return Identity(
        subject="local-dev-user",
        org_id=_DEV_ORG_ID,
        user_id=_DEV_USER_ID,
    )


# Convenience alias for route signatures:
#   def some_route(identity: CurrentIdentity) -> ...
CurrentIdentity = Annotated[Identity, Depends(get_current_identity)]
