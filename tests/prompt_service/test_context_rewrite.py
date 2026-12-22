"""A2.6 context rewrite: the inferred wording replaces the author's raw text only when it is faithful."""

import pytest

from prompt_contracts.requests import EnhanceRequest
from prompt_contracts.responses import EnhanceResponse
from prompt_service.core.detect import rewrite_defect
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult

BACKGROUND = "We run the shop on 3 VMs, see @docs/setup.md"
TASK = "make a plan for move to k8s_cluster , must be done until 2027"
RAW = f"{BACKGROUND}\n{TASK}"
REWRITE = (
    "We run the shop on 3 VMs; see @docs/setup.md.\n"
    "The goal is a plan for the move to `k8s_cluster`. It must be done by 2027."
)


def _run(raw: str = RAW, status: str = "ok", **inferred: object) -> EnhanceResponse:
    inf = InferenceResult.model_validate(
        {
            "instruction_text": TASK,
            "context_text": BACKGROUND,
            "input_text": "",
            "primary_task": "Plan the move.",
            **inferred,
        }
    )
    return run_pipeline(EnhanceRequest(raw_prompt=raw), inf, status)


def _context(resp: EnhanceResponse) -> str:
    text = resp.enhanced_prompt
    start = text.index("# Additional Context\n") + len("# Additional Context\n")
    return text[start : text.index("\n\n# Instructions")]


def _kept_reason(resp: EnhanceResponse) -> list[str]:
    prefix = "A2.6: Additional Context keeps the original wording: "
    return [w.removeprefix(prefix) for w in resp.warnings if w.startswith(prefix)]


def test_rewrite_replaces_background_and_moved_instruction() -> None:
    resp = _run(context_rewrite=REWRITE)
    assert _context(resp) == REWRITE
    assert _kept_reason(resp) == []
    assert [
        a.detail
        for a in resp.applied_rules
        if a.advice_id == "A2.6" and a.action == "rewrote"
    ] == [
        "Additional Context reworded by the inference; numbers, paths, references and identifiers verified"
    ]


def test_rewrite_covers_a_request_the_inference_could_not_partition() -> None:
    raw = f"{TASK}\n{BACKGROUND}\nThanks"
    assert _context(_run(raw, context_rewrite=REWRITE)) == REWRITE


def test_rewrite_applies_to_an_author_written_context_section() -> None:
    raw = "# Additional Context\nold system , runs on 3 VMs\n\n# Instructions\nMigrate it."
    inf = InferenceResult(context_rewrite="The old system runs on 3 VMs.")
    resp = run_pipeline(EnhanceRequest(raw_prompt=raw), inf, "ok")
    assert _context(resp) == "The old system runs on 3 VMs."


def test_team_context_follows_the_rewrite() -> None:
    resp = _run(context_rewrite=REWRITE, missing_context=["the Kubernetes version"])
    assert _context(resp) == f"{REWRITE}\nTeam context: the Kubernetes version"


def test_rewrite_without_a_context_section_is_ignored() -> None:
    resp = run_pipeline(
        EnhanceRequest(raw_prompt="Explain DNS."),
        InferenceResult(context_rewrite="DNS is explained."),
        "ok",
    )
    assert "# Additional Context" not in resp.enhanced_prompt
    assert "DNS is explained." not in resp.enhanced_prompt


def test_long_rewrite_is_not_truncated() -> None:
    background = " ".join(f"fact number {i}" for i in range(400))
    rewrite = f"{background} and that is all."
    resp = _run(f"{background}\n{TASK}", context_rewrite=f"{rewrite}\n{TASK}")
    assert len(rewrite) > 2000
    assert _context(resp) == f"{rewrite}\n{TASK}"


@pytest.mark.parametrize("value", [["a", "b"], {"text": "a"}, 7, "   ", None])
def test_unusable_rewrite_keeps_the_text_and_the_rest_of_the_inference(
    value: object,
) -> None:
    resp = _run(context_rewrite=value)
    assert _context(resp) == RAW
    assert "Plan the move." in resp.enhanced_prompt
    assert _kept_reason(resp) == ["the inference returned no rewrite"]


def test_no_rewrite_warning_without_inference() -> None:
    resp = run_pipeline(
        EnhanceRequest(raw_prompt="# Additional Context\nOld.\n\n# Instructions\nGo."),
        InferenceResult(),
    )
    assert _context(resp) == "Old."
    assert _kept_reason(resp) == []


def test_unseparated_pasted_input_keeps_the_original() -> None:
    pasted = "the pump stopped and nobody noticed"
    resp = _run(f"{RAW}\n{pasted}!", context_rewrite=REWRITE, input_text=pasted.upper())
    assert pasted in resp.enhanced_prompt
    assert _kept_reason(resp) == ["the pasted input could not be separated from it"]


