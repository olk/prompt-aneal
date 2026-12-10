"""Type-split stage tests: A2.31, A2.32, A2.33, A2.34, A2.36."""

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult


def run(req_dict, inf=None):
    return run_pipeline(EnhanceRequest(**req_dict), inf or InferenceResult())


def fired(resp, aid):
    return [a for a in resp.applied_rules if a.advice_id == aid]


def test_a231_split_metadata() -> None:
    resp = run({"raw_prompt": "Do it.", "variables": [{"name": "thing"}]})
    assert "system = role/instructions/constraints/static context/output format" in fired(resp, "A2.31")[0].detail


def test_a232_system_static_when_clean() -> None:
    resp = run({"raw_prompt": "Do it.", "variables": [{"name": "thing"}]})
    assert fired(resp, "A2.32")[0].action == "validation"


def test_a232_moves_placeholders_out() -> None:
    resp = run({"raw_prompt": "Handle {{thing}} now.", "variables": [{"name": "thing"}]})
    assert resp.system_prompt is not None
    assert "{{thing}}" not in resp.system_prompt
    assert "See the Target Input section." in resp.system_prompt


def test_a233_single_responsibility_checked() -> None:
    resp = run({"raw_prompt": "Do it.", "variables": [{"name": "thing"}]})
    assert fired(resp, "A2.33")[0].action == "advisory"


def test_a234_question_block_for_typed_prompts() -> None:
    resp = run(
        {"raw_prompt": "Answer this.", "prompt_type": "query_only", "variables": [{"name": "doc"}]}
    )
    assert resp.user_template is not None
    assert "# User Question" in resp.user_template
    assert "{{user_question}}" in resp.user_template


def test_a234_no_question_block_for_heuristic_shape() -> None:
    resp = run({"raw_prompt": "Do it.", "variables": [{"name": "thing"}]})
    assert resp.user_template is not None
    assert "# User Question" not in resp.user_template


def test_a236_validation_when_clean() -> None:
    resp = run({"raw_prompt": "Do it.", "variables": [{"name": "thing"}]})
    assert fired(resp, "A2.36")[0].action == "validation"
