from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

# LangChain provider ids (`init_chat_model(model_provider=...)`) the chat can run on. Adding a
# vendor = install its `langchain-*` package and add its id here (plus whether it needs a key).
CHAT_PROVIDERS_NEEDING_API_KEY: dict[str, bool] = {
    "ollama": False,
    "anthropic": True,
    "openai": True,
    "google_genai": True,
}


class Settings(BaseSettings):
    # hide_input_in_errors: a validation error must never echo raw env values (e.g. CHAT_API_KEY).
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE, env_file_encoding="utf-8", hide_input_in_errors=True
    )

    database_url: str
    uploads_dir: Path = Path("uploads")
    session_cookie_name: str = "session_id"
    session_expire_minutes: int = 10080
    cookie_secure: bool = False
    frontend_origin: str = "http://localhost:5173"
    qdrant_url: str
    ollama_url: str
    ollama_embedding_model: str = "embeddinggemma:300m"
    embedding_chunk_size: int = 550
    embedding_chunk_overlap: int = 120
    retrieval_top_k: int = 5
    chat_context_turns: int = 3
    embedding_job_max_attempts: int = 3
    embedding_job_poll_interval_seconds: float = 2.0
    chat_provider: str = "ollama"
    chat_model: str = "gemma4:e2b-it-qat"
    chat_temperature: float = 0.3
    chat_api_key: SecretStr | None = None
    chat_tool_max_iterations: int = 4
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str
    smtp_from_name: str
    smtp_use_tls: bool = False
    email_verification_token_expire_minutes: int = 1440
    password_reset_token_expire_minutes: int = 30
    resend_verification_cooldown_seconds: int = 60
    password_reset_request_cooldown_seconds: int = 60
    email_code_length: int = 8
    email_code_max_attempts: int = 5
    otel_exporter_otlp_endpoint: str = "http://alloy:4317"
    otel_traces_sampler_ratio: float = 1.0
    worker_metrics_port: int = 9101
    prometheus_retention: str = "15d"
    loki_retention_period: str = "168h"
    tempo_retention: str = "336h"

    @model_validator(mode="after")
    def _check_chat_provider(self) -> "Settings":
        if self.chat_provider not in CHAT_PROVIDERS_NEEDING_API_KEY:
            supported = ", ".join(CHAT_PROVIDERS_NEEDING_API_KEY)
            raise ValueError(
                f"Unsupported CHAT_PROVIDER '{self.chat_provider}'. Supported: {supported}."
            )
        needs_key = CHAT_PROVIDERS_NEEDING_API_KEY[self.chat_provider]
        if needs_key and not (self.chat_api_key and self.chat_api_key.get_secret_value()):
            raise ValueError(f"CHAT_API_KEY is required when CHAT_PROVIDER={self.chat_provider}.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
