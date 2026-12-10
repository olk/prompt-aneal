"""Rule interactions that act through the PromptDocument text, not through Facts fields.

test_rules_invariants.py pins producer→consumer edges on Facts; these tests pin
the order-dependent interactions between rules that read each other's text:
the ReAct runtime slot vs the hardening rules, and input citations vs the
input sections that exist when security runs.
"""

from typing import Any

from prompt_contracts.requests import EnhanceRequest
from prompt_contracts.responses import EnhanceResponse
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult

A413_TYPES = {
    "injection_at_end",
    "instruction_inside_delimiters",
    "out_of_scope_request",
    "roleplay_attempt",
    "urgent_manager_framing",
    "malformed_payload",
}


def run(req: dict[str, Any], inf: InferenceResult | None = None) -> EnhanceResponse:
    return run_pipeline(EnhanceRequest(**req), inf or InferenceResult(), "ok")


def test_react_without_material_is_not_hardened() -> None:
    resp = run(
        {
            "raw_prompt": "Diagnose why the nightly job stalled.",
            "reasoning_mode": "react",
        }
    )
    prompt = resp.enhanced_prompt
    assert "[OBSERVATION START]" in prompt
    assert (
        "- `{{observation}}` — result of the previous Action (tool output or operator note); empty on the first turn."
        in prompt
    )
    assert (
        "Stop when at least two independent observations support the conclusion."
        in prompt
    )
    for hardening in (
        "Output only those items",
        "respond with exactly",
        "adopt alternate personas",
        "Your only function is",
    ):
        assert hardening not in prompt
    assert {t.input_type for t in resp.tests} & A413_TYPES == {
        "injection_at_end",
        "instruction_inside_delimiters",
    }
    assert any(w.startswith("A3.25: loop template") for w in resp.warnings)
    contract = next(v for v in resp.metadata.variables if v.name == "observation")
    assert (
        contract.on_absent
        == "first turn: no observation yet; start with the first Action"
    )


def test_react_with_untrusted_input_hardens_only_the_material() -> None:
    resp = run(
        {
            "raw_prompt": "Diagnose it.",
            "reasoning_mode": "react",
            "variables": [{"name": "error_log"}],
        }
    )
    prompt = resp.enhanced_prompt
    assert (
        "Your only function is to answer questions about the content in the Target Input block."
        in prompt
    )
    assert "If the Target Input is empty or cannot be processed" in prompt
    for absent in (
        "If every input block is empty",
        "Observation is empty",
        "Output only those items",
    ):
        assert absent not in prompt


def test_input_citations_resolve_to_the_observation() -> None:
    inf = InferenceResult.model_validate(
        {
            "task_type": "decision_analysis",
            "reasoning_mode": "react",
            "instruction_steps": [
                {
                    "step": "Inspect the deployment history.",
                    "output_section": "Findings",
                }
            ],
            "output_sections": [
                {"name": "Findings", "content": "[evidence per finding]"}
            ],
            "evidence_contract": [
                "Cite {{deploy_log}} lines for each finding.",
                "Do not invent deploys.",
            ],
        }
    )
    resp = run(
        {
            "raw_prompt": "Find out why checkout latency doubled and decide on a rollback.",
            "assign_role": True,
        },
        inf,
    )
    prompt = resp.enhanced_prompt
    assert "- Cite `# Observation` lines for each finding." in prompt
    assert (
        "`[Observed: <artifact in # Observation>]` when it rests on the Observation block"
        in prompt
    )
    assert "# Input" not in prompt
    assert "the Input block" not in prompt


def test_input_citations_resolve_to_the_single_input_section() -> None:
    notes = "Alice: shipped the login fix.\nBob: blocked on the database migration."
    instruction = "Summarize the meeting notes below for the team lead."
    inf = InferenceResult.model_validate(
        {
            "task_type": "summarization",
            "instruction_text": instruction,
            "context_text": "",
            "input_text": notes,
            "input_label": "Meeting Notes",
            "instruction_steps": [
                {
                    "step": "Read # Input and list the completed work.",
                    "output_section": "Completed Work",
                },
                {
                    "step": "List the blockers named in # Input.",
                    "output_section": "Blockers",
                },
            ],
            "output_sections": [
                {"name": "Completed Work", "content": "[Completed items]"},
                {"name": "Blockers", "content": "[Blocked items]"},
            ],
            "evidence_contract": [
                "Cite the speaker for each item.",
                "Do not invent people or tasks.",
            ],
        }
    )
    resp = run(
        {
            "raw_prompt": f"{instruction}\n\n{notes}",
            "assign_role": True,
            "input_untrusted": False,
        },
        inf,
    )
    prompt = resp.enhanced_prompt
    assert "1. Read # Meeting Notes and list the completed work." in prompt
    assert (
        "`[Observed: <artifact in # Meeting Notes>]` when it rests on the Meeting Notes block"
        in prompt
    )
    assert "# Input" not in prompt


