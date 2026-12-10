"""prompt-service click entry point."""

import os

import click
import uvicorn

from prompt_service.settings import Settings


def run(host: str, port: int, workers: int) -> None:
    uvicorn.run(
        "prompt_service.app:create_app",
        factory=True,
        host=host,
        port=port,
        workers=workers,
        log_level="info",
    )


@click.command()
@click.option(
    "--host",
    default=None,
    envvar="PROMPT_SERVICE_HOST",
    help="Bind host (default from config).",
)
@click.option(
    "--port",
    default=None,
    type=int,
    envvar="PROMPT_SERVICE_PORT",
    help="Bind port (default from config).",
)
@click.option(
    "--workers",
    default=None,
    type=click.IntRange(1),
    envvar="PROMPT_SERVICE_WORKERS",
    help="Uvicorn workers (default from config).",
)
@click.option(
    "--max-inflight",
    default=None,
    type=click.IntRange(1),
    envvar="PROMPT_SERVICE_MAX_INFLIGHT",
    help="Max in-flight enhance calls per worker (default from config).",
)
@click.option(
    "--config",
    default=None,
    envvar="CONFIG_PATH",
    help="Path to the JSON config file (default: config/configure.json).",
)
@click.option(
    "--llm-provider",
    default=None,
    envvar="PROMPT_SERVICE_LLM_PROVIDER",
    help="LLM provider (default from config).",
)
@click.option(
    "--llm-base-url",
    default=None,
    envvar="PROMPT_SERVICE_LLM_BASE_URL",
    help="LLM base URL (default from config).",
)
@click.option(
    "--llm-api-key",
    default=None,
    envvar="PROMPT_SERVICE_LLM_API_KEY",
    help="LLM API key (default from config).",
)
@click.option(
    "--llm-model",
    default=None,
    envvar="PROMPT_SERVICE_LLM_MODEL",
    help="LLM model (default from config).",
)
@click.option(
    "--llm-session-id",
    default=None,
    envvar="PROMPT_SERVICE_LLM_SESSION_ID",
    help="LLM session id (default from config).",
)
@click.option(
    "--llm-temperature",
    default=None,
    type=float,
    envvar="PROMPT_SERVICE_LLM_TEMPERATURE",
    help="LLM temperature (default from config).",
)
@click.option(
    "--llm-top-p",
    default=None,
    type=float,
    envvar="PROMPT_SERVICE_LLM_TOP_P",
    help="LLM top-p (default from config).",
)
@click.option(
    "--llm-top-k",
    default=None,
    type=click.IntRange(1),
    envvar="PROMPT_SERVICE_LLM_TOP_K",
    help="LLM top-k (default from config).",
)
@click.option(
    "--llm-reasoning-effort",
    default=None,
    envvar="PROMPT_SERVICE_LLM_REASONING_EFFORT",
    help="LLM reasoning effort: none|minimal|low|medium|high|xhigh|max (default from config).",
)
@click.option(
    "--llm-response-format",
    default=None,
    type=click.Choice(["json_object", "off"]),
    envvar="PROMPT_SERVICE_LLM_RESPONSE_FORMAT",
    help="LLM response_format: json_object requests valid JSON, off omits the param (default from config).",
)
@click.option(
    "--llm-timeout",
    default=None,
    type=int,
    envvar="PROMPT_SERVICE_LLM_TIMEOUT",
    help="LLM timeout in seconds (default from config).",
)
@click.option(
    "--llm-max-concurrency",
    default=None,
    type=click.IntRange(1),
    envvar="PROMPT_SERVICE_LLM_MAX_CONCURRENCY",
    help="Max concurrent LLM calls (default from config).",
)
def main(
    host: str | None,
    port: int | None,
    workers: int | None,
    max_inflight: int | None,
    config: str | None,
    llm_provider: str | None,
    llm_base_url: str | None,
    llm_api_key: str | None,
    llm_model: str | None,
    llm_session_id: str | None,
    llm_temperature: float | None,
    llm_top_p: float | None,
    llm_top_k: int | None,
    llm_reasoning_effort: str | None,
    llm_response_format: str | None,
    llm_timeout: int | None,
    llm_max_concurrency: int | None,
) -> None:
    # Only explicitly provided values (flag or env) reach the environment, so
    # config/configure.json literal defaults stay effective when no flag is given.
    if host is not None:
        os.environ["PROMPT_SERVICE_HOST"] = host
    if port is not None:
        os.environ["PROMPT_SERVICE_PORT"] = str(port)
    if workers is not None:
        os.environ["PROMPT_SERVICE_WORKERS"] = str(workers)
    if max_inflight is not None:
        os.environ["PROMPT_SERVICE_MAX_INFLIGHT"] = str(max_inflight)
    if config is not None:
        os.environ["CONFIG_PATH"] = config
    if llm_provider is not None:
        os.environ["PROMPT_SERVICE_LLM_PROVIDER"] = llm_provider
    if llm_base_url is not None:
        os.environ["PROMPT_SERVICE_LLM_BASE_URL"] = llm_base_url
    if llm_api_key is not None:
        os.environ["PROMPT_SERVICE_LLM_API_KEY"] = llm_api_key
    if llm_model is not None:
        os.environ["PROMPT_SERVICE_LLM_MODEL"] = llm_model
    if llm_session_id is not None:
        os.environ["PROMPT_SERVICE_LLM_SESSION_ID"] = llm_session_id
    if llm_temperature is not None:
        os.environ["PROMPT_SERVICE_LLM_TEMPERATURE"] = str(llm_temperature)
    if llm_top_p is not None:
        os.environ["PROMPT_SERVICE_LLM_TOP_P"] = str(llm_top_p)
    if llm_top_k is not None:
        os.environ["PROMPT_SERVICE_LLM_TOP_K"] = str(llm_top_k)
    if llm_reasoning_effort is not None:
        os.environ["PROMPT_SERVICE_LLM_REASONING_EFFORT"] = llm_reasoning_effort
    if llm_response_format is not None:
        os.environ["PROMPT_SERVICE_LLM_RESPONSE_FORMAT"] = llm_response_format
    if llm_timeout is not None:
        os.environ["PROMPT_SERVICE_LLM_TIMEOUT"] = str(llm_timeout)
    if llm_max_concurrency is not None:
        os.environ["PROMPT_SERVICE_LLM_MAX_CONCURRENCY"] = str(llm_max_concurrency)
    settings = Settings.from_env()
    run(settings.host, settings.port, settings.workers)
