"""Stage management: A4.15–A4.24, A1.9, A1.11, A1.13, plus build_response."""

import re
from collections.abc import Callable
from datetime import UTC, datetime

from prompt_contracts.enums import RiskLevel
from prompt_contracts.requests import EnhanceRequest
from prompt_contracts.responses import (
    ApprovalPlan,
    ChangelogStub,
    Classification,
    EnhanceResponse,
    GenerationParameters,
    HealthSignals,
    PromptMetadata,
    SamplingPlan,
    SecurityInfo,
    TestCase,
    VariableContract,
    Variant,
)
from prompt_service.core.detect import PLACEHOLDER_RE, title_snake
from prompt_service.core.document import PromptDocument, SectionKey
from prompt_service.core.facts import TASK_PROFILES, ApprovalPattern, Facts
from prompt_service.core.rules import Context, Rule

PRACTICE = "docs/11 Part 4 Practice.md"
FOUNDATIONS = "docs/08 Part 1 Foundations.md"

_RULES: dict[str, Rule] = {}


def _rule(advice_id: str) -> Rule:
    return _RULES[advice_id]


def _section_text(doc: PromptDocument, key: SectionKey) -> str:
    section = doc.sections.get(key)
    if section is None:
        return ""
    return "\n".join(b.text for b in section.blocks)


def _prompt_name(req: EnhanceRequest, facts: Facts) -> str:
    if req.name:
        return req.name
    return f"{facts.task_type.value}-{title_snake(facts.input_label)}"


def _prompt_description(req: EnhanceRequest, facts: Facts, doc: PromptDocument) -> str:
    if facts.description:
        return facts.description
    audience = facts.audience or "a general audience"
    first_line = ""
    text = _section_text(doc, SectionKey.OUTPUT_FORMAT)
    if text.strip():
        first_line = text.strip().splitlines()[0]
    return f"{facts.task_type.value} task for {audience}; correct output: {first_line}"


# --- A4.15 ---

_VERSION_SUFFIX_RE = re.compile(r"-v\d+$")


def _a415_applies(ctx: Context) -> bool:
    return True


def _a415_apply(ctx: Context) -> None:
    rule = _rule("A4.15")
    name = _prompt_name(ctx.req, ctx.facts)
    if ctx.req.owner is None:
        ctx.need(rule, "owner", "[AUTHOR: owner]", "prompt records need an owner")
    if _VERSION_SUFFIX_RE.search(name) or name.endswith("-final"):
        ctx.warn("A4.15: avoid version suffixes in names")
    ctx.record(rule, "metadata", f"canonical record emitted: {name}")


# --- A4.16 ---


def _a416_applies(ctx: Context) -> bool:
    return True


def _a416_apply(ctx: Context) -> None:
    rule = _rule("A4.16")
    for variable in ctx.facts.variables:
        if variable.source is None:
            ctx.need(
                rule,
                f"variables.{variable.name}.source",
                "[AUTHOR: source of {{" + variable.name + "}}]",
                "typed variable contract",
            )
    ctx.record(
        rule, "metadata", f"{len(ctx.facts.variables)} variable contract(s) emitted"
    )


# --- A4.17 ---


def _generation_temperature(facts: Facts) -> float | None:
    if facts.sampling_on:
        return 0.7
    return TASK_PROFILES[facts.task_type].temperature


def _generation_rationale(facts: Facts, temperature: float | None) -> str:
    if facts.sampling_on:
        return "sampling: moderate temperature (A3.14)"
    if temperature == 0.2:
        return "deterministic classification or extraction preferred (0.2)"
    return "not pinned by the docs; tune only after the structure is stable (A4.17)"


def _a417_applies(ctx: Context) -> bool:
    return True


def _a417_apply(ctx: Context) -> None:
    temperature = _generation_temperature(ctx.facts)
    ctx.record(
        _rule("A4.17"),
        "metadata",
        f"generation parameters pinned: temperature={temperature}",
    )


# --- A4.18 ---


def _a418_applies(ctx: Context) -> bool:
    return True


def _a418_apply(ctx: Context) -> None:
    ctx.record(_rule("A4.18"), "metadata", "lifecycle draft; alias-based promotion")


# --- A4.19 ---


def _a419_applies(ctx: Context) -> bool:
    return True


