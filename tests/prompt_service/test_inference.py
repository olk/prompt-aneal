"""Inference tests: litellm mock, sampling kwargs, breaker, enum coercion, golden G3."""

import json
from types import SimpleNamespace
from typing import Any

import litellm
import pytest

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.passes.classify import build_facts
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm import litellm_inference
from prompt_service.llm.litellm_inference import (
    ENUM_VALUES,
    SYSTEM_PROMPT,
    LiteLLMInference,
    build_model_string,
)
from prompt_service.llm.port import (
    REASONING_EFFORT_LEVELS,
    InferenceResult,
    OutputSection,
    _bullet_list,
    _criteria,
    _records,
    _text,
)


def _response(content: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def _adapter(
    monkeypatch: pytest.MonkeyPatch, handler: Any, calls: list
) -> LiteLLMInference:
    async def _fake(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs)
        return handler(kwargs)

    monkeypatch.setattr(litellm, "acompletion", _fake)
    return LiteLLMInference(
        base_url="http://llm.test",
        api_key="",
        model="test-model",
        timeout=5,
        max_concurrency=8,
    )


def test_build_model_string_never_doubles_provider() -> None:
    assert build_model_string("openai", "gpt-4o-mini") == "openai/gpt-4o-mini"
    assert build_model_string("openai", "openai/gpt-4o-mini") == "openai/gpt-4o-mini"
    assert build_model_string("anthropic", "claude-x") == "anthropic/claude-x"


def test_reasoning_effort_levels_match_litellm_vocabulary() -> None:
    assert REASONING_EFFORT_LEVELS == {
        "none",
        "minimal",
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    }


@pytest.mark.anyio
async def test_top_k_retained_not_forwarded(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []

    async def _fake(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs)
        return _response("{}")

    monkeypatch.setattr(litellm, "acompletion", _fake)
    adapter = LiteLLMInference(
        base_url="http://llm.test",
        api_key="",
        model="test-model",
        timeout=5,
        max_concurrency=8,
        temperature=0.1,
        top_p=0.9,
        top_k=7,
    )
    await adapter.infer(EnhanceRequest(raw_prompt="hi"))
    assert calls[0]["temperature"] == 0.1
    assert calls[0]["top_p"] == 0.9
    assert "top_k" not in calls[0]
    await adapter.aclose()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "level",
    ["none", "minimal", "low", "medium", "high", "xhigh", "max"],
)
async def test_reasoning_effort_level_forwarded(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch, level: str
) -> None:
    del anyio_backend
    calls: list = []

    async def _fake(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs)
        return _response("{}")

    monkeypatch.setattr(litellm, "acompletion", _fake)
    adapter = LiteLLMInference(
        base_url="http://llm.test",
        api_key="",
        model="test-model",
        timeout=120,
        max_concurrency=8,
        reasoning_effort=level,
    )
    await adapter.infer(EnhanceRequest(raw_prompt="hi"))
    assert calls[0]["reasoning_effort"] == level
    if level == "none":
        assert calls[0]["temperature"] == 0.1
        assert calls[0]["top_p"] == 1.0
    else:
        assert "temperature" not in calls[0]
        assert "top_p" not in calls[0]
    await adapter.aclose()


@pytest.mark.anyio
async def test_reasoning_effort_omitted_when_empty(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []

    async def _fake(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs)
        return _response("{}")

    monkeypatch.setattr(litellm, "acompletion", _fake)
    adapter = LiteLLMInference(
        base_url="http://llm.test",
        api_key="",
        model="test-model",
        timeout=5,
        max_concurrency=8,
    )
    await adapter.infer(EnhanceRequest(raw_prompt="hi"))
    assert "reasoning_effort" not in calls[0]
    assert calls[0]["temperature"] == 0.1
    assert calls[0]["top_p"] == 1.0
    await adapter.aclose()


def test_reasoning_effort_invalid_raises() -> None:
    with pytest.raises(ValueError, match="reasoning_effort"):
        LiteLLMInference(
            base_url="http://llm.test",
            api_key="",
            model="test-model",
            timeout=5,
            max_concurrency=8,
            reasoning_effort="bogus",
        )


@pytest.mark.parametrize(
    ("level", "floor"),
    [
        ("minimal", 60),
        ("low", 60),
        ("medium", 120),
        ("high", 120),
        ("xhigh", 120),
        ("max", 120),
    ],
)
def test_reasoning_effort_timeout_floor_boundary(
    caplog: pytest.LogCaptureFixture, level: str, floor: int
) -> None:
    def _build(timeout: int) -> None:
        LiteLLMInference(
            base_url="http://llm.test",
            api_key="",
            model="test-model",
            timeout=timeout,
            max_concurrency=8,
            reasoning_effort=level,
        )

    with caplog.at_level("WARNING", logger="prompt_service.llm.litellm_inference"):
        _build(floor - 1)
    assert any("recommended floor" in r.message for r in caplog.records)
    caplog.clear()
    with caplog.at_level("WARNING", logger="prompt_service.llm.litellm_inference"):
        _build(floor)
    assert not [r for r in caplog.records if "recommended floor" in r.message]


@pytest.mark.parametrize("level", ["none", ""])
def test_reasoning_effort_no_floor_silent(
    caplog: pytest.LogCaptureFixture, level: str
) -> None:
    with caplog.at_level("WARNING", logger="prompt_service.llm.litellm_inference"):
        LiteLLMInference(
            base_url="http://llm.test",
            api_key="",
            model="test-model",
            timeout=1,
            max_concurrency=8,
            reasoning_effort=level,
        )
    assert not [r for r in caplog.records if "recommended floor" in r.message]


@pytest.mark.anyio
async def test_valid_json_drives_pipeline(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []

    def _handler(kwargs: dict) -> SimpleNamespace:
        return _response(
            json.dumps(
                {
                    "primary_task": "Grade the essay.",
                    "label_definitions": [
                        {"label": "billing", "definition": "money stuff"}
                    ],
                    "task_type": "classification",
                }
            )
        )

    adapter = _adapter(monkeypatch, _handler, calls)
    req = EnhanceRequest(
        raw_prompt="Some notes.",
        allowed_values=["billing"],
        task_type="classification",
    )
    inf = await adapter.infer(req)
    assert adapter.status() == "ok"
    assert inf.primary_task == "Grade the essay."
    assert calls[0]["model"] == "openai/test-model"
    assert calls[0]["temperature"] == 0.1
    resp = run_pipeline(req, inf, adapter.status())
    assert "Grade the essay." in resp.enhanced_prompt
    assert "billing: money stuff" in resp.enhanced_prompt
    await adapter.aclose()


def test_pasted_data_stays_verbatim_for_one_off() -> None:
    inf = InferenceResult(
        instruction_text="Summarize it.",
        context_text="Team uses Rust.",
        input_text="The server fell over.",
    )
    raw = "Summarize it.\n\nTeam uses Rust.\n\nThe server fell over."
    resp = run_pipeline(EnhanceRequest(raw_prompt=raw), inf, "ok")
    assert (
        "# Target Input\nThe content between [TARGET INPUT START] and [TARGET INPUT END]"
        in resp.enhanced_prompt
    )
    assert (
        "[TARGET INPUT START]\n```text\nThe server fell over.\n```\n[TARGET INPUT END]"
        in resp.enhanced_prompt
    )
    assert "{{" not in resp.enhanced_prompt
    recurring = run_pipeline(
        EnhanceRequest(raw_prompt=raw, history=[{"role": "user", "content": "hi"}]),
        inf,
        "ok",
    )
    assert "{{target_input}}" in recurring.enhanced_prompt


@pytest.mark.anyio
async def test_garbage_falls_back(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []
    adapter = _adapter(monkeypatch, lambda kwargs: _response("not json{{"), calls)
    req = EnhanceRequest(raw_prompt="Do it.")
    inf = await adapter.infer(req)
    assert adapter.status() == "failed"
    assert inf == InferenceResult()
    resp = run_pipeline(req, inf, adapter.status())
    assert "Do it." in resp.enhanced_prompt
    assert any("Semantic inference unavailable (failed)" in w for w in resp.warnings)
    await adapter.aclose()


@pytest.mark.anyio
async def test_breaker_opens_and_recovers(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []

    def _boom(kwargs: dict) -> SimpleNamespace:
        raise RuntimeError("boom")

    adapter = _adapter(monkeypatch, _boom, calls)
    req = EnhanceRequest(raw_prompt="Do it.")
    for _ in range(3):
        await adapter.infer(req)
    assert adapter.status() == "failed"
    assert len(calls) == 3
    await adapter.infer(req)
    assert adapter.status() == "circuit_open"
    assert len(calls) == 3
    adapter.breaker.opened_at -= 31.0
    await adapter.infer(req)
    assert len(calls) == 4
    await adapter.aclose()


@pytest.mark.anyio
async def test_unknown_enum_drops_to_none(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []
    adapter = _adapter(
        monkeypatch,
        lambda kwargs: _response(json.dumps({"task_type": "telepathy"})),
        calls,
    )
    inf = await adapter.infer(EnhanceRequest(raw_prompt="Do it."))
    assert inf.task_type is None
    assert adapter.status() == "ok"
    await adapter.aclose()


@pytest.fixture(params=["asyncio"])
def anyio_backend(request):  # type: ignore[no-untyped-def]
    return request.param


def test_golden_inference_partition() -> None:
    instruction = "Could you please carefully review this design doc for a senior architect and tell me what you think?"
    context = "Background: we run a monolith on VMs."
    payload = "Design doc: The service will be split into three parts."
    inf = InferenceResult(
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
    req = EnhanceRequest(raw_prompt=f"{instruction}\n\n{context}\n\n{payload}")
    resp = run_pipeline(req, inf, "ok")
    text = resp.enhanced_prompt
    assert text.index("# Additional Context") < text.index("# Instructions")
    assert "# Instructions\nReview this design doc" in text
    assert (
        "Generate 2-3 one-sentence challenging questions from these perspectives: security engineer, SRE, staff engineer."
        in text
    )
    assert "# Design Document" in text
    assert "[DESIGN DOCUMENT START]" in text
    assert "Self-reflect on your response above." in text
    assert "Based on your self-reflection above" in text
    assert resp.chain_templates is not None
    assert "{{change_request}}" in resp.chain_templates.step1_assessment
    assert "other than the current requester" in text
    assert resp.metadata.approval.pattern == "structured"
    assert resp.metadata.classification.task_type_source == "llm"


@pytest.mark.anyio
async def test_complete_overrides_temperature_and_raises(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []

    async def _fake(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs)
        return _response("````markdown\nhi\n````")

    monkeypatch.setattr(litellm, "acompletion", _fake)
    adapter = LiteLLMInference(
        base_url="http://llm.test",
        api_key="",
        model="test-model",
        timeout=5,
        max_concurrency=8,
        session_id="s1",
    )
    assert (
        await adapter.complete("sys", "usr", temperature=0.2)
        == "````markdown\nhi\n````"
    )
    assert calls[0]["temperature"] == 0.2
    assert calls[0]["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "usr"},
    ]
    assert calls[0]["extra_headers"] == {"x-opencode-session": "s1"}
    assert calls[0]["api_key"] is None
    assert calls[0]["base_url"] == "http://llm.test"
    assert calls[0]["timeout"] == 5.0
    assert calls[0]["top_p"] == 1.0

    async def _boom(**kwargs: Any) -> SimpleNamespace:
        raise RuntimeError("boom")

    monkeypatch.setattr(litellm, "acompletion", _boom)
    with pytest.raises(RuntimeError, match="boom"):
        await adapter.complete("sys", "usr")


@pytest.mark.anyio
async def test_complete_rejects_non_string_content(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend

    async def _fake(**kwargs: Any) -> SimpleNamespace:
        return _response(None)

    monkeypatch.setattr(litellm, "acompletion", _fake)
    adapter = LiteLLMInference(
        base_url="http://llm.test",
        api_key="",
        model="test-model",
        timeout=5,
        max_concurrency=8,
    )
    with pytest.raises(TypeError, match="non-string content"):
        await adapter.complete("sys", "usr")


def test_authored_plan_fields_are_normalised() -> None:
    inf = InferenceResult.model_validate(
        {
            "instruction_steps": [
                {"step": "Examine {{repo}}.", "output_section": "Findings"},
                "not a step",
                {"step": "   "},
            ],
            "output_sections": [
                {"name": "Findings", "content": ""},
                {"name": "", "content": "x"},
            ],
            "input_materials": [{"name": "{{Source Tree}}", "description": "tree"}],
            "evidence_contract": ["Cite {{repo}} lines.", "", 7],
            "scope_boundary": ["scope one", "scope two"],
            "decision_options": ["Adopt"],
            "confidence_criteria": {"high": "cited", "low": "", "other": "x"},
            "role": {
                "profession": "analyst",
                "domain": "pricing",
                "outcome": "stray key",
            },
        }
    )
    assert [s.step for s in inf.instruction_steps] == ["Examine `# Input`."]
    assert inf.instruction_steps[0].output_section == "Findings"
    assert inf.output_sections == [
        OutputSection(name="Findings", content="[AUTHOR: what this section contains]")
    ]
    assert [(m.name, m.description) for m in inf.input_materials] == [
        ("source_tree", "tree")
    ]
    assert inf.evidence_contract == ["Cite `# Input` lines."]
    assert inf.scope_boundary == ["scope one"]
    assert inf.decision_options is None
    assert inf.confidence_criteria == {"high": "cited"}
    assert inf.role is not None and inf.role.domain == "pricing"


def test_authored_plan_caps() -> None:
    inf = InferenceResult.model_validate(
        {
            "instruction_steps": [
                {"step": f"Step {i}", "output_section": ""} for i in range(7)
            ],
            "output_sections": [{"name": f"S{i}", "content": "c"} for i in range(7)],
            "input_materials": [
                {"name": f"m{i}", "description": "d"} for i in range(7)
            ],
            "evidence_contract": ["a", "b", "c"],
            "decision_options": ["1", "2", "3", "4", "5"],
        }
    )
    assert len(inf.instruction_steps) == 6
    assert len(inf.output_sections) == 6
    assert len(inf.input_materials) == 6
    assert inf.evidence_contract == ["a", "b"]
    assert inf.decision_options == ["1", "2", "3", "4"]


def test_authored_plan_text_caps_and_mapping() -> None:
    inf = InferenceResult.model_validate(
        {
            "instruction_steps": [{"step": "x" * 501, "output_section": "Nowhere"}],
            "input_materials": [{"name": "m", "description": "d" * 301}],
        }
    )
    assert len(inf.instruction_steps[0].step) == 500
    assert inf.instruction_steps[0].output_section == ""
    assert len(inf.input_materials[0].description) == 300
    assert inf.output_sections is None


def test_allowed_values_capped() -> None:
    inf = InferenceResult.model_validate(
        {"allowed_values": [f"label-{i}" for i in range(10)]}
    )
    assert inf.allowed_values == [f"label-{i}" for i in range(8)]
    assert InferenceResult.model_validate({"allowed_values": []}).allowed_values is None
    assert (
        InferenceResult.model_validate({"allowed_values": "sales"}).allowed_values
        is None
    )


def test_max_words_coerced_tolerantly() -> None:
    assert InferenceResult.model_validate({"max_words": 200}).max_words == 200
    assert InferenceResult.model_validate({"max_words": 1}).max_words == 1
    assert InferenceResult.model_validate({"max_words": "80"}).max_words == 80
    assert InferenceResult.model_validate({"max_words": " 60 "}).max_words == 60
    assert InferenceResult.model_validate({"max_words": "1"}).max_words == 1
    assert InferenceResult.model_validate({"max_words": "0"}).max_words is None
    assert InferenceResult.model_validate({"max_words": 12.9}).max_words == 12
    assert InferenceResult.model_validate({"max_words": 0.0}).max_words is None
    assert InferenceResult.model_validate({"max_words": 0}).max_words is None
    assert InferenceResult.model_validate({"max_words": -5}).max_words is None
    assert InferenceResult.model_validate({"max_words": 0.5}).max_words == 0
    assert (
        InferenceResult.model_validate({"max_words": "two hundred"}).max_words is None
    )
    assert InferenceResult.model_validate({"max_words": True}).max_words is None
    assert InferenceResult.model_validate({"max_words": False}).max_words is None
    assert InferenceResult.model_validate({"max_words": [200]}).max_words is None
    inf = InferenceResult.model_validate({"max_words": 150})
    facts = build_facts(EnhanceRequest(raw_prompt="Write it."), inf)
    assert facts.max_words == 150
    assert facts.max_words_source == "llm"


def test_text_coercion() -> None:
    coerce = _text(5, True)
    assert coerce("  hello world  ") == "hello"
    assert coerce("use {{repo}} now") == "use `"
    assert coerce(None) == ""
    assert coerce(7) == "7"
    plain = _text(64, False)
    assert plain("{{Source}}") == "{{Source}}"


def test_null_in_a_suggested_variable_keeps_the_rest_of_the_inference() -> None:
    inf = InferenceResult.model_validate(
        {
            "primary_task": "Summarize it.",
            "suggested_variables": [
                {"name": "team", "example_value": None},
                {"name": "nodes", "example_value": "4"},
                "junk",
            ],
        }
    )
    assert inf.primary_task == "Summarize it."
    assert inf.suggested_variables == [
        {"name": "team"},
        {"name": "nodes", "example_value": "4"},
    ]


def test_records_and_bullet_list_and_criteria() -> None:
    assert _records([{"a": 1}, "x", None]) == [{"a": 1}]
    assert _records("nope") == []
    assert _records(None) == []
    bullets = _bullet_list(4)
    assert bullets(["  ab  ", "", 7, "cdefgh"]) == ["ab", "cdef"]
    assert bullets("nope") is None
    assert bullets([]) is None
    assert _criteria({"high": " cited ", "low": "", "other": "x", "medium": 7}) == {
        "high": "cited"
    }
    assert _criteria([]) is None


def _build_adapter(**kwargs: Any) -> LiteLLMInference:
    return LiteLLMInference(
        base_url="http://llm.test",
        api_key="",
        model="test-model",
        timeout=5,
        max_concurrency=8,
        **kwargs,
    )


@pytest.mark.anyio
async def test_json_mode_forwarded_when_configured(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []

    async def _fake(**kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs)
        return _response("{}")

    monkeypatch.setattr(litellm, "acompletion", _fake)
    adapter = _build_adapter(response_format="json_object")
    await adapter.infer(EnhanceRequest(raw_prompt="hi"))
    assert calls[0]["response_format"] == {"type": "json_object"}
    await adapter.complete("sys", "usr")
    assert "response_format" not in calls[1]
    await adapter.aclose()


@pytest.mark.anyio
async def test_json_mode_off_omits_param(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []
    adapter = _adapter(monkeypatch, lambda kwargs: _response("{}"), calls)
    await adapter.infer(EnhanceRequest(raw_prompt="hi"))
    assert "response_format" not in calls[0]
    await adapter.aclose()


def test_response_format_invalid_raises() -> None:
    with pytest.raises(ValueError, match="response_format"):
        _build_adapter(response_format="yaml")


@pytest.mark.anyio
async def test_enum_values_live_in_static_system_prompt(
    anyio_backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del anyio_backend
    calls: list = []
    adapter = _adapter(monkeypatch, lambda kwargs: _response("{}"), calls)
    await adapter.infer(EnhanceRequest(raw_prompt="hi"))
    system, user = calls[0]["messages"]
    assert system["content"].endswith(
        json.dumps(ENUM_VALUES, ensure_ascii=False) + "\n"
    )
    assert set(json.loads(user["content"])) == {"raw_prompt", "request"}
    await adapter.aclose()


@pytest.mark.anyio
async def test_failure_reason_is_logged(
    anyio_backend: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    del anyio_backend
    adapter = _adapter(monkeypatch, lambda kwargs: _response("not json{{"), [])
    with caplog.at_level("WARNING", logger="prompt_service.llm.litellm_inference"):
        await adapter.infer(EnhanceRequest(raw_prompt="hi"))
    assert any("JSONDecodeError" in r.getMessage() for r in caplog.records)
    await adapter.aclose()


@pytest.mark.anyio
async def test_call_telemetry_is_logged(
    anyio_backend: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    del anyio_backend
    with_usage = _response("{}")
    with_usage.usage = SimpleNamespace(
        prompt_tokens=1200,
        completion_tokens=80,
        prompt_tokens_details=SimpleNamespace(cached_tokens=1024),
    )
    responses = iter([with_usage, _response("{}")])
    adapter = _adapter(monkeypatch, lambda kwargs: next(responses), [])
    ticks = iter([100.0, 102.0, 200.0, 203.0])
    monkeypatch.setattr(
        litellm_inference, "time", SimpleNamespace(monotonic=lambda: next(ticks))
    )
    with caplog.at_level("INFO", logger="prompt_service.llm.litellm_inference"):
        await adapter.complete("sys", "usr")
        await adapter.complete("sys", "usr")
    messages = [
        r.getMessage()
        for r in caplog.records
        if r.getMessage().startswith("LLM call completed")
    ]
    assert messages == [
        "LLM call completed in 2000 ms (prompt_tokens=1200, completion_tokens=80, cached_tokens=1024)",
        "LLM call completed in 3000 ms (prompt_tokens=None, completion_tokens=None, cached_tokens=None)",
    ]
    await adapter.aclose()


def test_inference_prompt_orders_planning_by_phases_not_verdict() -> None:
    steps = next(
        line
        for line in SYSTEM_PROMPT.splitlines()
        if line.startswith("- instruction_steps:")
    )
    sections = next(
        line
        for line in SYSTEM_PROMPT.splitlines()
        if line.startswith("- output_sections:")
    )
    assert "for planning tasks, list risks and assumptions early" in steps
    assert "implementation phases, their validation and rollout" in steps
    assert "for planning tasks: risks and assumptions first" in sections
    assert "validation and rollout last" in sections
    # the decision-first wording stays scoped to non-planning tasks
    assert "the recommendation last;" in steps
    assert "the decision last (for planning tasks:" in sections
