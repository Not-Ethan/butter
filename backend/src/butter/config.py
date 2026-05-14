from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(..., alias="DATABASE_URL")
    clerk_jwks_url: str = Field("", alias="CLERK_JWKS_URL")
    clerk_audience: str = Field("butter", alias="CLERK_AUDIENCE")
    anthropic_api_key: str = Field("", alias="ANTHROPIC_API_KEY")
    llm_model: str = Field("claude-sonnet-4-6", alias="LLM_MODEL")
    r2_access_key_id: str = Field("", alias="R2_ACCESS_KEY_ID")
    r2_secret_access_key: str = Field("", alias="R2_SECRET_ACCESS_KEY")
    r2_endpoint_url: str = Field("", alias="R2_ENDPOINT_URL")
    r2_bucket: str = Field("butter-artifacts", alias="R2_BUCKET")
    forms_dir: str = Field("forms", alias="FORMS_DIR")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
