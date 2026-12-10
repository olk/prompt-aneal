"""LiteLLM inference adapter with circuit breaker."""

import json
import logging
import time
from pathlib import Path
from typing import Any, Final

import anyio
import litellm

from prompt_contracts.catalog import CATALOG
from prompt_contracts.requests import EnhanceRequest
from prompt_service.llm.port import (
    REASONING_EFFORT_LEVELS,
    RESPONSE_FORMATS,
    InferenceResult,
)

#: Enum vocabularies live in the static system prompt (cacheable prefix), not in each request.
ENUM_VALUES: Final = {
    name: [info.value for info in infos] for name, infos in CATALOG.items()
}
SYSTEM_PROMPT: Final = (
    Path(__file__).with_name("inference_prompt.md").read_text().rstrip("\n")
    + "\n\nEnum values (use these exact strings):\n"
    + json.dumps(ENUM_VALUES, ensure_ascii=False)
    + "\n"
)

logger = logging.getLogger(__name__)

#: Minimum recommended LLM timeout per effort level. Starting points only:
#: thinking tokens grow generation time monotonically, so effort above "none"
#: against the default 20 s timeout risks silent rule fallback on timeout.
REASONING_EFFORT_TIMEOUT_FLOORS: Final = {
    "minimal": 60,
    "low": 60,
    "medium": 120,
    "high": 120,
    "xhigh": 120,
    "max": 120,
}


def build_model_string(provider: str, model: str) -> str:
    """Build the litellm model string, never doubling a provider prefix."""
    suffix = model.split("/", 1)[1] if "/" in model else model
    return f"{provider}/{suffix}" if provider else suffix


class CircuitBreaker:
    def __init__(
        self, failure_threshold: int = 3, cooldown_seconds: float = 30.0
    ) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.failures = 0
        self.state = "closed"
        self.opened_at = 0.0

    def allow(self) -> bool:
        if self.state == "closed":
            return True
        if time.monotonic() - self.opened_at >= self.cooldown_seconds:
            self.state = "half_open"
            return True
        return False

    def record_success(self) -> None:
        self.state = "closed"
        self.failures = 0

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.state = "open"
            self.opened_at = time.monotonic()


def _strip_fence(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines)
    return text


