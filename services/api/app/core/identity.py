"""Identity abstraction (Phase 0 placeholder).

The interface is designed now so routes can depend on `Identity` from the
start, but **no authentication is performed**: `get_current_identity`
returns a fixed local-development identity and does not verify any
credential. A real provider will replace this in a later phase without
changing route signatures.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends


@dataclass(frozen=True, slots=True)
class Identity:
    """The authenticated principal, once authentication exists."""

    subject: str
    roles: tuple[str, ...] = ()


def get_current_identity() -> Identity:
    """Phase 0 placeholder dependency — performs no authentication."""
    return Identity(subject="local-dev-user")


# Convenience alias for route signatures:
#   def some_route(identity: CurrentIdentity) -> ...
CurrentIdentity = Annotated[Identity, Depends(get_current_identity)]
