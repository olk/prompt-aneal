"""Opt-out of the parts some LLMs refuse: validation/rollout and the ReAct loop with `# Observation`."""

import re
from typing import Any

import pytest

from prompt_contracts.requests import EnhanceRequest
from prompt_contracts.responses import EnhanceResponse
from prompt_service.core.detect import without_validation_rollout
from prompt_service.core.passes.classify import build_facts
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.litellm_inference import SYSTEM_PROMPT
from prompt_service.llm.port import InferenceResult

ROLLOUT_WORDS = re.compile(r"(?i)validation|roll-?out")
REACT_TRACES = (
    "# Observation",
    "{{observation}}",
    "[OBSERVATION START]",
    "Thought",
    "Action",
    "observations",
)


def _plan(
    steps: list[tuple[str, str]], sections: list[str], **inferred: object
) -> InferenceResult:
    return InferenceResult.model_validate(
        {
            "task_type": "planning",
            "instruction_steps": [
                {"step": step, "output_section": section} for step, section in steps
            ],
            "output_sections": [
                {"name": name, "content": f"[content {i}]"}
                for i, name in enumerate(sections)
            ],
            **inferred,
        }
    )


PLAN = _plan(
    [
        ("List the gaps.", "Gap Analysis"),
        ("Order the phases.", "Migration Phases"),
        (
            "Define validation and rollout, including build checks.",
            "Validation and Rollout",
        ),
    ],
    ["Gap Analysis", "Migration Phases", "Validation and Rollout"],
)


def _run(inf: InferenceResult, **request: Any) -> EnhanceResponse:
    return run_pipeline(
        EnhanceRequest(**{"raw_prompt": "Plan the migration.", **request}), inf, "ok"
    )


def _left_out(resp: EnhanceResponse) -> list[str]:
    prefix = "A2.13: validation and rollout are switched off, so the plan leaves out: "
    return [w.removeprefix(prefix) for w in resp.warnings if w.startswith(prefix)]


def _details(resp: EnhanceResponse, advice_id: str) -> list[tuple[str, str]]:
    return [
        (a.action, a.detail) for a in resp.applied_rules if a.advice_id == advice_id
    ]


# --- validation and rollout ---


def test_validation_and_rollout_kept_by_default() -> None:
    text = _run(PLAN).enhanced_prompt
    assert "3. Define validation and rollout, including build checks." in text
    assert "## Validation and Rollout\n[content 2]" in text


def test_opt_out_removes_the_section_and_its_step() -> None:
    resp = _run(PLAN, include_validation_rollout=False)
    text = resp.enhanced_prompt
    assert not ROLLOUT_WORDS.search(text)
    assert "1. List the gaps.\n2. Order the phases." in text
    assert "## Gap Analysis\n[content 0]\n\n## Migration Phases\n[content 1]" in text
    # A dropped section must not come back as an unfilled one, nor count as a gap.
    assert "[AUTHOR: what this section contains]" not in text
    assert not any("A2.3" in w or "Plan incomplete" in w for w in resp.warnings)
    assert _left_out(resp) == [
        "section 'Validation and Rollout'; step 'Define validation and rollout, including build checks.'"
    ]
    assert _details(resp, "A2.13")[0][1].endswith(
        "; switched off by the request: Validation and Rollout"
    )


def test_opt_out_keeps_what_follows_a_dropped_part() -> None:
    steps = [
        ("Specify checks.", "Validation"),
        ("Define validation and rollout.", "Risks"),
        ("Set the order.", "Rollout"),
        ("List the risks.", "Risks"),
    ]
    text = _run(
        _plan(steps, ["Validation", "Rollout", "Risks"]),
        include_validation_rollout=False,
    ).enhanced_prompt
    assert "in these steps:\n1. List the risks.\n" in text
    assert "# Output Format\n## Risks\n[content 2]" in text


def test_switched_off_sections_are_recorded() -> None:
    def detail(**request: Any) -> str:
        return _details(_run(InferenceResult(), **request), "A2.13")[0][1]

    default = detail()
    assert "switched off" not in default
    assert (
        detail(include_validation_rollout=False, include_observation=False)
        == f"{default}; switched off by the request: Validation and Rollout, Observation"
    )


ASKED = _plan(
    [
        ("Define validation and rollout per region.", "Regions"),
        ("Sequence the rollout across regions.", "Rollout Phases"),
        ("Check each region.", "Validation"),
    ],
    ["Regions", "Rollout Phases", "Validation"],
)


@pytest.mark.parametrize(
    "request_fields",
    [
        {"raw_prompt": "Create a rollout plan for 3 regions."},
        {"raw_prompt": "Plan how we roll out the login page."},
        {"raw_prompt": "Plan it. We are rolling-out in March."},
        {"raw_prompt": "Plan how to validate the import."},
        {"raw_prompt": "Plan the import.", "dimensions": ["Risks", "Rollout"]},
        {"raw_prompt": "Plan it.", "output_format": "Two parts: phases, validation."},
    ],
)
def test_opt_out_leaves_alone_what_the_author_asks_for(
    request_fields: dict[str, Any],
) -> None:
    request = {"risk_level": "high", **request_fields}
    resp = _run(ASKED, include_validation_rollout=False, **request)
    assert resp.model_dump(exclude={"changelog_stub", "metadata"}) == _run(
        ASKED, **request
    ).model_dump(exclude={"changelog_stub", "metadata"})
    assert "Sequence the rollout across regions." in resp.enhanced_prompt


