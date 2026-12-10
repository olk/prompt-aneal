"""API tests: health, meta, rules, enhance goldens, 422s, A3.6 downgrade."""

import pytest
from fastapi.testclient import TestClient

from prompt_contracts.requests import EnhanceRequest
from prompt_service.api import routes
from prompt_service.api.routes import get_inference
from prompt_service.app import create_app
from prompt_service.core.rules import RuleError
from prompt_service.llm.port import InferenceResult


def _client():
    return TestClient(create_app())


def test_health() -> None:
    with _client() as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok", "inference": "disabled"}


def test_meta_counts_and_sources() -> None:
    with _client() as client:
        resp = client.get("/api/v1/meta")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["prompt_types"]) == 3
        assert len(body["task_types"]) == 8
        assert len(body["shot_types"]) == 3
        assert len(body["risk_levels"]) == 3
        for group in body.values():
            for info in group:
                assert info["source_file"]


def test_rules_returns_99() -> None:
    with _client() as client:
        resp = client.get("/api/v1/rules")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body) == 99
        assert len({r["advice_id"] for r in body}) == 99


def test_enhance_g1() -> None:
    with _client() as client:
        resp = client.post(
            "/api/v1/enhance",
            json={
                "raw_prompt": "summarize this pull request",
                "task_type": "summarization",
                "assign_role": True,
                "variables": [{"name": "pull_request_description"}],
                "dimensions": ["Purpose", "Affected areas", "Review risks"],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["system_prompt"].startswith("# Role Assignment")
        assert "{{pull_request_description}}" in body["user_template"]
        assert body["metadata"]["classification"]["split_mode"] == "system_user"


def test_enhance_g2() -> None:
    with _client() as client:
        resp = client.post(
            "/api/v1/enhance",
            json={
                "raw_prompt": "Classify the support ticket below into one of: billing, technical, other.\n\n# Ticket\n{{ticket_text}}",
                "task_type": "classification",
                "shot_type": "one_shot",
                "examples": [
                    {
                        "input": "I was charged twice for my order",
                        "output": "Classification: billing",
                    }
                ],
                "variables": [{"name": "ticket_text", "source": "ticketing system"}],
                "allowed_values": ["billing", "technical", "other"],
                "assign_role": True,
                "role": {
                    "domain": "a consumer webshop",
                },
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "## Example 1" in body["enhanced_prompt"]
        assert "[TICKET START]" in body["enhanced_prompt"]
        assert body["metadata"]["approval"]["pattern"] == "standard"


class _FakeInference:
    def __init__(self, result: InferenceResult) -> None:
        self._result = result

    async def infer(self, request):  # type: ignore[no-untyped-def]
        return self._result

    def status(self) -> str:
        return "ok"

    async def aclose(self) -> None:
        return None


def test_enhance_g3_with_inference_override() -> None:
    instruction = "Could you please carefully review this design doc for a senior architect and tell me what you think?"
    context = "Background: we run a monolith on VMs."
    payload = "Design doc: The service will be split into three parts."
    fake = _FakeInference(
        InferenceResult(
            task_type="decision_analysis",
            instruction_text=instruction,
            context_text=context,
            input_text=payload,
            input_label="Design Document",
            audience="senior architect",
            dimensions=["feasibility", "risk", "migration effort"],
            role={
                "profession": "principal engineer",
                "domain": "platform architecture",
            },
            risk_level="high",
            stakeholders=["security engineer", "SRE", "staff engineer"],
        )
    )
    app = create_app()
    app.dependency_overrides[get_inference] = lambda: fake
    try:
        with TestClient(app) as client:
            resp = client.post(
                "/api/v1/enhance",
                json={"raw_prompt": f"{instruction}\n\n{context}\n\n{payload}"},
            )
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    body = resp.json()
    assert "[DESIGN DOCUMENT START]" in body["enhanced_prompt"]
    assert body["metadata"]["classification"]["task_type_source"] == "llm"
    assert body["metadata"]["inference"] == {"status": "ok"}


def test_enhance_422_cases() -> None:
    with _client() as client:
        bad_shot = client.post(
            "/api/v1/enhance",
            json={"raw_prompt": "x", "shot_type": "one_shot", "examples": []},
        )
        assert bad_shot.status_code == 422
        bad_name = client.post(
            "/api/v1/enhance",
            json={"raw_prompt": "x", "variables": [{"name": "Job Title"}]},
        )
        assert bad_name.status_code == 422
        extra = client.post("/api/v1/enhance", json={"raw_prompt": "x", "nope": 1})
        assert extra.status_code == 422


def test_enhance_a36_downgrade() -> None:
    with _client() as client:
        resp = client.post(
            "/api/v1/enhance",
            json={
                "raw_prompt": "Write a story.",
                "task_type": "open_generation",
                "shot_type": "few_shot",
                "examples": [
                    {"input": "a", "output": "b"},
                    {"input": "c", "output": "d"},
                ],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert any("few-shot skipped" in w for w in body["warnings"])
        assert "# Reference Examples" not in body["enhanced_prompt"]


def test_enhance_hands_the_request_to_inference() -> None:
    seen: list[EnhanceRequest] = []

    class _Recorder:
        def status(self) -> str:
            return "ok"

        async def infer(self, request: EnhanceRequest) -> InferenceResult:
            seen.append(request)
            return InferenceResult()

    app = create_app()
    app.dependency_overrides[get_inference] = lambda: _Recorder()
    with TestClient(app) as client:
        resp = client.post("/api/v1/enhance", json={"raw_prompt": "Summarize it."})
    assert resp.status_code == 200
    assert [r.raw_prompt for r in seen] == ["Summarize it."]


def test_rule_failure_is_a_500_with_the_failing_advice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _boom(*args: object) -> None:
        raise RuleError("A1.1", ValueError("boom"))

    monkeypatch.setattr(routes, "run_pipeline", _boom)
    with _client() as client:
        resp = client.post("/api/v1/enhance", json={"raw_prompt": "Summarize it."})
    assert resp.status_code == 500
    assert resp.json() == {
        "detail": {
            "code": "rule_failed",
            "advice_id": "A1.1",
            "message": "rule A1.1 failed: boom",
        }
    }
