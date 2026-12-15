"""Classify stage tests: A3.6, A3.5, A3.1, A2.35, A2.34."""

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult


def run(req_dict, inf=None):
    return run_pipeline(EnhanceRequest(**req_dict), inf or InferenceResult())


def fired(resp, aid):
    return [a for a in resp.applied_rules if a.advice_id == aid]


def test_a36_downgrades_few_shot_for_open_generation() -> None:
    resp = run(
        {
            "raw_prompt": "Write a story.",
            "task_type": "open_generation",
            "shot_type": "few_shot",
            "examples": [
                {"input": "a", "output": "b"},
                {"input": "c", "output": "d"},
            ],
        }
    )
    assert any("few-shot skipped" in w for w in resp.warnings)
    assert "# Reference Examples" not in resp.enhanced_prompt
    assert fired(resp, "A3.6")[0].action == "downgraded"


def test_a35_validates_example_budget() -> None:
    resp = run(
        {
            "raw_prompt": "Classify it.",
            "task_type": "classification",
            "shot_type": "one_shot",
            "examples": [{"input": "a", "output": "b"}],
        }
    )
    assert fired(resp, "A3.5")[0].action == "validation"


def test_a31_zero_shot_advisory() -> None:
    resp = run({"raw_prompt": "What is this?"})
    assert fired(resp, "A3.1")[0].action == "advisory"
    assert "# Reference Examples" not in resp.enhanced_prompt


def test_a235_split_by_recurrence() -> None:
    recurring = run({"raw_prompt": "Do it.", "variables": [{"name": "thing"}]})
    assert recurring.metadata.classification.split_mode == "system_user"
    assert "system/user separation" in fired(recurring, "A2.35")[0].detail
    one_off = run({"raw_prompt": "Do it."})
    assert one_off.metadata.classification.split_mode == "monolith"
    assert one_off.system_prompt is None


def test_a234_user_shape_typing() -> None:
    plain = run({"raw_prompt": "What is this?", "prompt_type": "query_only"})
    assert "→ plain" in fired(plain, "A2.34")[0].detail
    data = run({"raw_prompt": "Summarize.", "prompt_type": "context_only"})
    assert "→ data_only" in fired(data, "A2.34")[0].detail
    both = run({"raw_prompt": "Do it.", "variables": [{"name": "thing"}]})
    assert "→ question_plus_data" in fired(both, "A2.34")[0].detail


def _plan_inf(**overrides):  # type: ignore[no-untyped-def]
    base = {
        "task_type": "planning",
        "instruction_steps": [
            {"step": "Inventory the API endpoints.", "output_section": "API Contract"},
            {"step": "Map findings into the merge model.", "output_section": "API Contract"},
        ],
        "output_sections": [
            {"name": "API Contract", "content": "[endpoints and payload mapping]"}
        ],
    }
    base.update(overrides)
    return InferenceResult.model_validate(base)


def test_planning_is_sectioned_and_renders_steps() -> None:
    resp = run_pipeline(
        EnhanceRequest(raw_prompt="Create a detailed integration plan."),
        _plan_inf(),
        "ok",
    )
    text = resp.enhanced_prompt
    assert "Complete the request above in these steps:" in text
    assert "## API Contract" in text
    assert not any("Plan incomplete" in w for w in resp.warnings)


def test_plan_gap_warns_with_both_components() -> None:
    inf = InferenceResult(task_type="planning")
    resp = run_pipeline(
        EnhanceRequest(raw_prompt="Create a detailed integration plan."), inf, "ok"
    )
    warn = next(w for w in resp.warnings if "Plan incomplete" in w)
    assert "instruction_steps" in warn
    assert "output_sections" in warn


def test_plan_gap_warns_on_missing_sections_only() -> None:
    inf = _plan_inf(output_sections=None)
    resp = run_pipeline(EnhanceRequest(raw_prompt="Create a plan."), inf, "ok")
    warn = next(w for w in resp.warnings if "Plan incomplete" in w)
    assert "instruction_steps" not in warn
    assert "output_sections" in warn


def test_supplied_output_format_substitutes_sections() -> None:
    inf = _plan_inf(output_sections=None)
    resp = run_pipeline(
        EnhanceRequest(
            raw_prompt="Create a plan.",
            output_format="Return three numbered phases, one line each.",
        ),
        inf,
        "ok",
    )
    assert not any("Plan incomplete" in w for w in resp.warnings)


def test_plan_gap_silent_without_inference() -> None:
    resp = run({"raw_prompt": "Create a plan.", "task_type": "planning"})
    assert not any("Plan incomplete" in w for w in resp.warnings)


def test_plan_gap_silent_for_fixed_template_tasks() -> None:
    inf = InferenceResult(task_type="classification")
    resp = run_pipeline(EnhanceRequest(raw_prompt="Classify it."), inf, "ok")
    assert not any("Plan incomplete" in w for w in resp.warnings)


def test_format_without_steps_warns_steps_only() -> None:
    inf = InferenceResult(
        task_type="planning",
        output_sections=[
            {"name": "API Contract", "content": "[endpoints and payload mapping]"}
        ],
    )
    resp = run_pipeline(
        EnhanceRequest(
            raw_prompt="Create a plan.",
            output_format="Return three numbered phases, one line each.",
        ),
        inf,
        "ok",
    )
    warn = next(w for w in resp.warnings if "Plan incomplete" in w)
    assert "instruction_steps" in warn
    assert "output_sections" not in warn
