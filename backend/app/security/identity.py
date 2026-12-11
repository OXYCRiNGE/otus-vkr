from pydantic import BaseModel, ConfigDict, Field


class AuthenticatedIdentity(BaseModel):
    """Verified OIDC identity, not a grant of project permissions."""

    model_config = ConfigDict(frozen=True)
    issuer: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    username: str | None = None
