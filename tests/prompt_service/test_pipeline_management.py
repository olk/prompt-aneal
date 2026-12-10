"""Management stage tests: A4.15–A4.24, A1.9, A1.11, A1.13."""

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult


def run(req_dict, inf=None):
    return run_pipeline(EnhanceRequest(**req_dict), inf or InferenceResult())


def fired(resp, aid):
    return [a for a in resp.applied_rules if a.advice_id == aid]


def test_a415_canonical_record() -> None:
    resp = run({"raw_prompt": "Do it.", "task_type": "summarization"})
    assert resp.metadata.name == "summarization-target_input"
    assert resp.metadata.status == "draft"
    assert resp.metadata.version == 1
    assert "summarization task for a general audience" in resp.metadata.description
    assert any(a.field == "owner" for a in resp.author_inputs if a.advice_id == "A4.15")


def test_a415_explicit_name_and_owner() -> None:
    resp = run({"raw_prompt": "Do it.", "name": "my-prompt", "owner": "team-a"})
    assert resp.metadata.name == "my-prompt"
    assert resp.metadata.owner == "team-a"


def test_a416_variable_contracts() -> None:
    resp = run(
        {
            "raw_prompt": "Do it.",
            "variables": [{"name": "doc", "type": "string", "source": "user", "max_length": 500}],
        }
    )
    (contract,) = [v for v in resp.metadata.variables if v.name == "doc"]
    assert contract.type == "string"
    assert contract.source == "user"
    assert contract.constraints == "max 500 characters"
    assert contract.on_absent == "respond with the fallback response"


def test_a417_generation_parameters() -> None:
    resp = run({"raw_prompt": "Classify it.", "task_type": "classification"})
    assert resp.metadata.parameters.temperature == 0.2
    assert "0.2" in resp.metadata.parameters.rationale


def test_a418_lifecycle() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert resp.metadata.lifecycle == "draft"
    assert resp.metadata.deploy_alias is None
    assert "prod alias" in resp.metadata.promotion


def test_a419_regression_tests_and_warning() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert len(resp.tests) >= 3
    assert any("A4.19" in w for w in resp.warnings)
    types = {t.input_type for t in resp.tests}
    assert {"typical", "edge", "format_check"} <= types


def test_a419_uses_inference_inputs() -> None:
    inf = InferenceResult(
        test_inputs=[{"input_type": "typical", "input": "real input", "expected_behavior": "works"}]
    )
    resp = run({"raw_prompt": "Do it."}, inf)
    assert any(t.input == "real input" for t in resp.tests)


def test_a420_approval_routing() -> None:
    low = run({"raw_prompt": "Do it.", "risk_level": "low"})
    assert low.metadata.approval.pattern == "minimal"
    high = run({"raw_prompt": "Do it.", "risk_level": "high"})
    assert high.metadata.approval.pattern == "structured"
    assert "intent alignment" in high.metadata.approval.checks


def test_a421_changelog_stub() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert resp.changelog_stub.version == 1
    assert "rules applied" in resp.changelog_stub.change_summary
    assert "repoint the prod alias" in resp.changelog_stub.rollback


def test_a422_health_signals() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert "tests with real inputs" in resp.metadata.health.test_coverage
    assert resp.metadata.health.suggested_action in ("add tests", "review")


def test_a423_retire_policy() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert resp.metadata.retire_policy["delete"] == "false"


def test_a424_guards() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert set(resp.metadata.guards) == {"store", "edits", "risky_change", "tests", "size", "tuning"}


def test_a424_mega_prompt_warns() -> None:
    resp = run({"raw_prompt": "Do this or that or the other thing."})
    assert any("A4.24" in w for w in resp.warnings)


def test_a19_variance_advisory() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert "What contract did I specify?" in fired(resp, "A1.9")[0].detail


def test_a111_surgery_advisory() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert "narrow criterion" in fired(resp, "A1.11")[0].detail


def test_a113_lifecycle_validation() -> None:
    resp = run({"raw_prompt": "Do it."})
    assert fired(resp, "A1.13")[0].action == "validation"