@pytest.mark.parametrize(
    "raw_prompt",
    [
        "Invalidate the payroll cache.",
        "We rolled back. Plan the move.",
        "Roll the dice.",
    ],
)
def test_similar_words_do_not_ask_for_validation_or_rollout(raw_prompt: str) -> None:
    resp = _run(ASKED, raw_prompt=raw_prompt, include_validation_rollout=False)
    assert _left_out(resp) == [
        "section 'Rollout Phases'; section 'Validation'; step 'Define validation and rollout per region.'; step 'Sequence the rollout across regions.'; step 'Check each region.'"
    ]


@pytest.mark.parametrize(
    ("raw_prompt", "step", "section"),
    [
        (
            "Ship the login page to eu and us.",
            "Define the staged rollout phases.",
            "Staged Rollout Phases",
        ),
        ("Plan tests for the parser.", "Order the runs.", "Testing and Validation"),
    ],
)
def test_opt_out_keeps_a_lone_phase_asked_for_in_other_words(
    raw_prompt: str, step: str, section: str
) -> None:
    inf = _plan([("List the risks.", "Risks"), (step, section)], ["Risks", section])
    resp = _run(inf, raw_prompt=raw_prompt, include_validation_rollout=False)
    assert f"2. {step}" in resp.enhanced_prompt
    assert f"## {section}\n[content 1]" in resp.enhanced_prompt
    assert _left_out(resp) == []


def test_opt_out_removes_a_closing_section_only_a_step_names() -> None:
    steps = [("List the gaps.", "Gaps"), ("Check it.", "Validation and Rollout")]
    resp = _run(_plan(steps, ["Gaps"]), include_validation_rollout=False)
    assert not ROLLOUT_WORDS.search(resp.enhanced_prompt)
    assert _left_out(resp) == ["step 'Check it.'"]


def test_opt_out_keeps_the_phases_of_a_merged_section() -> None:
    merged = "Phased Implementation, Validation, and Rollout"
    inf = _plan([("Sequence the work into phases.", merged)], [merged])
    text = _run(inf, include_validation_rollout=False).enhanced_prompt
    assert "## Phased Implementation\n[content 0]" in text
    assert "1. Sequence the work into phases." in text
    assert not ROLLOUT_WORDS.search(text)


@pytest.mark.parametrize(
    "step",
    [
        "Define validation and rollout covering builds and tests.",
        "Define per-phase validation and rollout, including build checks.",
        "Specify validation, testing, and roll-out for the phases.",
        "Close with the staged validation & rollout.",
    ],
)
def test_opt_out_removes_a_step_no_section_presents(step: str) -> None:
    inf = _plan([("List the gaps.", ""), (step, "")], [], output_format="A report.")
    text = _run(inf, include_validation_rollout=False).enhanced_prompt
    assert "in these steps:\n1. List the gaps.\n" in text
    assert step not in text


def test_opt_out_leaves_validation_as_a_subject_alone() -> None:
    steps = [
        ("Define validation rules for each field.", "Validation Rules"),
        ("Design the input validation messages.", "Input Validation Design"),
        ("Roll out the red carpet in the scene.", "Release Notes"),
    ]
    names = ["Validation Rules", "Input Validation Design", "Release Notes"]
    text = _run(_plan(steps, names), include_validation_rollout=False).enhanced_prompt
    for step, name in steps:
        assert step in text
        assert f"## {name}\n" in text


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Validation and Rollout", ""),
        ("Validation & Rollout Plan", ""),
        ("Rollout/Rollback", "Rollback"),
        ("Validation/Roll Out Sequence", ""),
        ("Next Validation Steps", ""),
        ("Per-Phase Validation", ""),
        ("Testing, Validation, and Roll-Out", "Testing"),
        ("Risks, Phases, Validation and Rollout", "Risks, Phases"),
        ("Risks, Validation, and Open Questions", "Risks, Open Questions"),
        ("Validation + Rollout", ""),
        ("Migration/Rollout", "Migration"),
        # What stays is copied as written, separators inside a term included.
        ("C++23 Adoption and Rollout", "C++23 Adoption"),
        ("C++ Validation and Rollout", "C++ Validation"),
        ("I/O Paths, Q&A, and Rollout", "I/O Paths, Q&A"),
        ("Brand & Android Design and Rollout", "Brand & Android Design"),
        ("Verification", "Verification"),
        ("Testing and Deployment", "Testing and Deployment"),
        ("Validation Rules", "Validation Rules"),
        ("Risks & Open Questions", "Risks & Open Questions"),
        ("", ""),
    ],
)
def test_without_validation_rollout(name: str, expected: str) -> None:
    # The other name makes the pair complete, whatever the tested one holds.
    rest = without_validation_rollout([name, "Validation and Rollout"])
    assert rest[name] == expected