def _a419_apply(ctx: Context) -> None:
    rule = _rule("A4.19")
    label = ctx.facts.input_label
    if ctx.facts.test_inputs:
        for item in ctx.facts.test_inputs:
            if isinstance(item, dict):
                input_type = item.get("input_type", "typical")
                text = item.get("input", "")
                expected = item.get("expected_behavior", "")
            else:
                input_type, text, expected = (
                    item.input_type,
                    item.input,
                    item.expected_behavior,
                )
            ctx.doc.tests.append(
                TestCase(
                    input_type=input_type,
                    input=text,
                    expected_behavior=expected,
                    must_contain=[],
                    must_not_contain=[],
                )
            )
    else:
        ctx.doc.tests.extend(
            [
                TestCase(
                    input_type="typical",
                    input="[AUTHOR: a typical " + label + "]",
                    expected_behavior="Output follows the Output Format exactly",
                ),
                TestCase(
                    input_type="edge",
                    input="[AUTHOR: a boundary-case " + label + "]",
                    expected_behavior="Output follows the Output Format; boundary handled per the constraints",
                ),
                TestCase(
                    input_type="format_check",
                    input="[AUTHOR: any valid " + label + "]",
                    expected_behavior="Every required label or section from the Output Format is present, in order",
                    fails_if="a section or label is missing or reordered",
                ),
            ]
        )
        for omitted in ctx.facts.omitted_labels:
            ctx.doc.tests.append(
                TestCase(
                    input_type="omitted_label_coverage",
                    input='[AUTHOR: input that belongs to label "' + omitted + '"]',
                    expected_behavior=omitted,
                )
            )
    if len(ctx.doc.tests) < 5:
        ctx.doc.tests.append(
            TestCase(
                input_type="negative",
                input="[AUTHOR: input with no actionable content]",
                expected_behavior="Responds with exactly the fallback response",
            )
        )
    placeholders = sum(1 for t in ctx.doc.tests if "[AUTHOR:" in t.input)
    if placeholders:
        ctx.warn(
            f"A4.19: {placeholders} test inputs are placeholders; replace them with real inputs before approval"
        )
    ctx.record(rule, "test", f"{len(ctx.doc.tests)} regression test(s) emitted")


# --- A4.20 ---

_A420_CHECKS = [
    "intent alignment",
    "constraint completeness",
    "variable docs",
    "tone/scope/compliance",
]
_A420_PATTERNS: dict[RiskLevel, ApprovalPattern] = {
    RiskLevel.low: "minimal",
    RiskLevel.medium: "standard",
    RiskLevel.high: "structured",
}


def _a420_applies(ctx: Context) -> bool:
    return True


def _a420_apply(ctx: Context) -> None:
    rule = _rule("A4.20")
    ctx.need(
        rule,
        "reviewers",
        "[AUTHOR: reviewer; SME and compliance for structured]",
        "approval needs a second reviewer",
    )
    ctx.record(
        rule, "metadata", f"approval routed: {_A420_PATTERNS[ctx.facts.risk_level]}"
    )


# --- A4.21 ---


def _a421_applies(ctx: Context) -> bool:
    return True


def _a421_apply(ctx: Context) -> None:
    ctx.record(_rule("A4.21"), "metadata", "changelog stub emitted")


# --- A4.22 ---


def _a422_applies(ctx: Context) -> bool:
    return True


def _a422_apply(ctx: Context) -> None:
    real = sum(1 for t in ctx.doc.tests if "[AUTHOR:" not in t.input)
    total = len(ctx.doc.tests)
    placeholders = total - real
    action = "add tests" if placeholders else "review"
    ctx.record(
        _rule("A4.22"),
        "metadata",
        f"health record emitted: {real}/{total} tests with real inputs; {action}",
    )


# --- A4.23 ---


def _a423_applies(ctx: Context) -> bool:
    return True


def _a423_apply(ctx: Context) -> None:
    ctx.record(_rule("A4.23"), "metadata", "retire policy emitted")


# --- A4.24 ---


def _a424_applies(ctx: Context) -> bool:
    return True


