"""Admin audit-log API.

Entries are strictly scoped to the caller's organization and restricted
to admin/executive roles via the `require_roles` dependency.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.identity import Identity, require_roles
from app.db.session import get_session
from app.models.audit_log import AuditLog
from app.schemas.audit import AuditLogResponse

router = APIRouter(prefix="/audit-logs", tags=["audit-logs"])


def _require_org_id(identity: Identity) -> UUID:
    if identity.org_id is None:
        raise HTTPException(
            status_code=503, detail="Caller organization is not configured"
        )
    return identity.org_id


@router.get("", response_model=list[AuditLogResponse])
async def list_audit_logs(
    session: Annotated[AsyncSession, Depends(get_session)],
    identity: Annotated[Identity, Depends(require_roles("admin", "executive"))],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    action: Annotated[str | None, Query()] = None,
) -> list[AuditLog]:
    """List the caller's organization audit logs, newest first."""
    org_id = _require_org_id(identity)

    statement = (
        select(AuditLog)
        .where(AuditLog.org_id == org_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset(offset)
        .limit(limit)
    )
    if action is not None:
        statement = statement.where(AuditLog.action == action)

    result = await session.execute(statement)
    return list(result.scalars().all())