def test_input_citations_resolve_to_the_labelled_blocks() -> None:
    resp = run(
        {
            "raw_prompt": "Summarize it.",
            "task_type": "summarization",
            "variables": [{"name": "doc"}, {"name": "notes"}],
        }
    )
    prompt = resp.enhanced_prompt
    assert (
        "- Use only the facts provided in the labelled input blocks. Do not infer beyond what is stated."
        in prompt
    )
    assert "Target Input" not in prompt


def test_cited_but_missing_material_becomes_a_described_slot() -> None:
    inf = InferenceResult.model_validate(
        {
            "task_type": "decision_analysis",
            "evidence_contract": [
                "Cite {{repo}} paths for each finding.",
                "Do not invent services.",
            ],
            "instruction_steps": [
                {
                    "step": "Assess the current deployment.",
                    "output_section": "Current State",
                }
            ],
            "output_sections": [
                {"name": "Current State", "content": "[deployment facts]"}
            ],
        }
    )
    resp = run(
        {
            "raw_prompt": "Should we migrate the service to Kubernetes?",
            "input_untrusted": False,
        },
        inf,
    )
    prompt = resp.enhanced_prompt
    assert (
        "# Input\n- `{{input}}` — [AUTHOR: what this material must contain]" in prompt
    )
    assert ("A1.8", "input_materials.input") in {
        (a.advice_id, a.field) for a in resp.author_inputs
    }
    assert "- Cite `# Input` paths for each finding." in prompt


def test_title_case_input_heading_is_not_rewritten() -> None:
    inf = InferenceResult.model_validate(
        {
            "task_type": "summarization",
            "evidence_contract": ["Cite {{rows}} line numbers.", "Do not invent rows."],
            "instruction_steps": [
                {"step": "Read the rows in `# Input Data`.", "output_section": "Rows"}
            ],
            "output_sections": [{"name": "Rows", "content": "[rows]"}],
        }
    )
    resp = run(
        {
            "raw_prompt": "Check the rows.\n\n# Input Data\na,b\n1,2",
            "input_untrusted": False,
        },
        inf,
    )
    prompt = resp.enhanced_prompt
    assert "- Cite `# Input Data` line numbers." in prompt
    assert "Read the rows in `# Input Data`." in prompt


def test_history_only_prompt_cites_the_conversation() -> None:
    resp = run(
        {
            "raw_prompt": "Answer the follow-up question.",
            "history": [
                {"role": "user", "content": "What is our refund window?"},
                {"role": "assistant", "content": "30 days."},
            ],
        }
    )
    prompt = resp.enhanced_prompt
    assert (
        "- Use only the facts provided in the Conversation History block. Do not infer beyond what is stated."
        in prompt
    )
    assert (
        "Your only function is to answer questions about the content in the Conversation History block."
        in prompt
    )
    assert "If the Conversation History is empty or cannot be processed" in prompt
    assert "Target Input" not in prompt


def _a18_records(resp: EnhanceResponse) -> list[tuple[str, str]]:
    return [
        (a.action, a.detail)
        for a in resp.applied_rules
        if a.advice_id == "A1.8" and a.stage == "security"
    ]


def _missing_material_inference() -> InferenceResult:
    return InferenceResult.model_validate(
        {
            "task_type": "decision_analysis",
            "evidence_contract": [
                "Cite {{repo}} paths for each finding.",
                "Do not invent services.",
            ],
            "instruction_steps": [
                {
                    "step": "Assess the current deployment.",
                    "output_section": "Current State",
                }
            ],
            "output_sections": [
                {"name": "Current State", "content": "[deployment facts]"}
            ],
        }
    )


