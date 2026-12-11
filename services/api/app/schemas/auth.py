"""Authentication API request/response schemas."""

from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class MeResponse(BaseModel):
    """Current caller identity returned by `GET /auth/me`."""

    user_id: UUID | None = None
    org_id: UUID | None = None
    email: str | None = None
    roles: list[str] = Field(default_factory=list)


class DevTokenRequest(BaseModel):
    """Dev-token minting request (development environments only)."""

    email: str = Field(min_length=3)
    roles: list[str] = Field(default_factory=list)
    org_id: UUID | None = None
    user_id: UUID | None = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip()
        if "@" not in cleaned or "." not in cleaned.rsplit("@", 1)[-1]:
            raise ValueError("email must be a valid email address")
        return cleaned


class DevTokenResponse(BaseModel):
    """Signed JWT returned by `POST /auth/dev-token`."""

    access_token: str
    token_type: str = "bearer"
    user_id: UUID
    org_id: UUID
    email: str
    roles: list[str] = Field(default_factory=list)