def test_separated_pasted_input_does_not_block_the_rewrite() -> None:
    pasted = "the pump stopped and nobody noticed"
    resp = _run(f"{RAW}\n{pasted}", context_rewrite=REWRITE, input_text=pasted)
    assert _context(resp) == REWRITE
    assert f"```text\n{pasted}\n```" in resp.enhanced_prompt


def test_unfaithful_rewrite_keeps_the_original_and_says_why() -> None:
    resp = _run(context_rewrite=REWRITE.replace("@docs", "docs"))
    assert _context(resp) == RAW
    assert _kept_reason(resp) == ["the rewrite loses @docs/setup.md"]


@pytest.mark.parametrize(
    ("original", "rewrite", "defect"),
    [
        # Wording, order, units, markup and list style may change.
        ("p95 went from 300ms to 2.4s .", "P95 rose from 300 ms to 2.4 s.", ""),
        ("use fiber_context , its fast", "Use `fiber_context`; it is fast.", ""),
        ("1. build it\n2. ship it", "- Build it.\n- Ship it.", ""),
        ("we do 1) build 2) ship", "1. Build.\n2. Ship.", ""),
        ("1. stack_ptr\n2. frame_ptr", "- `stack_ptr`\n- `frame_ptr`", ""),
        ("put it in namespace std, sub ns exp", "Put it in namespace `std::exp`.", ""),
        ("read and/or write C/C++", "Read or write C and C++.", ""),
        ("drop stack-traits maybe", "Maybe drop `stack_traits`.", ""),
        ("# Setup\nit is old", "The setup is old.", ""),
        # Literals must survive.
        ("see ../gcc/ and @a/b.md", "See ../gcc/ and a/b.md.", "loses @a/b.md"),
        ("see ../../gcc/ first", "See ../gcc/ first.", "loses ../../gcc/"),
        ("see ~/asm/x.md first", "See asm/x.md first.", "loses ~/asm/x.md"),
        (
            "edit src/app/main.py now",
            "Edit the main file now.",
            "loses src/app/main.py",
        ),
        ("from https://a.io/b , ok", "From https://a.io, ok.", "loses https://a.io/b"),
        ("call std::move on it", "Call the move on it.", "loses std::move"),
        ("keep P_MAX as it is", "Keep the maximum as it is.", "loses P_MAX"),
        ("answer {{mail}} fast", "Answer the mail fast.", "loses {{mail}}"),
        ("answer {mail} fast", "Answer the mail fast.", "loses {mail}"),
        ("runs on 3 of 12 nodes", "Runs on some of 12 nodes.", "loses 3"),
        ("at 02:14 it hung, 1,5 h", "At 2:14 it hung for 1.5 h.", "loses 02:14, 1,5"),
        ("run ```a\nb``` daily", "Run ```a b``` every day.", "loses ```a\nb```"),
        # Nothing may be added.
        ("we use the old gcc", "We use GCC 14 and 15.", "adds 14, 15"),
        ("we use the old gcc", "We use the old gcc_wrapper.", "adds gcc_wrapper"),
        ("the mail is old", "The {{mail}} is old.", "adds {{mail}}"),
        ("the goal is speed", "# Goal\nSpeed is the goal.", "adds # Goal"),
        # A summary is not a rewrite; exactly half still is one.
        ("a" * 20, "b" * 9, "drops more than half of the text"),
        ("a" * 20, "b" * 10, ""),
    ],
)
def test_rewrite_defect(original: str, rewrite: str, defect: str) -> None:
    assert rewrite_defect(original, rewrite, original) == defect


@pytest.mark.parametrize(
    ("rewrite", "recurring", "reason"),
    [
        ("We watch the checkout service daily.", True, []),
        ("We watch checkouts daily.", True, ["the rewrite loses checkout service"]),
        ("We watch checkouts daily.", False, []),
    ],
)
def test_rewrite_keeps_the_values_a_template_parameterises(
    rewrite: str, recurring: bool, reason: list[str]
) -> None:
    background = "we watch the checkout service daily"
    inf = InferenceResult(
        instruction_text="Summarize the report.",
        context_text=background,
        input_text="",
        context_rewrite=rewrite,
        suggested_variables=[
            {"name": "unnamed"},
            {"name": "service_name", "example_value": "checkout service"},
        ],
    )
    resp = run_pipeline(
        EnhanceRequest(
            raw_prompt=f"{background}\nSummarize the report.",
            variables=[{"name": "report"}] if recurring else [],
        ),
        inf,
        "ok",
    )
    assert _kept_reason(resp) == reason
    assert ("{{service_name}}" in resp.enhanced_prompt) == recurring


def test_rewrite_may_use_literals_from_the_rest_of_the_request() -> None:
    source = "we use gcc\nversion 14"
    assert rewrite_defect("we use gcc", "We use gcc 14.", source) == ""
