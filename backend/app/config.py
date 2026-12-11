from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration from environment; never from user or LLM input."""

    model_config = SettingsConfigDict(extra="ignore", case_sensitive=False)

    app_name: str = "DevKnowledge AI"
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "devknowledge"
    postgres_user: str = "devknowledge"
    postgres_password: SecretStr
    neo4j_uri: str = "bolt://neo4j:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr
    qdrant_url: str = "http://qdrant:6333"
    qdrant_collection: str = Field(default="knowledge_chunks_v1", pattern=r"^[A-Za-z0-9_-]{1,100}$")
    embedding_dimension: int = Field(default=768, ge=1, le=65536)
    qdrant_api_key: SecretStr
    oidc_issuer: str = "http://localhost:8080/realms/devknowledge"
    oidc_internal_url: str = "http://keycloak:8080/realms/devknowledge"
    oidc_audience: str = "devknowledge-api"
    dependency_timeout: int = Field(default=3, ge=1, le=15)
    originals_dir: str = "/app/originals"

    # Optional until model clients are implemented. No public API defaults.
    llm_base_url: str | None = None
    llm_model: str | None = None
    vlm_base_url: str | None = None
    vlm_model: str | None = None
    embedding_base_url: str | None = None
    embedding_model: str | None = None
    reranker_base_url: str | None = None
    reranker_model: str | None = None

    @field_validator("postgres_password", "neo4j_password", "qdrant_api_key")
    @classmethod
    def reject_placeholder(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if len(secret) < 12 or secret.upper().startswith("CHANGE_ME"):
            raise ValueError("Set a unique secret of at least 12 characters")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
