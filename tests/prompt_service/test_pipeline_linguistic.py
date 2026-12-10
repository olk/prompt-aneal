"""Linguistic stage tests: A2.16, A2.15, A2.19, A2.17, A2.14."""

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult


def run(req_dict, inf=None):
    return run_pipeline(EnhanceRequest(**req_dict), inf or InferenceResult())


def fired(resp, aid):
    return [a for a in resp.applied_rules if a.advice_id == aid]


def test_a216_deletes_filler() -> None:
    resp = run({"raw_prompt": "Please kindly summarize this report.", "task_type": "summarization"})
    assert "Please kindly" not in resp.enhanced_prompt
    assert fired(resp, "A2.16")[0].action == "deleted"


def test_a215_strips_hedge() -> None:
    resp = run({"raw_prompt": "Could you summarize this report?", "task_type": "summarization"})
    assert "Could you" not in resp.enhanced_prompt
    assert "Summarize this report?" in resp.enhanced_prompt


def test_a215_decision_directive() -> None:
    resp = run({"raw_prompt": "Look at this plan.", "task_type": "decision_analysis"})
    assert "State your decision, the required fixes, and the next steps." in resp.enhanced_prompt


def test_a219_flips_question_to_imperative() -> None:
    resp = run({"raw_prompt": "What do you think about the plan?", "task_type": "decision_analysis"})
    assert "Assess the plan." in resp.enhanced_prompt


def test_a219_kept_question_warns() -> None:
    resp = run({"raw_prompt": "Is this design sound?", "task_type": "decision_analysis"})
    assert any("A2.19" in w for w in resp.warnings)


def test_a217_removes_emphasis() -> None:
    resp = run({"raw_prompt": "This is critical! Do the task."})
    assert "This is critical" not in resp.enhanced_prompt
    assert fired(resp, "A2.17")[0].action == "deleted"


def test_a214_warns_without_precision() -> None:
    resp = run(
        {"raw_prompt": "Classify it.", "task_type": "classification", "output_format": "Write the label."}
    )
    assert any("A2.14" in w for w in resp.warnings)


def test_a214_open_generation_stays_open() -> None:
    resp = run({"raw_prompt": "Write something.", "task_type": "open_generation"})
    assert "keep the prompt open" in fired(resp, "A2.14")[0].detail
