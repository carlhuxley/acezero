# SPDX-FileCopyrightText: 2025 Carl Huxley
# SPDX-License-Identifier: Apache-2.0

"""
ACEZero Configuration Settings
"""
from functools import lru_cache
from typing import Literal

from pydantic import Field, RedisDsn, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from acezero.config.paths import ace_home

# ACE's home (acezero/config/paths.py): the checkout in a source tree,
# ~/.acezero when installed, or ACE_HOME.
ACE_ROOT = ace_home()

# Load .env from ACE's home, not the current working directory
ACE_ENV_FILE = ACE_ROOT / ".env"


class Settings(BaseSettings):
    """Application settings loaded from ACE's .env file, not the project's"""

    model_config = SettingsConfigDict(
        env_file=str(ACE_ENV_FILE) if ACE_ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="allow",
    )

    # Environment
    env: Literal["development", "staging", "production"] = "development"
    debug: bool = False

    # API Configuration
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_workers: int = 4
    api_title: str = "ACEZero API"
    api_version: str = "0.1.0"
    api_description: str = "Agentic Context Engineering for Production LLM Applications"

    # Database — accepts any SQLAlchemy URL (postgresql+asyncpg, sqlite, etc.)
    database_url: str = Field(
        default="postgresql+asyncpg://ace_user:ace_password@localhost:5432/acezero"
    )
    database_pool_size: int = 20
    database_max_overflow: int = 10
    database_echo: bool = False

    # Redis
    redis_url: RedisDsn = Field(default="redis://localhost:6379/0")
    redis_max_connections: int = 50

    # JWT Authentication
    jwt_secret_key: str = "your-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 1440  # 24 hours

    # LLM Providers
    # Ollama (local - open-source models)
    ollama_base_url: str = "http://localhost:11434"
    ollama_default_model: str = "qwen3-coder:30b"

    # DeepSeek API (MIT license)
    deepseek_api_key: str | None = None
    deepseek_default_model: str = "deepseek-chat"

    # Together AI (open-source models)
    togetherai_api_key: str | None = None
    togetherai_default_model: str = "Qwen/Qwen3-Coder-480B-A35B-Instruct-FP8"

    # OpenRouter (access to many models, including free tiers)
    openrouter_api_key: str | None = None
    openrouter_default_model: str = "qwen/qwen3-coder:free"

    # OpenAI
    openai_api_key: str | None = None
    openai_default_model: str = "gpt-4o-mini"

    # Anthropic
    anthropic_api_key: str | None = None
    anthropic_default_model: str = "claude-sonnet-4-20250514"

    default_llm_provider: Literal["ollama", "vllm", "deepseek", "togetherai", "openrouter", "openai", "anthropic"] = "ollama"

    # Embedding Configuration
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_device: Literal["cpu", "cuda", "mps"] = "cpu"
    embedding_batch_size: int = 32

    # Playbook Storage
    playbook_storage: Literal["file", "postgres"] = "file"
    # File-based storage directory; None means <ACE home>/data/playbooks
    # (acezero/config/paths.py), the store the `ace` CLI uses.
    playbook_storage_path: str | None = None

    # ACE Core Configuration - Retrieval
    retrieval_top_k: int = 20
    retrieval_similarity_threshold: float = 0.7
    # CGR3's semantic floor (#100). Its score is 0.6*cosine + 0.3*keyword +
    # 0.1*helpful-ratio, so 0.7 needs near-duplicate text: on this repo's
    # playbook the best on-topic match for a scenario scored ~0.43 (median)
    # and none reached 0.7. Hits >= 0.4 read as relevant; top_k caps the rest.
    cgr3_similarity_floor: float = 0.4
    deduplication_similarity_threshold: float = 0.85
    # features/lesson_memory.feature: a learned lesson this close to a
    # deprecated one is suppressed. Distinct live rules reach 0.75 in at
    # most 0.2% of pairs per section (measured 2026-11-02).
    tombstone_similarity_threshold: float = 0.75

    # Cross-Model Learning
    retrieval_mode: Literal["model_specific", "cross_model_hybrid"] = "model_specific"
    cross_model_weight: float = 0.5  # Weight for bullets from other models (0.0 to 1.0)

    # ACE Core Configuration - Reflection
    max_refinement_rounds: int = 3
    enable_iterative_reflection: bool = True

    # ACE Core Configuration - Curation
    token_budget_per_section: int = 10000
    enable_redundancy_checking: bool = True

    # Performance & Reliability
    checkpoint_frequency: int = 50
    regression_threshold: float = 0.05
    enable_auto_rollback: bool = True
    regression_window_recent: int = 20
    regression_window_baseline: int = 50

    # Adaptation Mode
    adaptation_mode: Literal["offline", "online", "hybrid"] = "hybrid"
    max_epochs: int = 5
    batch_size: int = 1

    # Monitoring
    enable_prometheus_metrics: bool = True
    prometheus_port: int = 9090
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "text"] = "json"

    # Live dashboard (`ace dashboard` / `ace tdd --watch`) -- fire-and-forget
    # UDP broadcasting over .ace/events.sock, acezero/ui/broadcaster.py. An
    # explicit kill switch independent of whether a dashboard happens to be
    # listening (broadcasting is already a no-op with none listening).
    enable_event_broadcasting: bool = True

    # Storage & Retention
    experiment_log_retention_days: int = 365
    checkpoint_retention_count: int = 50
    enable_log_compression: bool = True

    # Rate Limiting
    rate_limit_per_minute: int = 100
    rate_limit_burst: int = 20

    # CORS
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8000"]
    cors_allow_credentials: bool = True

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        return str(v)

    @field_validator("redis_url")
    @classmethod
    def validate_redis_url(cls, v: RedisDsn) -> str:
        """Convert RedisDsn to string"""
        return str(v)

    @model_validator(mode="after")
    def validate_cors_config(self) -> "Settings":
        """Reject wildcard origins combined with allow_credentials.

        Browsers already reject this combination per the CORS spec, but not
        every client is a browser — fail fast at settings-construction time
        rather than rely on that as the only safeguard (acezero-3ig).
        """
        if self.cors_allow_credentials and "*" in self.cors_origins:
            raise ValueError(
                "cors_allow_credentials=True cannot be combined with a wildcard "
                "cors_origins — set explicit allowed origins or disable credentials."
            )
        return self

    @property
    def is_development(self) -> bool:
        """Check if running in development mode"""
        return self.env == "development"

    @property
    def is_production(self) -> bool:
        """Check if running in production mode"""
        return self.env == "production"

    @property
    def default_provider(self) -> str:
        """Alias for default_llm_provider for backward compatibility"""
        return self.default_llm_provider

    @property
    def default_model_id(self) -> str:
        """Get the default model ID based on the default provider"""
        provider_model_map = {
            "ollama": self.ollama_default_model,
            "deepseek": self.deepseek_default_model,
            "togetherai": self.togetherai_default_model,
            "openrouter": self.openrouter_default_model,
            "openai": self.openai_default_model,
            "anthropic": self.anthropic_default_model,
        }
        return provider_model_map.get(self.default_llm_provider, self.ollama_default_model)


@lru_cache
def get_settings() -> Settings:
    """
    Get cached settings instance.
    Using lru_cache ensures settings are loaded only once.
    """
    return Settings()


# Convenience export
settings = get_settings()