@pytest.mark.parametrize(
    ("names", "left"),
    [
        (["Validation", "Staged Rollout Plan", "Risks"], ["", "", "Risks"]),
        (["Validation", "Rules", "Risks"], ["Validation", "Rules", "Risks"]),
        (["Rollout Plan", "Roll-Out Order"], ["Rollout Plan", "Roll-Out Order"]),
        (["Rollout", "Input Validation Rules"], ["Rollout", "Input Validation Rules"]),
        ([], []),
    ],
)
def test_only_validation_and_rollout_together_are_the_closing_part(
    names: list[str], left: list[str]
) -> None:
    assert without_validation_rollout(names) == dict(zip(names, left, strict=True))


def test_opt_out_filters_inferred_dimensions_only() -> None:
    dimensions = ["Preparation", "Validation", "Rollout"]
    inf = _plan([("Define validation and rollout.", "")], [], dimensions=dimensions)
    off = EnhanceRequest(raw_prompt="Plan it.", include_validation_rollout=False)
    facts = build_facts(off, inf)
    assert (facts.dimensions, facts.dimensions_source) == (["Preparation"], "llm")
    assert facts.left_out == [
        "step 'Define validation and rollout.'",
        "dimension 'Validation'",
        "dimension 'Rollout'",
    ]
    only = InferenceResult(task_type="planning", dimensions=["Validation & Rollout"])
    facts = build_facts(off, only)
    assert (facts.dimensions, facts.dimensions_source) == (None, "none")
    asked = off.model_copy(update={"dimensions": dimensions})
    assert build_facts(asked, inf).dimensions == dimensions


def test_opt_out_does_not_alter_the_inference_result() -> None:
    before = PLAN.model_copy(deep=True)
    _run(PLAN, include_validation_rollout=False)
    assert PLAN == before


def test_opt_out_reaches_the_plan_chain_template() -> None:
    request = {"task_type": "planning", "risk_level": "high"}
    on = _run(InferenceResult(), **request).chain_templates
    off = _run(
        InferenceResult(), include_validation_rollout=False, **request
    ).chain_templates
    assert on is not None and off is not None
    for template in (off.step1_assessment, off.step2_plan):
        assert (
            "You are a senior technical lead planning a high-risk change." in template
        )
    assert (
        "with Phase 1, Phase 2, a checkpoint, and rollout and rollback steps."
        in on.step2_plan
    )
    assert on.step2_plan.endswith("## Checkpoint\n## Rollout and rollback")
    assert "with Phase 1, Phase 2 and a checkpoint." in off.step2_plan
    assert off.step2_plan.endswith("## Checkpoint")


# --- observation ---


@pytest.mark.parametrize("source", ["request", "llm"])
def test_opt_out_removes_the_whole_react_loop(source: str) -> None:
    request = {"reasoning_mode": "react"} if source == "request" else {}
    inf = InferenceResult(reasoning_mode="react" if source == "llm" else None)
    assert "# Observation" in _run(inf, **request).enhanced_prompt
    resp = _run(inf, include_observation=False, **request)
    for trace in REACT_TRACES:
        assert trace not in resp.enhanced_prompt
    assert "observation" not in {v.name for v in resp.metadata.variables}
    assert resp.metadata.reasoning["mode"] == "direct"
    assert _details(resp, "A3.26") == [
        (
            "downgraded",
            "ReAct loop left out: the request switches the Observation section off",
        ),
        ("metadata", "reasoning route: direct"),
    ]
    assert not _details(resp, "A3.25")
    # Only a caller who asked for the loop needs to be told it is gone.
    assert [w for w in resp.warnings if w.startswith("A3.26")] == (
        [
            "A3.26: reasoning mode react needs the Observation section, which the request switches off; the prompt stays direct"
        ]
        if source == "request"
        else []
    )


def test_observation_opt_out_leaves_other_reasoning_modes_alone() -> None:
    resp = _run(InferenceResult(), include_observation=False, reasoning_mode="cot")
    assert resp.metadata.reasoning["mode"] == "cot"
    assert "Assess each section of the Output Format" in resp.enhanced_prompt
    assert _details(resp, "A3.26") == [("metadata", "reasoning route: cot")]


# --- inference contract ---


def test_inference_prompt_names_existing_request_fields() -> None:
    named = set(re.findall(r"\brequest\.([a-z_]+)", SYSTEM_PROMPT))
    assert {"include_validation_rollout", "include_observation"} <= named
    assert named <= set(EnhanceRequest.model_fields)


def test_inference_prompt_lists_every_result_key() -> None:
    keys = next(
        line for line in SYSTEM_PROMPT.splitlines() if line.startswith("Response keys")
    )
    assert [
        k for k in InferenceResult.model_fields if not re.search(rf"\b{k}\b", keys)
    ] == []
