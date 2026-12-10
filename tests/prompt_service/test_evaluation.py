"""Evaluation arithmetic: fence extraction, rubric totals, tie band, sign-test gate, judge parsing."""

import json

import pytest

from prompt_service.evaluation import (
    extract_last_fence,
    gate_verdict,
    judge_user,
    pair_outcome,
    parse_scores,
    sign_test_p,
    summarise,
    weighted_total,
)


def test_extract_last_fence_prefers_the_last_quad_fence() -> None:
    text = "intro\n````markdown\n# One\n````\ntail\n````markdown\n# Two\n````\n"
    assert extract_last_fence(text) == "# Two"


def test_extract_last_fence_triple_and_none() -> None:
    assert extract_last_fence("```markdown\n# One\n```") == "# One"
    assert extract_last_fence("  # One\n") == "# One"


def test_weighted_total_matches_the_judgment_table() -> None:
    a = {
        "task_fidelity": 5,
        "factual_correctness": 3.75,
        "evidence_discipline": 3.5,
        "decision_quality": 2.5,
        "actionability": 5,
        "executability": 3.5,
    }
    b = {
        "task_fidelity": 4,
        "factual_correctness": 2.5,
        "evidence_discipline": 1,
        "decision_quality": 4,
        "actionability": 3,
        "executability": 2.5,
    }
    assert weighted_total(a) == 3.8125
    assert weighted_total(b) == 2.875


def test_pair_outcome_win_loss_and_tie_band() -> None:
    assert pair_outcome([3.9, 3.8], [3.0, 3.0]) == "win"
    assert pair_outcome([3.4, 3.4], [3.5, 3.5]) == "loss"
    assert pair_outcome([3.54, 3.54], [3.5, 3.5]) == "tie"
    assert pair_outcome([3.56, 3.56], [3.5, 3.5]) == "win"
    assert pair_outcome([3.5, 3.5], [3.54, 3.54]) == "tie"
    # Kills TIE_BAND 0.05 -> 0.06 (diff 0.051 wins only under the 0.05 band).
    assert pair_outcome([3.551, 3.551], [3.5, 3.5]) == "win"
    # Kills `< TIE_BAND` -> `<= TIE_BAND` (float-exact 0.05 diff wins only with `<`).
    assert pair_outcome([0.05], [0.0]) == "win"


def test_sign_test_p_literals() -> None:
    assert sign_test_p(20, 10) == pytest.approx(0.04937, abs=1e-5)
    assert sign_test_p(19, 11) == pytest.approx(0.10024, abs=1e-5)
    assert sign_test_p(15, 0) == pytest.approx(1 / 32768)


@pytest.mark.parametrize(
    ("wins", "losses", "ties", "passed"),
    [
        (20, 10, 0, True),
        (19, 11, 0, False),
        (17, 7, 6, True),
        (10, 2, 18, False),
        (53, 35, 0, True),
        (52, 35, 0, False),
        (0, 0, 30, False),
    ],
)
def test_gate_verdict_literals(wins: int, losses: int, ties: int, passed: bool) -> None:
    assert gate_verdict(wins, losses, ties)[0] is passed


def test_judge_user_wraps_all_three_blocks() -> None:
    user = judge_user("raw\n", " first ", "second\n")
    assert (
        user
        == "<raw_request>\nraw\n</raw_request>\n\n<prompt_1>\nfirst\n</prompt_1>\n\n<prompt_2>\nsecond\n</prompt_2>"
    )


def test_parse_scores_accepts_and_rejects() -> None:
    card = {
        "task_fidelity": 4,
        "factual_correctness": 3,
        "evidence_discipline": 2,
        "decision_quality": 5,
        "actionability": 4,
        "executability": 3,
        "rationale": "ok",
    }
    scores = parse_scores(
        "```json\n" + json.dumps({"prompt_1": card, "prompt_2": card}) + "\n```"
    )
    assert scores["prompt_2"]["decision_quality"] == 5.0
    with pytest.raises(ValueError, match="prompt_1.executability=6.0 outside 1..5"):
        parse_scores(
            json.dumps({"prompt_1": {**card, "executability": 6}, "prompt_2": card})
        )
    with pytest.raises(KeyError):
        parse_scores(json.dumps({"prompt_1": {"task_fidelity": 4}}))


def test_summarise_counts_voids_and_guards_decision_quality() -> None:
    card = {
        "task_fidelity": 4,
        "factual_correctness": 3,
        "evidence_discipline": 3,
        "decision_quality": 2,
        "actionability": 4,
        "executability": 3,
    }
    strong = {**card, "decision_quality": 4}
    results = [
        {
            "id": "a",
            "outcome": "win",
            "service_scores": [strong, strong],
            "baseline_scores": [card, card],
        },
        {
            "id": "b",
            "outcome": "loss",
            "service_scores": [strong, strong],
            "baseline_scores": [card, card],
        },
        {"id": "c", "outcome": "void"},
    ]
    summary = summarise(results)
    assert (summary["wins"], summary["losses"], summary["ties"], summary["voids"]) == (
        1,
        1,
        0,
        1,
    )
    assert summary["dimensions"]["service"]["decision_quality"] == 4.0
    assert summary["dimensions"]["baseline"]["task_fidelity"] == 4.0
    assert summary["passed"] is False
    assert "decisive pairs" in summary["reason"]
    weak = [
        {
            "id": "a",
            "outcome": "win",
            "service_scores": [card, card],
            "baseline_scores": [strong, strong],
        }
    ]
    assert summarise(weak)["reason"].endswith("decision_quality regressed")
