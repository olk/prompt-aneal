"""The /enhance slot limit comes from the Settings the app is built with, not from import time."""

import asyncio
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from prompt_service.api.routes import get_inference
from prompt_service.app import create_app
from prompt_service.config import ConfigManager
from prompt_service.llm.port import InferenceResult
from prompt_service.settings import Settings


class _CountingInference:
    def __init__(self) -> None:
        self.running = 0
        self.peak = 0

    def status(self) -> str:
        return "ok"

    async def infer(self, request: Any) -> InferenceResult:
        self.running += 1
        self.peak = max(self.peak, self.running)
        await asyncio.sleep(0.05)
        self.running -= 1
        return InferenceResult()


def _peak_concurrency(app: FastAPI) -> int:
    """Highest number of /enhance requests inside the LLM step during a burst of eight."""
    fake = _CountingInference()
    app.dependency_overrides[get_inference] = lambda: fake

    async def _burst() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            responses = await asyncio.gather(
                *(
                    client.post(
                        "/api/v1/enhance", json={"raw_prompt": f"Summarize report {n}."}
                    )
                    for n in range(8)
                )
            )
        assert {r.status_code for r in responses} == {200}

    asyncio.run(_burst())
    return fake.peak


@pytest.mark.parametrize("limit", [1, 3])
def test_enhance_concurrency_is_capped_by_the_given_settings(limit: int) -> None:
    assert _peak_concurrency(create_app(Settings(max_inflight=limit))) == limit


def test_default_settings_are_read_when_the_app_is_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PROMPT_SERVICE_MAX_INFLIGHT", "2")
    ConfigManager.clear_cache()
    try:
        assert _peak_concurrency(create_app()) == 2
    finally:
        ConfigManager.clear_cache()
