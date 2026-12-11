"""Agent chat request schema."""

from pydantic import BaseModel, Field, field_validator


class AgentChatRequest(BaseModel):
    """Chat request routed to a specialist agent."""

    message: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)

    @field_validator("message")
    @classmethod
    def strip_message(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("message must not be empty")
        return stripped