class LiteLLMInference:
    """Semantic inference via the litellm SDK (any provider litellm supports)."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: int,
        max_concurrency: int,
        provider: str = "openai",
        session_id: str = "",
        temperature: float = 0.1,
        top_p: float = 1.0,
        top_k: int = 20,
        reasoning_effort: str = "",
        response_format: str = "off",
        litellm_log_level: str = "WARNING",
    ) -> None:
        litellm.suppress_debug_info = True
        level = getattr(logging, litellm_log_level.upper(), logging.WARNING)
        for name in (
            "litellm",
            "LiteLLM",
            "httpcore",
            "httpcore.http11",
            "httpx",
            "openai",
            "openai._base_client",
        ):
            logging.getLogger(name).setLevel(level)
        self._base_url = base_url
        self._api_key = api_key
        self._model_string = build_model_string(provider, model)
        self._session_id = session_id
        self._temperature = temperature
        self._top_p = top_p
        # NOTE: top_k is deliberately NOT forwarded to litellm.acompletion:
        # litellm rejects it client-side on the openai/ provider path
        # (BadRequestError); mirrors architecture/design-pattern-mcp.
        self._top_k = top_k
        if reasoning_effort and reasoning_effort not in REASONING_EFFORT_LEVELS:
            raise ValueError(
                f"reasoning_effort must be one of "
                f"{sorted(REASONING_EFFORT_LEVELS)} or empty; got {reasoning_effort!r}"
            )
        self._reasoning_effort = reasoning_effort
        if response_format not in RESPONSE_FORMATS:
            raise ValueError(
                f"response_format must be one of {sorted(RESPONSE_FORMATS)}; "
                f"got {response_format!r}"
            )
        self._response_format = response_format
        floor = REASONING_EFFORT_TIMEOUT_FLOORS.get(reasoning_effort)
        if floor is not None and timeout < floor:
            logger.warning(
                "reasoning_effort=%s with timeout %d s is below the recommended floor of %d s",
                reasoning_effort,
                timeout,
                floor,
            )
        logger.debug(
            "LiteLLMInference initialized",
            extra={
                "model_string": self._model_string,
                "temperature": temperature,
                "top_p": top_p,
                "top_k": top_k,
                "reasoning_effort": reasoning_effort or None,
                "has_api_key": bool(api_key),
                "has_base_url": bool(base_url),
            },
        )
        self._timeout = timeout
        self._status = "ok"
        self.breaker = CircuitBreaker()
        self.gate = anyio.Semaphore(max_concurrency)

    def status(self) -> str:
        return self._status

    @property
    def _reasoning_active(self) -> bool:
        return bool(self._reasoning_effort) and self._reasoning_effort != "none"

    async def complete(
        self,
        system: str,
        user: str,
        temperature: float | None = None,
        json_mode: bool = False,
    ) -> str:
        """One chat completion; raises on any failure (no rule fallback)."""
        extra_headers = (
            {"x-opencode-session": self._session_id} if self._session_id else None
        )
        call_kwargs: dict[str, Any] = {
            "model": self._model_string,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "api_key": self._api_key or None,
            "base_url": self._base_url or None,
            "timeout": self._timeout,
            "extra_headers": extra_headers,
        }
        if json_mode:
            call_kwargs["response_format"] = {"type": "json_object"}
        if self._reasoning_effort:
            # Top-level only: LiteLLM translates per provider; extra_body
            # nesting breaks cross-provider mapping.
            call_kwargs["reasoning_effort"] = self._reasoning_effort
        if not self._reasoning_active:
            # Reasoning models reject non-default sampling params while
            # reasoning is active; omit them instead of 400ing into the
            # silent rule fallback.
            call_kwargs["temperature"] = (
                self._temperature if temperature is None else temperature
            )
            call_kwargs["top_p"] = self._top_p
        started = time.monotonic()
        response = await litellm.acompletion(**call_kwargs)
        # LiteLLM omits `usage` when the provider sends none.
        usage = getattr(response, "usage", None)
        details = getattr(usage, "prompt_tokens_details", None)
        logger.info(
            "LLM call completed in %d ms (prompt_tokens=%s, completion_tokens=%s, cached_tokens=%s)",
            round((time.monotonic() - started) * 1000),
            getattr(usage, "prompt_tokens", None),
            getattr(usage, "completion_tokens", None),
            getattr(details, "cached_tokens", None),
        )
        content = response.choices[0].message.content
        if not isinstance(content, str):
            raise TypeError("LLM returned non-string content")
        return content

    async def infer(self, request: EnhanceRequest) -> InferenceResult:
        if not self.breaker.allow():
            self._status = "circuit_open"
            return InferenceResult()
        async with self.gate:
            user_content = json.dumps(
                {
                    "raw_prompt": getattr(request, "raw_prompt", ""),
                    "request": request.model_dump(mode="json", exclude={"raw_prompt"}),
                },
                ensure_ascii=False,
            )
            try:
                content = await self.complete(
                    SYSTEM_PROMPT,
                    user_content,
                    json_mode=self._response_format == "json_object",
                )
                result = InferenceResult.model_validate(
                    json.loads(_strip_fence(content))
                )
                self.breaker.record_success()
                self._status = "ok"
                return result
            except Exception as exc:  # noqa: BLE001 - any LLM failure falls back to the rule pipeline
                logger.warning(
                    "LLM inference failed, falling back to rules: %s: %s",
                    type(exc).__name__,
                    exc,
                )
                self.breaker.record_failure()
                self._status = "failed"
                return InferenceResult()

    async def aclose(self) -> None:
        return None
