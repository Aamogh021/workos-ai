"""Authentication status + development-token endpoints.

`GET /auth/me` reflects the identity resolved by `CurrentIdentity`
(JWT claims when a Bearer token is supplied, dev fallback otherwise).
`POST /auth/dev-token` exists only in development: it upserts the demo
user and returns a signed JWT so frontends/extensions can switch roles
without a real identity provider.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import NAMESPACE_URL, uuid4, uuid5

import jwt
from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.identity import CurrentIdentity, get_current_identity
from app.db.session import get_session
from app.models.organization import Organization
from app.models.user import User
from app.schemas.auth import DevTokenRequest, DevTokenResponse, MeResponse

router = APIRouter(prefix="/auth", tags=["auth"])

_DEV_TOKEN_TTL = timedelta(hours=24)


@router.get("/me", response_model=MeResponse)
async def get_me(identity: CurrentIdentity) -> MeResponse:
    """Return the current caller's identity."""
    return MeResponse(
        user_id=identity.user_id,
        org_id=identity.org_id,
        email=identity.email,
        roles=list(identity.roles),
    )


@router.post("/dev-token", response_model=DevTokenResponse)
async def create_dev_token(
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    payload: Annotated[DevTokenRequest, Body(embed=False)],
) -> DevTokenResponse:
    """Mint a dev JWT for the requested demo user (development only)."""
    if settings.app_env.strip().lower() != "development":
        raise HTTPException(status_code=404, detail="Not Found")

    dev_identity = get_current_identity()
    org_id = payload.org_id or dev_identity.org_id or uuid4()
    requested_user_id = payload.user_id or uuid5(
        NAMESPACE_URL, f"workos-ai:dev-token:{org_id}:{payload.email.lower()}"
    )
    primary_role = payload.roles[0] if payload.roles else "member"

    result = await session.execute(
        select(User).where(User.org_id == org_id, User.email == payload.email)
    )
    user = result.scalar_one_or_none()

    try:
        if user is None:
            organization = await session.get(Organization, org_id)
            if organization is None:
                session.add(
                    Organization(
                        id=org_id,
                        name="Dev Organization",
                        slug=f"dev-{str(org_id)[:8]}",
                    )
                )
            user = User(
                id=requested_user_id,
                org_id=org_id,
                email=payload.email,
                role=primary_role,
                is_active=True,
            )
            session.add(user)
        elif payload.roles:
            user.role = primary_role

        await session.commit()
    except Exception:
        await session.rollback()
        raise

    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(user.id),
            "org_id": str(org_id),
            "email": payload.email,
            "roles": payload.roles,
            "iat": now,
            "exp": now + _DEV_TOKEN_TTL,
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )

    return DevTokenResponse(
        access_token=token,
        token_type="bearer",
        user_id=user.id,
        org_id=org_id,
        email=payload.email,
        roles=payload.roles,
    )
