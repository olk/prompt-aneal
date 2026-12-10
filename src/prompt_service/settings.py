"""prompt-service settings from config/configure.json (env fallback)."""

import os
from dataclasses import dataclass
from typing import Any

from prompt_service.config import ConfigManager


@dataclass(frozen=True)
class Settings:
    host: str = "0.0.0.0"
    port: int = 8000
    workers: int = 2
    max_inflight: int = 16
    llm_provider: str = "openai"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_session_id: str = ""
    llm_temperature: float = 0.1
    llm_top_p: float = 1.0
    llm_top_k: int = 20
    llm_reasoning_effort: str = ""
    llm_response_format: str = "json_object"
    llm_timeout: int = 45
    llm_max_concurrency: int = 8
    litellm_log_level: str = "WARNING"

    @property
    def inference_enabled(self) -> bool:
        # Model alone gates: litellm resolves the provider's default endpoint
        # when no base URL is configured.
        return bool(self.llm_model)

    @classmethod
    def from_env(cls) -> "Settings":
        try:
            raw = ConfigManager.load_config()
        except FileNotFoundError:
            return cls._from_env_only()
        gen: dict[str, Any] = raw["generator"]["config"]
        return cls(
            host=str(raw["host"]),
            port=int(raw["port"]),
            workers=int(raw["workers"]),
            max_inflight=int(raw["max_inflight"]),
            llm_provider=str(raw["generator"]["provider"]),
            llm_base_url=str(gen["base_url"]),
            llm_api_key=str(gen["api_key"]),
            llm_model=str(gen["model"]),
            llm_session_id=str(gen["session_id"]),
            llm_temperature=float(gen["temperature"]),
            llm_top_p=float(gen["top_p"]),
            llm_top_k=int(gen["top_k"]),
            llm_reasoning_effort=str(gen["reasoning_effort"]),
            llm_response_format=str(gen["response_format"]),
            llm_timeout=int(gen["timeout"]),
            llm_max_concurrency=int(gen["max_concurrency"]),
            litellm_log_level=str(raw["litellm_log_level"]),
        )

    @classmethod
    def _from_env_only(cls) -> "Settings":
        env = os.environ
        return cls(
            host=env.get("PROMPT_SERVICE_HOST", "0.0.0.0"),
            port=int(env.get("PROMPT_SERVICE_PORT", "8000")),
            workers=int(env.get("PROMPT_SERVICE_WORKERS", "2")),
            max_inflight=int(env.get("PROMPT_SERVICE_MAX_INFLIGHT", "16")),
            llm_provider=env.get("PROMPT_SERVICE_LLM_PROVIDER", "openai"),
            llm_base_url=env.get("PROMPT_SERVICE_LLM_BASE_URL", ""),
            llm_api_key=env.get("PROMPT_SERVICE_LLM_API_KEY", ""),
            llm_model=env.get("PROMPT_SERVICE_LLM_MODEL", ""),
            llm_session_id=env.get("PROMPT_SERVICE_LLM_SESSION_ID", ""),
            llm_temperature=float(env.get("PROMPT_SERVICE_LLM_TEMPERATURE", "0.1")),
            llm_top_p=float(env.get("PROMPT_SERVICE_LLM_TOP_P", "1.0")),
            llm_top_k=int(env.get("PROMPT_SERVICE_LLM_TOP_K", "20")),
            llm_reasoning_effort=env.get("PROMPT_SERVICE_LLM_REASONING_EFFORT", ""),
            llm_response_format=env.get(
                "PROMPT_SERVICE_LLM_RESPONSE_FORMAT", "json_object"
            ),
            llm_timeout=int(env.get("PROMPT_SERVICE_LLM_TIMEOUT", "45")),
            llm_max_concurrency=int(env.get("PROMPT_SERVICE_LLM_MAX_CONCURRENCY", "8")),
            litellm_log_level=env.get("PROMPT_SERVICE_LITELLM_LOG_LEVEL", "WARNING"),
        )
