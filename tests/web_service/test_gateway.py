"""Gateway tests with a fake transport."""

import httpx
import pytest

from prompt_contracts.catalog import CATALOG
from web_service.cli import main
from web_service.gateway import GatewayError, PromptServiceGateway
from web_service.settings import request_timeout


def _gateway(handler) -> PromptServiceGateway:
    return PromptServiceGateway(
        "http://prompt.test", 5, transport=httpx.MockTransport(handler)
    )


def _meta_body() -> dict:
    from prompt_contracts.responses import MetaResponse

    return MetaResponse(
        prompt_types=CATALOG["prompt_types"],
        task_types=CATALOG["task_types"],
        shot_types=CATALOG["shot_types"],
        risk_levels=CATALOG["risk_levels"],
        split_modes=CATALOG["split_modes"],
        reasoning_modes=CATALOG["reasoning_modes"],
    ).model_dump(mode="json")


def test_meta_returns_typed_model() -> None:
    gateway = _gateway(lambda request: httpx.Response(200, json=_meta_body()))
    meta = gateway.meta()
    assert len(meta.task_types) == 8
    assert meta.task_types[0].value == "summarization"
    gateway.close()


def test_422_reports_field_locations() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            422,
            json={
                "detail": [
                    {
                        "loc": ["body", "raw_prompt"],
                        "msg": "field required",
                        "type": "missing",
                    }
                ]
            },
        )

    gateway = _gateway(_handler)
    with pytest.raises(GatewayError) as exc_info:
        gateway.enhance({"raw_prompt": ""})
    assert exc_info.value.status == 422
    assert "body.raw_prompt" in str(exc_info.value)
    gateway.close()


def test_connect_error_hint() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    gateway = _gateway(_handler)
    with pytest.raises(GatewayError, match="cannot reach"):
        gateway.meta()
    gateway.close()


def test_timeout_hint() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow")

    gateway = _gateway(_handler)
    with pytest.raises(GatewayError, match="did not answer"):
        gateway.meta()
    gateway.close()


def test_server_error_surface() -> None:
    gateway = _gateway(lambda request: httpx.Response(500, text="boom"))
    with pytest.raises(GatewayError) as exc_info:
        gateway.meta()
    assert exc_info.value.status == 500
    gateway.close()


def test_default_timeout_waits_out_llm_inference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WEB_SERVICE_REQUEST_TIMEOUT", raising=False)
    assert request_timeout() == 300
    option = next(p for p in main.params if p.name == "request_timeout")
    assert option.default == 300
