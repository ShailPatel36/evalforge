from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EVALFORGE_", env_file=("../.env", ".env"), extra="ignore", populate_by_name=True
    )

    database_url: str = "postgresql+psycopg://evalforge:evalforge@127.0.0.1:5435/evalforge"
    redis_url: str = "redis://127.0.0.1:6380/0"
    admin_key: SecretStr = SecretStr("")

    llm_provider: str = "mock"
    gemini_model: str = "gemini-3.5-flash-lite"
    llm_rpm: int = 10
    llm_rpd: int = 20
    google_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="GOOGLE_API_KEY")

    # Hosts a REST adapter may call, and Python targets ("package.module:function") a worker may load.
    rest_allowed_hosts: list[str] = []
    callable_allowlist: list[str] = []

    # Your own evaluators ("package.module:Class"), loaded by the API and the worker.
    evaluator_allowlist: list[str] = []

    # The built dashboard. The default is frontend/dist in this repository, and in the Docker image.
    frontend_dist: Path = Path(__file__).resolve().parents[3] / "frontend" / "dist"


@lru_cache
def get_settings() -> Settings:
    return Settings()
