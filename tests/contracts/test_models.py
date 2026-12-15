"""Contract tests for enums and request validation."""

import pytest
from pydantic import ValidationError

from prompt_contracts.enums import (
    PromptType,
    ReasoningMode,
    RiskLevel,
    ShotType,
    SplitMode,
    TaskType,
)
from prompt_contracts.requests import EnhanceRequest


def test_enum_wire_values() -> None:
    assert PromptType.query_only.value == "query_only"
    assert PromptType.context_only.value == "context_only"
    assert PromptType.query_context.value == "query_context"
    assert [t.value for t in TaskType] == [
        "summarization",
        "classification",
        "structured_extraction",
        "format_conversion",
        "domain_labeling",
        "question_answering",
        "decision_analysis",
        "planning",
        "open_generation",
    ]
    assert [s.value for s in ShotType] == ["zero_shot", "one_shot", "few_shot"]
    assert [r.value for r in RiskLevel] == ["low", "medium", "high"]
    assert [s.value for s in SplitMode] == ["auto", "monolith", "system_user"]
    assert [r.value for r in ReasoningMode] == ["auto", "direct", "cot", "react"]


def _ex(n: int) -> list[dict[str, str]]:
    return [{"input": f"in{i}", "output": f"out{i}"} for i in range(n)]


@pytest.mark.parametrize("n", [0, 2])
def test_one_shot_budget(n: int) -> None:
    with pytest.raises(ValidationError):
        EnhanceRequest(raw_prompt="x", shot_type="one_shot", examples=_ex(n))


@pytest.mark.parametrize("n", [1, 3])
def test_few_shot_budget(n: int) -> None:
    with pytest.raises(ValidationError):
        EnhanceRequest(raw_prompt="x", shot_type="few_shot", examples=_ex(n))


def test_bad_variable_name() -> None:
    with pytest.raises(ValidationError):
        EnhanceRequest(raw_prompt="x", variables=[{"name": "Job Title"}])


def test_duplicate_variable_names() -> None:
    with pytest.raises(ValidationError):
        EnhanceRequest(
            raw_prompt="x",
            variables=[{"name": "dup"}, {"name": "dup"}],
        )


def test_dimensions_max_4() -> None:
    with pytest.raises(ValidationError):
        EnhanceRequest(raw_prompt="x", dimensions=["a", "b", "c", "d", "e"])


def test_unknown_enum_value() -> None:
    with pytest.raises(ValidationError):
        EnhanceRequest(raw_prompt="x", task_type="telepathy")


def test_extra_field_rejected() -> None:
    with pytest.raises(ValidationError):
        EnhanceRequest(raw_prompt="x", nope="x")
