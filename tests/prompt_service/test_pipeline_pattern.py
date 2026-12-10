"""Pattern stage tests: A2.20, A2.22, A2.28, A2.29, A2.24, A2.26, A2.25, A2.30, A2.23, A2.27."""

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult


def run(req_dict, inf=None):
    return run_pipeline(EnhanceRequest(**req_dict), inf or InferenceResult())


def fired(resp, aid):
    return [a for a in resp.applied_rules if a.advice_id == aid]


def test_a220_assigns_role() -> None:
    resp = run({"raw_prompt": "Do it.", "assign_role": True})
    assert "# Role Assignment" in resp.enhanced_prompt
    assert (
        "You are a knowledge engineer with expertise in answering questions from provided material."
        in resp.enhanced_prompt
    )
    assert {(a.field) for a in resp.author_inputs if a.advice_id == "A2.20"} == {
        "role.domain"
    }


def test_a220_advisory_without_role() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert "assign_role=false" in fired(resp, "A2.20")[0].detail


def test_a222_fixed_schema_requested() -> None:
    resp = run(
        {
            "raw_prompt": "Answer it.",
            "variables": [{"name": "q"}],
        }
    )
    assert "[AUTHOR: 4–6 fixed fields as 'Label: [hint]' lines]" in resp.enhanced_prompt


def test_a222_defers_to_explicit_format() -> None:
    resp = run(
        {
            "raw_prompt": "Answer it.",
            "variables": [{"name": "q"}],
            "output_format": "Answer freely.",
        }
    )
    assert "[AUTHOR: 4–6 fixed fields" not in resp.enhanced_prompt
    assert not fired(resp, "A2.22")


def test_a222_validation_with_schema() -> None:
    resp = run(
        {
            "raw_prompt": "Summarize it.",
            "task_type": "summarization",
            "variables": [{"name": "doc"}],
            "dimensions": ["A", "B"],
        }
    )
    assert fired(resp, "A2.22")[0].action == "validation"


def test_a228_template_core() -> None:
    resp = run({"raw_prompt": "Do it.", "variables": [{"name": "thing"}]})
    assert "fixed core" in fired(resp, "A2.28")[0].detail


def test_a229_externalized_templates() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert "templates/" in fired(resp, "A2.29")[0].detail


def test_a224_self_reflection() -> None:
    resp = run(
        {
            "raw_prompt": "Assess this plan.",
            "task_type": "decision_analysis",
            "risk_level": "high",
        }
    )
    assert "Self-reflect on your response above." in resp.enhanced_prompt


def test_a226_refinement_chains() -> None:
    resp = run(
        {
            "raw_prompt": "Assess this plan.",
            "task_type": "decision_analysis",
            "risk_level": "high",
        }
    )
    assert "Based on your self-reflection above" in resp.enhanced_prompt


def test_a225_inversion_questions() -> None:
    resp = run(
        {"raw_prompt": "Review this design proposal.", "task_type": "decision_analysis"}
    )
    assert (
        "Generate 2-3 one-sentence challenging questions from these perspectives:"
        in resp.enhanced_prompt
    )


def test_a230_chain_templates() -> None:
    resp = run(
        {
            "raw_prompt": "Assess this plan.",
            "task_type": "decision_analysis",
            "risk_level": "high",
        }
    )
    assert resp.chain_templates is not None
    assert "{{change_request}}" in resp.chain_templates.step1_assessment
    assert "{{assessment_answers}}" in resp.chain_templates.step2_plan


def test_a223_repetition_advisory() -> None:
    resp = run({"raw_prompt": "Answer from context.", "risk_level": "high"})
    assert "A2.23" in fired(resp, "A2.23")[0].detail


def test_a227_batch_review_advisory() -> None:
    resp = run({"raw_prompt": "Assess this plan.", "task_type": "decision_analysis"})
    assert "Selected text" in fired(resp, "A2.27")[0].detail


def test_a227_validates_anchored_comments() -> None:
    resp = run(
        {
            "raw_prompt": 'Selected text: "the timeout" Comment: "raise it"',
            "task_type": "decision_analysis",
        }
    )
    assert fired(resp, "A2.27")[0].action == "validation"


def test_a224_no_reflection_below_high_risk() -> None:
    resp = run({"raw_prompt": "Assess this plan.", "task_type": "decision_analysis"})
    assert "Self-reflect" not in resp.enhanced_prompt


def test_a220_vowel_article() -> None:
    resp = run(
        {
            "raw_prompt": "Do it.",
            "assign_role": True,
            "role": {"profession": "Engineering Manager"},
        }
    )
    assert "You are an engineering manager with expertise in" in resp.enhanced_prompt
    resp = run(
        {
            "raw_prompt": "Do it.",
            "assign_role": True,
            "role": {"profession": "SRE consultant"},
        }
    )
    assert "You are an SRE consultant with expertise in" in resp.enhanced_prompt
    resp = run(
        {
            "raw_prompt": "Do it.",
            "assign_role": True,
            "role": {"profession": "user researcher"},
        }
    )
    assert "You are a user researcher with expertise in" in resp.enhanced_prompt


def test_a222_recognises_bare_label_choice() -> None:
    inf = InferenceResult(task_type="classification", allowed_values=["a", "b"])
    resp = run_pipeline(EnhanceRequest(raw_prompt="Classify it."), inf, "ok")
    assert "[AUTHOR: 4–6 fixed fields" not in resp.enhanced_prompt
    assert fired(resp, "A2.22")[0].action == "validation"
