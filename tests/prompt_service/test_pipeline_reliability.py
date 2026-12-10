"""Reliability stage tests: A3.26, A3.21, A3.22, A3.25, A3.20, A3.13–A3.19."""

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult


def run(req_dict, inf=None):
    return run_pipeline(EnhanceRequest(**req_dict), inf or InferenceResult())


def fired(resp, aid):
    return [a for a in resp.applied_rules if a.advice_id == aid]


def test_a326_records_reasoning_route() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert fired(resp, "A3.26")[0].detail == "reasoning route: direct"
    assert resp.metadata.reasoning["mode"] == "direct"


def test_a321_adds_cot_instructions() -> None:
    resp = run({"raw_prompt": "Decide it.", "reasoning_mode": "cot"})
    assert (
        "Assess each section of the Output Format on its own evidence before writing the final section."
        in resp.enhanced_prompt
    )
    assert (
        "Assess each item in turn, then state the conclusion and the evidence behind it."
        in resp.enhanced_prompt
    )
    assert "signal" not in resp.enhanced_prompt
    assert "threshold" not in resp.enhanced_prompt
    decision = run(
        {
            "raw_prompt": "Decide it.",
            "task_type": "decision_analysis",
            "reasoning_mode": "cot",
        }
    )
    assert (
        "Assess each section of the Output Format on its own evidence before stating the recommendation."
        in decision.enhanced_prompt
    )
    assert (
        "Assess each item in turn, then state the recommendation and the deciding factor."
        in decision.enhanced_prompt
    )


def test_a322_keeps_direct() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert fired(resp, "A3.22")[0].detail == "prompt kept direct (A3.22)"


def test_a322_strips_cot_for_reasoning_models() -> None:
    resp = run(
        {"raw_prompt": "Think it through step by step now.", "reasoning_model": True}
    )
    assert "step by step" not in resp.enhanced_prompt.lower()
    assert any("model level" in a.detail for a in fired(resp, "A3.22"))


def test_a325_react_loop() -> None:
    resp = run({"raw_prompt": "Diagnose it.", "reasoning_mode": "react"})
    assert "Thought (understanding + gap)" in resp.enhanced_prompt
    assert "# Observation" in resp.enhanced_prompt
    assert "{{observation}}" in resp.enhanced_prompt


def test_a320_skips_by_default() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert resp.metadata.sampling.status == "skipped"
    assert resp.metadata.sampling.technique == "single_generation"


def test_a320_justifies_high_consequence() -> None:
    resp = run(
        {
            "raw_prompt": "Classify it.",
            "task_type": "classification",
            "risk_level": "high",
        }
    )
    assert resp.metadata.sampling.status == "justified"
    assert resp.metadata.sampling.reason == "high-consequence label output"


def test_a313_routes_label_to_mode() -> None:
    resp = run(
        {"raw_prompt": "Classify it.", "task_type": "classification", "sampling": True}
    )
    assert fired(resp, "A3.13")[0].detail == "sampling route: label → mode"


def test_a315_sets_n() -> None:
    resp = run(
        {"raw_prompt": "Classify it.", "task_type": "classification", "sampling": True}
    )
    assert resp.metadata.sampling.n == 4


def test_a314_pins_temperature() -> None:
    resp = run(
        {"raw_prompt": "Classify it.", "task_type": "classification", "sampling": True}
    )
    assert resp.metadata.parameters.temperature == 0.7
    assert "temperature 0.7" in fired(resp, "A3.14")[0].detail


def test_a316_mean_aggregation() -> None:
    resp = run(
        {
            "raw_prompt": "Score it.",
            "sampling": True,
            "output_format": "Give an integer score.",
        }
    )
    assert (
        "Return only the numerical score as a single integer." in resp.enhanced_prompt
    )


def test_a317_mode_aggregation() -> None:
    resp = run(
        {
            "raw_prompt": "Classify it.",
            "task_type": "classification",
            "sampling": True,
            "allowed_values": ["a", "b"],
        }
    )
    assert "Return only the label: one of a, b." in resp.enhanced_prompt


def test_a318_self_consistency_fields() -> None:
    resp = run(
        {
            "raw_prompt": "Write something.",
            "task_type": "open_generation",
            "sampling": True,
        }
    )
    assert "Shared fields, in order:" in resp.enhanced_prompt


def test_a319_best_of_n_rubric() -> None:
    resp = run(
        {
            "raw_prompt": "Draft it.",
            "sampling": True,
            "output_format": "Write the announcement message.",
        }
    )
    assert resp.metadata.sampling.technique == "best_of_n"
    assert resp.metadata.sampling.rubric != []


def test_a318_skipped_for_authored_sections() -> None:
    inf = InferenceResult.model_validate(
        {
            "task_type": "open_generation",
            "sampling": True,
            "output_sections": [{"name": "Ideas", "content": "[names]"}],
        }
    )
    resp = run_pipeline(EnhanceRequest(raw_prompt="Write something."), inf, "ok")
    assert "Shared fields, in order:" not in resp.enhanced_prompt
