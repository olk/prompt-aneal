"""Form tests with AppTest and a fake gateway."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import web_service.meta as web_meta
from prompt_contracts.catalog import CATALOG
from prompt_contracts.requests import EnhanceRequest
from prompt_contracts.responses import EnhanceResponse, MetaResponse
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult


def _canned_meta() -> dict:
    return MetaResponse(
        prompt_types=CATALOG["prompt_types"],
        task_types=CATALOG["task_types"],
        shot_types=CATALOG["shot_types"],
        risk_levels=CATALOG["risk_levels"],
        split_modes=CATALOG["split_modes"],
        reasoning_modes=CATALOG["reasoning_modes"],
    ).model_dump(mode="json")


def _canned_response(payload: dict) -> EnhanceResponse:
    return run_pipeline(EnhanceRequest(**payload), InferenceResult())


class _FakeGateway:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def enhance(self, payload: dict) -> EnhanceResponse:
        self.calls.append(payload)
        return _canned_response(payload)


@pytest.fixture
def fake_gateway(monkeypatch):  # type: ignore[no-untyped-def]
    fake = _FakeGateway()
    monkeypatch.setattr(web_meta, "get_gateway", lambda: fake)
    monkeypatch.setattr(web_meta, "load_meta", _canned_meta)
    return fake


def _run() -> AppTest:
    app = AppTest.from_file(
        str(Path(__file__).resolve().parents[2] / "src" / "web_service" / "app.py")
    )
    app.run()
    assert not app.exception
    return app


def test_form_renders_selects_from_meta(fake_gateway) -> None:  # type: ignore[no-untyped-def]
    app = _run()
    task = app.selectbox(key="task_type")
    assert task.options[0] == "Auto-detect"
    assert any("summarization" in o for o in task.options)
    assert app.radio(key="shot_type").options == ["zero_shot", "one_shot", "few_shot"]


def test_one_shot_without_examples_blocked(fake_gateway) -> None:  # type: ignore[no-untyped-def]
    app = _run()
    app.text_area(key="raw_prompt").set_value("Classify it.")
    app.radio(key="shot_type").set_value("one_shot")
    app.button[0].click().run()
    assert not app.exception
    assert any("A3.5" in e.value for e in app.error)
    assert fake_gateway.calls == []


def test_valid_submission_renders_result(fake_gateway) -> None:  # type: ignore[no-untyped-def]
    app = _run()
    app.text_area(key="raw_prompt").set_value("Summarize this report.")
    app.selectbox(key="task_type").set_value("Summarization (summarization)")
    app.button[0].click().run()
    assert not app.exception
    assert len(fake_gateway.calls) == 1
    assert app.session_state["result"]["enhanced_prompt"]
    assert any("# Instructions" in c.value for c in app.code)


_OPTIONAL_SECTIONS = ("include_validation_rollout", "include_observation")


def test_optional_section_tooltips_name_the_terms_of_service_problem(
    fake_gateway,
) -> None:  # type: ignore[no-untyped-def]
    app = _run()
    for key in _OPTIONAL_SECTIONS:
        box = app.checkbox(key=key)
        assert box.value is False
        assert "violation of their terms of service" in box.help
        assert "Anthropic" in box.help


@pytest.mark.parametrize("checked", [None, *_OPTIONAL_SECTIONS])
def test_optional_sections_are_sent_only_when_checked(fake_gateway, checked) -> None:  # type: ignore[no-untyped-def]
    app = _run()
    app.text_area(key="raw_prompt").set_value("Diagnose the stalled job.")
    app.selectbox(key="reasoning_mode").set_value("react")
    if checked:
        app.checkbox(key=checked).check()
    app.button[0].click().run()
    assert not app.exception
    (payload,) = fake_gateway.calls
    assert {key: payload[key] for key in _OPTIONAL_SECTIONS} == {
        key: key == checked for key in _OPTIONAL_SECTIONS
    }
    shown = "# Observation" in app.session_state["result"]["enhanced_prompt"]
    assert shown == (checked == "include_observation")


def test_every_input_has_tooltip(fake_gateway) -> None:  # type: ignore[no-untyped-def]
    app = _run()
    widgets = [
        *app.text_area,
        *app.text_input,
        *app.selectbox,
        *app.checkbox,
        *app.radio,
        *app.number_input,
    ]
    assert widgets
    missing = [
        getattr(w, "key", None) or getattr(w, "label", "?")
        for w in widgets
        if not getattr(w, "help", None)
    ]
    assert missing == []
