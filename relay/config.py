"""Settings from environment variables (see .env.example)."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://relay:relay@postgres:5432/relay"
    test_database_url: str = "postgresql+psycopg://relay:relay@postgres:5432/relay_test"
    relay_api_token: SecretStr = SecretStr("relay-demo-token")
    mock_world_url: str = "http://mockworld:9210"
    url_rewrites: str = "http://localhost:9210=>http://mockworld:9210"
    http_timeout_seconds: float = 10
    retry_max_attempts: int = 5
    retry_base_seconds: float = 2
    retry_max_seconds: float = 30
    worker_poll_seconds: float = 0.5
    lease_seconds: int = 120
    ai_provider: str = "fake"
    ai_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    ai_api_key: SecretStr = SecretStr("")
    ai_model: str = ""
    ai_timeout_seconds: float = 30
    approval_decider: str = "demo-approver"

    @property
    def url_rewrite_pairs(self) -> list[tuple[str, str]]:
        pairs = []
        for item in self.url_rewrites.split(","):
            if "=>" in item:
                src, dst = item.split("=>", 1)
                pairs.append((src.strip(), dst.strip()))
        return pairs


@lru_cache
def get_settings() -> Settings:
    return Settings()