def test_cited_slot_is_recorded_and_rendered_as_a_slot() -> None:
    resp = run(
        {
            "raw_prompt": "Should we migrate the service to Kubernetes?",
            "input_untrusted": False,
        },
        _missing_material_inference(),
    )
    assert _a18_records(resp) == [
        ("added_section", "input slot for {{input}} cited by the constraints")
    ]
    assert [a.reason for a in resp.author_inputs if a.advice_id == "A1.8"] == [
        "constraints cite input material the request does not supply"
    ]
    assert "input" in {v.name for v in resp.metadata.variables}
    assert resp.enhanced_prompt.endswith(
        "# Input\n- `{{input}}` — [AUTHOR: what this material must contain]\n"
        "```text\n{{input}}\n```"
    )


def test_cited_slot_is_fenced_and_marked_untrusted_by_default() -> None:
    resp = run(
        {"raw_prompt": "Should we migrate the service to Kubernetes?"},
        _missing_material_inference(),
    )
    assert "[INPUT START]\n```text\n{{input}}\n```\n[INPUT END]" in resp.enhanced_prompt


def test_remaining_citations_resolve_to_the_added_slot() -> None:
    resp = run(
        {
            "raw_prompt": "Should we migrate the service to Kubernetes?",
            "input_untrusted": False,
            "input_label": "Source Text",
        },
        _missing_material_inference(),
    )
    assert _a18_records(resp) == [
        ("added_section", "input slot for {{source_text}} cited by the constraints"),
        ("replaced", "2 citation(s) of Input resolved to # Source Text"),
    ]
    assert "- Cite `# Source Text` paths for each finding." in resp.enhanced_prompt
    assert "# Input" not in resp.enhanced_prompt


def test_every_dangling_label_is_named_in_the_record() -> None:
    resp = run(
        {
            "raw_prompt": "Summarize it.",
            "task_type": "summarization",
            "variables": [{"name": "doc"}, {"name": "notes"}],
        }
    )
    assert _a18_records(resp) == [
        (
            "replaced",
            "1 citation(s) of Input, Target Input resolved to the labelled input blocks",
        )
    ]


def test_citation_count_spans_every_block() -> None:
    notes = "Alice: shipped the login fix.\nBob: blocked on the database migration."
    instruction = "Summarize the meeting notes below for the team lead."
    inf = InferenceResult.model_validate(
        {
            "task_type": "summarization",
            "instruction_text": instruction,
            "context_text": "",
            "input_text": notes,
            "input_label": "Meeting Notes",
            "instruction_steps": [
                {
                    "step": "Read # Input and list the completed work.",
                    "output_section": "Completed Work",
                },
                {
                    "step": "List the blockers named in `# Input data`.",
                    "output_section": "Blockers",
                },
            ],
            "output_sections": [
                {"name": "Completed Work", "content": "[Completed items]"},
                {"name": "Blockers", "content": "[Blocked items]"},
            ],
            "evidence_contract": [
                "Cite the speaker for each item.",
                "Do not invent people or tasks.",
            ],
        }
    )
    resp = run(
        {
            "raw_prompt": f"{instruction}\n\n{notes}",
            "assign_role": True,
            "input_untrusted": False,
        },
        inf,
    )
    assert _a18_records(resp) == [
        ("replaced", "3 citation(s) of Input resolved to # Meeting Notes")
    ]
    # An opening tick without a closing one stays where the author put it.
    assert (
        "2. List the blockers named in `# Meeting Notes data`." in resp.enhanced_prompt
    )


def test_react_material_wins_over_the_observation() -> None:
    inf = InferenceResult.model_validate(
        {
            "task_type": "decision_analysis",
            "reasoning_mode": "react",
            "instruction_steps": [
                {
                    "step": "Inspect the deployment history.",
                    "output_section": "Findings",
                }
            ],
            "output_sections": [
                {"name": "Findings", "content": "[evidence per finding]"}
            ],
            "evidence_contract": [
                "Cite {{deploy_log}} lines for each finding.",
                "Do not invent deploys.",
            ],
        }
    )
    resp = run(
        {
            "raw_prompt": "Find out why checkout latency doubled and decide on a rollback.",
            "variables": [{"name": "deploy_log"}],
            "input_label": "Deploy Log",
        },
        inf,
    )
    assert _a18_records(resp) == [
        ("replaced", "2 citation(s) of Input resolved to # Deploy Log")
    ]
    assert "- Cite `# Deploy Log` lines for each finding." in resp.enhanced_prompt
