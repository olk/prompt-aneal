"""prompt-service FastAPI application."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from prompt_service.api.routes import build_router
from prompt_service.llm.litellm_inference import LiteLLMInference
from prompt_service.llm.port import NoopInference
from prompt_service.settings import Settings

# uvicorn only configures its own loggers: without a root handler the
# pipeline INFO records would never reach the container logs. Module level
# so it also runs in each spawned worker on import.
logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app; ``settings`` (default: read now, not at import) sizes the router and the LLM adapter."""
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "LLM startup configuration: litellm_provider=%s llm_base_url=%s llm_model=%s",
            settings.llm_provider,
            settings.llm_base_url,
            settings.llm_model,
        )
        if settings.inference_enabled:
            inference: LiteLLMInference | NoopInference = LiteLLMInference(
                settings.llm_base_url,
                settings.llm_api_key,
                settings.llm_model,
                settings.llm_timeout,
                settings.llm_max_concurrency,
                provider=settings.llm_provider,
                session_id=settings.llm_session_id,
                temperature=settings.llm_temperature,
                top_p=settings.llm_top_p,
                top_k=settings.llm_top_k,
                reasoning_effort=settings.llm_reasoning_effort,
                response_format=settings.llm_response_format,
                litellm_log_level=settings.litellm_log_level,
            )
        else:
            inference = NoopInference()
        app.state.settings = settings
        app.state.inference = inference
        yield
        await inference.aclose()

    app = FastAPI(title="prompt-service", version="0.1.0", lifespan=lifespan)
    app.include_router(build_router(settings.max_inflight), prefix="/api/v1")
    return app
