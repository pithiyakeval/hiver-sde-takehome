from functools import lru_cache
import os
import json
from datetime import datetime, timezone
from typing import Literal
from pydantic import AliasChoices, Field, SecretStr

from pydantic_settings import BaseSettings, SettingsConfigDict

from src.generation.config import client_host


class Settings(BaseSettings):
    app_name: str = "AI Support Operations API"
    app_version: str = "1.0.0"
    environment: Literal["development", "test", "production"] = Field(default="development", validation_alias=AliasChoices("APP_ENV", "ENVIRONMENT"))
    database_url: str = "sqlite:///./support.db"
    api_key: str | None = None
    operator_keys_json: str | None = None
    demo_mode: bool = True
    retrieval_data_path: str = "data/processed/retrieval_pairs_safe.csv"
    ollama_host: str = "http://127.0.0.1:11434"
    ollama_model: str = "ministral-3:3b"
    model_provider: Literal["ollama", "openai_compatible", "bedrock"] = Field(default="ollama", validation_alias=AliasChoices("LLM_PROVIDER", "MODEL_PROVIDER"))
    aws_region: str = "ap-south-1"
    bedrock_model_id: str = "openai.gpt-oss-20b-1:0"
    llm_max_calls_per_case: int = Field(default=4, ge=1, le=12)
    llm_daily_request_limit: int = Field(default=100, ge=1, le=10000)
    hosted_base_url: str | None = None
    hosted_api_key: SecretStr | None = None
    hosted_model: str | None = None
    hosted_json_mode: bool = True
    inference_timeout_seconds: float = Field(default=30.0, ge=2.0, le=120.0, validation_alias=AliasChoices("LLM_TIMEOUT_SECONDS", "INFERENCE_TIMEOUT_SECONDS"))
    inference_concurrency: int = Field(default=2, ge=1, le=16)
    inference_max_tokens: int = Field(default=320, ge=16, le=1024, validation_alias=AliasChoices("LLM_MAX_OUTPUT_TOKENS", "INFERENCE_MAX_TOKENS"))
    analysis_rate_limit_per_minute: int = Field(default=10, ge=1, le=120)

    api_prefix: str = "/api/v1"

    def model_post_init(self, __context) -> None:
        self.ollama_host = client_host(self.ollama_host)
        if self.model_provider == "bedrock":
            if not self.aws_region or not self.bedrock_model_id:
                raise ValueError("AWS_REGION and BEDROCK_MODEL_ID are required for Bedrock")
        if self.model_provider == "openai_compatible":
            if not self.hosted_base_url or not self.hosted_base_url.startswith("https://"):
                raise ValueError("HOSTED_BASE_URL must use HTTPS")
            if not self.hosted_api_key or not self.hosted_api_key.get_secret_value():
                raise ValueError("HOSTED_API_KEY is required for the hosted provider")
            if not self.hosted_model:
                raise ValueError("HOSTED_MODEL is required for the hosted provider")
        if self.environment == "production":
            if not self.operator_keys_json:
                raise ValueError("OPERATOR_KEYS_JSON is required in production")
            if not self.api_key or len(self.api_key) < 32:
                raise ValueError("API_KEY must be set to at least 32 characters in production")
            if self.database_url.startswith("sqlite"):
                raise ValueError("DATABASE_URL must use a managed database in production")
            if not self.demo_mode and self.model_provider == "ollama" and ("localhost" in self.ollama_host or "127.0.0.1" in self.ollama_host):
                raise ValueError("OLLAMA_HOST must be reachable from the cloud service in production")
        if self.operator_keys_json:
            try:
                identities = json.loads(self.operator_keys_json)
                if not isinstance(identities, list) or not identities:
                    raise ValueError
                for item in identities:
                    if not all(isinstance(item.get(name), str) and item[name] for name in ("id", "workspace_id", "sha256")) or len(item["sha256"]) != 64:
                        raise ValueError
                    if self.environment == "production" and ("role" not in item or "not_after" not in item):
                        raise ValueError
                    if item.get("role", "reviewer") not in {"viewer", "reviewer", "admin"}:
                        raise ValueError
                    if item.get("not_after"):
                        deadline = datetime.fromisoformat(item["not_after"].replace("Z", "+00:00"))
                        if deadline.tzinfo is None:
                            raise ValueError
                        deadline.astimezone(timezone.utc)
            except (ValueError, TypeError, AttributeError) as exc:
                raise ValueError("OPERATOR_KEYS_JSON must list id, workspace_id and sha256") from exc

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url.startswith("postgres://"):
            return "postgresql+psycopg://" + self.database_url[len("postgres://"):]
        if self.database_url.startswith("postgresql://"):
            return "postgresql+psycopg://" + self.database_url[len("postgresql://"):]
        return self.database_url

    @property
    def retrieval_path(self) -> str:
        configured = os.getenv("RETRIEVAL_DATA_PATH", self.retrieval_data_path)
        return "demo/synthetic_retrieval.csv" if self.demo_mode and configured == "data/processed/retrieval_pairs_safe.csv" else configured

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
