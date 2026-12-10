"""prompt-service configuration: JSON file with {env:VAR:-default} expansion.

Resolution order for the config file path:
1. CONFIG_PATH environment variable (highest priority)
2. config_path parameter (if provided)
3. DEFAULT_CONFIG_PATH (config/configure.json, relative to the working directory)
"""

import json
import logging
import os
from typing import Any, ClassVar

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from prompt_service.config_expansion import expand_env_in_obj
from prompt_service.llm.port import REASONING_EFFORT_LEVELS, RESPONSE_FORMATS

ERROR_CONFIG_NOT_FOUND = "ERR_010"
ERROR_INVALID_CONFIG = "INVALID_CONFIG"

logger = logging.getLogger(__name__)


class GeneratorInnerConfig(BaseModel):
    """LLM provider configuration (consumed via the litellm SDK)."""

    model_config = ConfigDict(extra="forbid")

    model: str = ""
    base_url: str = ""
    api_key: str = ""
    #: Extra HTTP header value for the provider call (sent as
    #: ``x-opencode-session`` when set; empty = none).
    session_id: str = ""
    temperature: float = 0.1
    top_p: float = 1.0
    #: Retained for config-file compatibility with the sibling pattern-MCP
    #: servers; NOT forwarded to the provider (litellm rejects top_k on the
    #: openai/ provider path, and the OpenAI API has no such parameter).
    top_k: int = Field(default=20, ge=1)
    #: Thinking effort, forwarded as top-level ``reasoning_effort``; empty
    #: omits the param (provider default applies).
    reasoning_effort: str = ""

    @field_validator("reasoning_effort")
    @classmethod
    def _validate_reasoning_effort(cls, v: str) -> str:
        if v == "default":
            raise ValueError(
                "reasoning_effort='default' is a proxy-rounding spelling; "
                "leave empty to omit the param"
            )
        if v and v not in REASONING_EFFORT_LEVELS:
            raise ValueError(
                f"reasoning_effort must be one of "
                f"{sorted(REASONING_EFFORT_LEVELS)} or empty; got {v!r}"
            )
        return v

    #: Structured output for the inference call: ``json_object`` requests valid
    #: JSON, ``off`` omits ``response_format`` (for gateways that reject it).
    response_format: str = "json_object"

    @field_validator("response_format")
    @classmethod
    def _validate_response_format(cls, v: str) -> str:
        if v not in RESPONSE_FORMATS:
            raise ValueError(
                f"response_format must be one of {sorted(RESPONSE_FORMATS)}; got {v!r}"
            )
        return v

    timeout: int = Field(default=45, gt=0)
    max_concurrency: int = Field(default=8, ge=1)


class GeneratorConfig(BaseModel):
    """LLM provider selection plus per-provider configuration."""

    model_config = ConfigDict(extra="forbid")

    provider: str = "openai"
    config: GeneratorInnerConfig = Field(default_factory=GeneratorInnerConfig)


class ServerConfig(BaseModel):
    """Validated prompt-service configuration structure."""

    model_config = ConfigDict(extra="forbid")

    generator: GeneratorConfig = Field(default_factory=GeneratorConfig)
    host: str = "0.0.0.0"
    port: int = 8000
    workers: int = Field(default=2, ge=1)
    max_inflight: int = Field(default=16, ge=1)
    logging_level: str = "INFO"
    #: Log level applied to the litellm SDK and its transport loggers so
    #: DEBUG-level operation does not flood the log with prompt bodies.
    litellm_log_level: str = "WARNING"


class ConfigManager:
    """Loads config/configure.json with env-var expansion (cached)."""

    DEFAULT_CONFIG_PATH: str = "config/configure.json"

    _config: ClassVar[dict[str, Any] | None] = None

    @classmethod
    def clear_cache(cls) -> None:
        cls._config = None

    @classmethod
    def load_config(cls, config_path: str | None = None) -> dict[str, Any]:
        """Load, expand and validate the JSON configuration file.

        Raises:
            FileNotFoundError: If the configuration file does not exist.
            ValueError: If the file is not valid JSON.
            ValidationError: If the configuration structure is invalid.
        """
        if cls._config is not None:
            return cls._config

        load_dotenv()

        if os.environ.get("CONFIG_PATH"):
            resolved_path = os.environ["CONFIG_PATH"]
        elif config_path:
            resolved_path = config_path
        else:
            resolved_path = cls.DEFAULT_CONFIG_PATH

        expanded_path = os.path.expanduser(resolved_path)
        abs_path = os.path.abspath(expanded_path)

        if not os.path.exists(expanded_path):
            logger.error(
                "Configuration file not found",
                extra={"config_path": abs_path, "error_code": ERROR_CONFIG_NOT_FOUND},
            )
            raise FileNotFoundError(f"Configuration file not found at path: {abs_path}")

        try:
            with open(expanded_path, encoding="utf-8") as f:
                raw_config = json.load(f)
        except json.JSONDecodeError as e:
            logger.error(
                "Invalid JSON in configuration file",
                extra={
                    "config_path": abs_path,
                    "error_code": ERROR_INVALID_CONFIG,
                    "json_error": str(e),
                },
            )
            raise ValueError(f"Invalid JSON configuration: {e}") from e

        expanded_config = expand_env_in_obj(raw_config)

        try:
            validated_config = ServerConfig.model_validate(expanded_config)
        except ValidationError:
            logger.error(
                "Configuration structure invalid",
                extra={"config_path": abs_path, "error_code": ERROR_INVALID_CONFIG},
            )
            raise

        cls._config = validated_config.model_dump()

        logger.info(
            "Configuration loaded successfully", extra={"config_path": abs_path}
        )

        return cls._config