def _a424_apply(ctx: Context) -> None:
    if _section_text(ctx.doc, SectionKey.INSTRUCTIONS).count(" or ") >= 2:
        ctx.warn(
            "A4.24: mega-prompt with multiple duties; split into focused fragments"
        )
    count = 0
    for section in list(ctx.doc.sections.values()):
        for block in section.blocks:
            count += len(PLACEHOLDER_RE.findall(block.text))
    for section in ctx.doc.inputs:
        for block in section.blocks:
            count += len(PLACEHOLDER_RE.findall(block.text))
    if count > 6:
        ctx.warn("A4.24: consider composing several focused prompts")
    ctx.record(_rule("A4.24"), "metadata", "anti-pattern guards emitted")


# --- A1.9 ---


def _a19_applies(ctx: Context) -> bool:
    return True


def _a19_apply(ctx: Context) -> None:
    ctx.record(
        _rule("A1.9"),
        "advisory",
        "on inconsistent output, inspect the prompt first: What contract did I specify? What context did I omit? Where did I leave too much room for variability? (A1.9)",
    )


# --- A1.11 ---


def _a111_applies(ctx: Context) -> bool:
    return True


def _a111_apply(ctx: Context) -> None:
    ctx.record(
        _rule("A1.11"),
        "advisory",
        "on a consistent failure slice, add one narrow criterion (e.g. 'Database-layer failures that affect response time for more than 5% of users must be classified as critical, regardless of report language') instead of a global rewrite (A1.11)",
    )


# --- A1.13 ---


def _a113_applies(ctx: Context) -> bool:
    return True


def _a113_apply(ctx: Context) -> None:
    ctx.record(
        _rule("A1.13"),
        "validation",
        "lifecycle-ready artifact: enhanced prompt + metadata + tests + changelog stub returned (A1.13)",
    )


def _make(
    advice_id: str,
    title: str,
    source_file: str,
    source_ref: str,
    detect_kind: str,
    summary: str,
    applies: Callable[[Context], bool],
    apply: Callable[[Context], None],
) -> Rule:
    return Rule(
        advice_id=advice_id,
        title=title,
        stage="management",
        source_file=source_file,
        source_ref=source_ref,
        detect_kind=detect_kind,
        summary=summary,
        applies=applies,
        apply=apply,
    )


RULES = [
    _make(
        "A4.15",
        "A4.15: Emit canonical prompt record with taxonomy and ownership",
        PRACTICE,
        "§11.1.3 (L658-677)",
        "mechanical",
        "Emits name, description, use case, owner, status, version",
        _a415_applies,
        _a415_apply,
    ),
    _make(
        "A4.16",
        "A4.16: Emit typed variable contracts with absent-value behavior",
        PRACTICE,
        "(L813, L821-839)",
        "mechanical",
        "Emits `{name, type, source, constraints, on_absent}` per variable",
        _a416_applies,
        _a416_apply,
    ),
    _make(
        "A4.17",
        "A4.17: Pin generation parameters in metadata, never in memory",
        PRACTICE,
        "(L815, L1131-1135)",
        "mechanical",
        "Pins temperature, stop sequences and output length with a rationale",
        _a417_applies,
        _a417_apply,
    ),
    _make(
        "A4.18",
        "A4.18: Emit lifecycle status and alias-based deployment target",
        PRACTICE,
        "§11.3.6 (L887-897)",
        "mechanical",
        "Emits lifecycle `draft`, alias-based promotion rule",
        _a418_applies,
        _a418_apply,
    ),
    _make(
        "A4.19",
        "A4.19: Emit regression test set and diff-ready change record",
        PRACTICE,
        "§11.3.3 (L841-851)",
        "mechanical",
        "Emits at least five input → expected-behavior cases (typical, edge, format, negative, coverage)",
        _a419_applies,
        _a419_apply,
    ),
    _make(
        "A4.20",
        "A4.20: Route approval by sensitivity (minimal / standard / structured)",
        PRACTICE,
        "§11.3.5, §11.4.2 (L873-885, L954-962)",
        "mixed",
        "Routes minimal/standard/structured approval by risk with the reviewer checklist",
        _a420_applies,
        _a420_apply,
    ),
    _make(
        "A4.21",
        "A4.21: Emit audit-ready changelog entry and rollback pointer",
        PRACTICE,
        "§11.4.4 (L990-999)",
        "mechanical",
        "Emits the changelog stub with a ≥1-sentence summary and the rollback pointer rule",
        _a421_applies,
        _a421_apply,
    ),
    _make(
        "A4.22",
        "A4.22: Emit management health signals for observe/improve triage",
        PRACTICE,
        "§11.3.7, §11.5 (L899-910, L1009-1084)",
        "mechanical",
        "Emits the initial health record with a suggested action",
        _a422_applies,
        _a422_apply,
    ),
    _make(
        "A4.23",
        "A4.23: Deprecate-then-archive; never delete",
        PRACTICE,
        "§11.3.9 (L923-929)",
        "mechanical",
        "Emits the two-step retire policy with `delete: false`",
        _a423_applies,
        _a423_apply,
    ),
    _make(
        "A4.24",
        "A4.24: Anti-pattern guards (decouple, branch, decompose, no shadow/playground edits)",
        PRACTICE,
        "§11.6 (L1114-1180)",
        "mechanical",
        "Emits the six guards; warns on mega-prompts and placeholder sprawl",
        _a424_applies,
        _a424_apply,
    ),
    _make(
        "A1.9",
        "A1.9: Diagnose variance as underspecification first",
        FOUNDATIONS,
        "§1.6.3 (L268-278)",
        "mixed",
        "Advisory: the three prompt-first diagnostic questions",
        _a19_applies,
        _a19_apply,
    ),
    _make(
        "A1.11",
        "A1.11: Patch observed failures with targeted criteria (prompt surgery)",
        FOUNDATIONS,
        "§1.5 (L234-236)",
        "semantic",
        "Advisory: add one narrow criterion per observed failure slice, no global rewrite",
        _a111_applies,
        _a111_apply,
    ),
    _make(
        "A1.13",
        "A1.13: Emit lifecycle-ready artifacts (design/test/iterate/manage)",
        FOUNDATIONS,
        "§1.1, §1.5 (L43-52, L197-238)",
        "mechanical",
        "Always returns prompt + metadata + tests + changelog stub, never bare text",
        _a113_applies,
        _a113_apply,
    ),
]

