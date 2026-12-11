"""SQLAlchemy models.

Importing this package registers every model on `Base.metadata`
(required for Alembic autogeneration / target metadata).
"""

from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.organization import Organization
from app.models.user import User

__all__ = ["AuditLog", "Document", "DocumentChunk", "Organization", "User"]
