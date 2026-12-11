"""Idempotent dev seed for the placeholder identity's org/user rows.

The authentication stub in `app.core.identity` uses deterministic
organization/user IDs that do not exist in Postgres by default, so live
ingestion/retrieval would fail foreign-key checks. This helper upserts
exactly those rows (matched by primary key), making repeated runs safe:

    uv run python -m app.db.seed
"""

import asyncio

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.identity import Identity, get_current_identity
from app.db.session import async_session_maker
from app.models.organization import Organization
from app.models.user import User

DEV_ORG_NAME = "Local Dev Organization"
DEV_ORG_SLUG = "local-dev"
DEV_USER_EMAIL = "local-dev@workos.local"
DEV_USER_FULL_NAME = "Local Developer"
DEV_USER_ROLE = "member"


async def seed_dev_principal(session: AsyncSession) -> Identity:
    """Upsert the stub identity's organization and user; return the identity."""
    identity = get_current_identity()
    if identity.org_id is None or identity.user_id is None:
        raise RuntimeError("Stub identity must define org_id and user_id to seed.")

    org_insert = (
        insert(Organization)
        .values(id=identity.org_id, name=DEV_ORG_NAME, slug=DEV_ORG_SLUG)
        .on_conflict_do_update(
            index_elements=["id"],
            set_={"name": DEV_ORG_NAME, "slug": DEV_ORG_SLUG},
        )
    )
    await session.execute(org_insert)

    user_insert = (
        insert(User)
        .values(
            id=identity.user_id,
            org_id=identity.org_id,
            email=DEV_USER_EMAIL,
            full_name=DEV_USER_FULL_NAME,
            role=DEV_USER_ROLE,
            is_active=True,
        )
        .on_conflict_do_update(
            index_elements=["id"],
            set_={
                "org_id": identity.org_id,
                "email": DEV_USER_EMAIL,
                "full_name": DEV_USER_FULL_NAME,
                "role": DEV_USER_ROLE,
                "is_active": True,
            },
        )
    )
    await session.execute(user_insert)

    await session.commit()
    return identity


async def main() -> None:
    """Seed the dev principal using the application session factory."""
    async with async_session_maker() as session:
        identity = await seed_dev_principal(session)
    print(f"Seeded dev organization {identity.org_id} and user {identity.user_id}")


if __name__ == "__main__":
    asyncio.run(main())