_RULES.update({r.advice_id: r for r in RULES})


# --- build_response ---


def _variable_contracts(facts: Facts) -> list[VariableContract]:
    contracts = []
    for variable in facts.variables:
        contracts.append(
            VariableContract(
                name=variable.name,
                type=variable.type or "string",
                source=variable.source
                or "[AUTHOR: source of {{" + variable.name + "}}]",
                constraints=f"max {variable.max_length} characters"
                if variable.max_length
                else None,
                on_absent=variable.on_absent or "respond with the fallback response",
                allowed_fields=list(variable.allowed_fields),
            )
        )
    return contracts


def _order_swapped_variant(doc: PromptDocument, facts: Facts) -> Variant | None:
    from prompt_service.core.render import render_monolith, render_system, render_user

    section = doc.sections.get(SectionKey.EXAMPLES)
    if section is None or len(section.blocks) < 10:
        return None
    original = list(section.blocks)
    first, second = original[:5], original[5:10]
    rest = original[10:]
    swapped = [first[0], *second[1:], second[0], *first[1:], *rest]
    section.blocks = swapped
    try:
        if facts.split_mode == "system_user":
            system = render_system(doc)
            user = render_user(doc, facts)
            prompt = f"{system}\n\n{user}" if system and user else system or user
        else:
            prompt = render_monolith(doc)
    finally:
        section.blocks = original
    return Variant(name="examples_order_swapped", prompt=prompt)


def build_response(
    req: EnhanceRequest,
    doc: PromptDocument,
    facts: Facts,
    inference_status: str = "disabled",
) -> EnhanceResponse:
    if inference_status not in ("ok", "disabled"):
        doc.warnings.append(
            f"Semantic inference unavailable ({inference_status}): semantic fields fall back to request values or [AUTHOR: …] placeholders"
        )
    if facts.plan_incomplete:
        doc.warnings.append(
            f"Plan incomplete for sectioned task '{facts.task_type.value}': the plan lacks "
            f"{facts.plan_incomplete}; the affected sections fall back to generic templates "
            "or [AUTHOR: …] placeholders. Retry the request or raise the reasoning effort / "
            "model quality."
        )
    if facts.order_swapped_variant:
        variant = _order_swapped_variant(doc, facts)
        if variant is not None:
            doc.variants.append(variant)
    temperature = _generation_temperature(facts)
    name = _prompt_name(req, facts)
    description = _prompt_description(req, facts, doc)
    owner = req.owner
    pattern = _A420_PATTERNS[facts.risk_level]
    first_ids = ", ".join(a.advice_id for a in doc.applied[:5])
    changelog = ChangelogStub(
        version=1,
        drafted_by=owner,
        reviewed_by=None,
        review_note="",
        approved_at=None,
        promoted_at=None,
        promoted_by=None,
        change_summary=f"Initial enhanced draft: {len(doc.applied)} rules applied ({first_ids}); {len(doc.author_inputs)} author inputs open.",
        rollback="repoint the prod alias to the last-known-good version, document the reason, rerun the test set before repointing",
        rollback_to=None,
    )
    real = sum(1 for t in doc.tests if "[AUTHOR:" not in t.input)
    total = len(doc.tests)
    health = HealthSignals(
        edit_frequency_90d=0,
        editor_count=1 if owner else 0,
        change_note_quality="initial version",
        test_coverage=f"{real}/{total} tests with real inputs",
        test_set_last_updated=datetime.now(UTC).date().isoformat(),
        marginal_cases=[],
        comment_volume=0,
        second_reviewer=False,
        call_count=0,
        last_used=None,
        last_reviewed=None,
        retirement_candidate=False,
        suggested_action="review" if real == total else "add tests",
    )
    metadata = PromptMetadata(
        name=name,
        description=description,
        use_case=description,
        owner=owner,
        status="draft",
        version=1,
        canonical_for=[],
        supersedes=[],
        classification=Classification(
            prompt_type=facts.prompt_type,
            prompt_type_source=facts.prompt_type_source,
            task_type=facts.task_type,
            task_type_source=facts.task_type_source,
            risk_level=facts.risk_level,
            risk_level_source=facts.risk_level_source,
            recurrence=facts.recurrence,
            split_mode=facts.split_mode,
            few_shot_eligible=facts.few_shot_eligible,
        ),
        variables=_variable_contracts(facts),
        parameters=GenerationParameters(
            temperature=temperature,
            max_tokens=None,
            stop_sequences=["\n"] if facts.output_kind == "label" else [],
            output_words=facts.max_words,
            rationale=_generation_rationale(facts, temperature),
        ),
        sampling=SamplingPlan(
            technique=facts.sampling_technique
            if facts.sampling_on
            else "single_generation",
            n=facts.sampling_n if facts.sampling_on else 1,
            status=facts.sampling_status,
            reason=facts.sampling_reason,
            rubric=list(facts.rubric),
        ),
        reasoning=dict(facts.reasoning),
        lifecycle="draft",
        deploy_alias=None,
        promotion="repoint the prod alias after approval; no code edit",
        approval=ApprovalPlan(pattern=pattern, reviewers=[], checks=list(_A420_CHECKS)),
        requires_system_controls=list(facts.requires_system_controls),
        sensitive_in_context=list(facts.sensitive_in_context),
        revalidate_on_model_change=facts.revalidate_on_model_change,
        omitted_labels_need_separate_test=list(facts.omitted_labels),
        security=SecurityInfo(
            conflict_resolved=list(facts.conflict_resolved),
            context_fields_allowed={
                k: list(v) for k, v in facts.context_fields_allowed.items()
            },
            context_fields_stripped=list(facts.context_fields_stripped),
        ),
        health=health,
        retire_policy={
            "step1": "mark deprecated, keep fetchable with a warning",
            "step2": "archive with versions, tests, approvals and usage",
            "delete": "false",
        },
        guards={
            "store": "fetch at runtime by alias",
            "edits": "every update versioned, including emergency edits (expedited approval + reason)",
            "risky_change": "branch + A/B fraction before full promotion",
            "tests": "run inside a versioned system, no playground-only testing",
            "size": "split into composable focused fragments when duties differ",
            "tuning": "stabilise correctness under default parameters first",
        },
        inference={"status": inference_status},
    )
    return EnhanceResponse(
        enhanced_prompt=doc.enhanced_prompt or "",
        system_prompt=doc.system_prompt,
        user_template=doc.user_template,
        metadata=metadata,
        tests=list(doc.tests),
        changelog_stub=changelog,
        applied_rules=list(doc.applied),
        author_inputs=list(doc.author_inputs),
        warnings=list(doc.warnings),
        chain_templates=doc.chain_templates,
        variants=list(doc.variants),
    )
