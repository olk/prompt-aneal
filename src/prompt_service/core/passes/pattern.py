"""Stage pattern: A2.20, A2.22, A2.28, A2.29, A2.24, A2.26, A2.25, A2.30, A2.23, A2.27."""

import re
from collections.abc import Callable

from prompt_contracts.enums import RiskLevel, ShotType, TaskType
from prompt_service.core.detect import (
    LABEL_LINE_LOWER_RE,
    LABEL_LINE_RE,
    NUMBERED_LINE_RE,
    indefinite_article,
    sentence_case_profession,
    title_snake,
)
from prompt_service.core.document import Block, PromptDocument, SectionKey
from prompt_service.core.facts import TASK_PROFILES, Facts, RegisteredVariable
from prompt_service.core.rules import Context, Rule

DESIGN = "docs/09 Part 2 Prompt Design.md"

_RULES: dict[str, Rule] = {}


def _rule(advice_id: str) -> Rule:
    return _RULES[advice_id]


def _section_text(doc: PromptDocument, key: SectionKey) -> str:
    section = doc.sections.get(key)
    if section is None:
        return ""
    return "\n".join(b.text for b in section.blocks)


def _find_variable(facts: Facts, name: str) -> RegisteredVariable | None:
    for v in facts.variables:
        if v.name == name:
            return v
    return None


# --- A2.20 ---


def _a220_applies(ctx: Context) -> bool:
    return True


def _a220_apply(ctx: Context) -> None:
    rule = _rule("A2.20")
    if ctx.req.assign_role:
        section = ctx.doc.sections.get(SectionKey.ROLE)
        if section is not None and any(b.text.strip() for b in section.blocks):
            ctx.record(rule, "validation", "Role Assignment already present")
            return
        profile = TASK_PROFILES[ctx.facts.task_type]
        expertise = ctx.facts.role_domain or profile.expertise
        if not ctx.facts.role_domain:
            ctx.need(
                rule,
                "role.domain",
                "[AUTHOR: domain or industry of the role]",
                "A2.20 role credibility",
            )
        profession = sentence_case_profession(ctx.facts.role_profession)
        article = indefinite_article(profession)
        ctx.doc.add_block(
            SectionKey.ROLE,
            Block(
                kind="text",
                text=f"You are {article} {profession} with expertise in {expertise}.",
            ),
        )
        ctx.record(rule, "added_section", "Role Assignment prepended")
    elif "# role assignment" not in ctx.req.raw_prompt.lower():
        ctx.record(
            rule,
            "advisory",
            "no role assigned (assign_role=false); A2.20 recommends a role in almost every prompt",
        )
    else:
        ctx.record(rule, "validation", "Role Assignment already present")


# --- A2.22 ---

_A222_TASKS = frozenset(
    {TaskType.structured_extraction, TaskType.classification, TaskType.summarization}
)


def _has_schema(text: str) -> bool:
    if "exactly one line containing only the label" in text:
        return True
    for line in text.splitlines():
        if (
            line.startswith("## ")
            or LABEL_LINE_RE.match(line)
            or NUMBERED_LINE_RE.match(line)
            or LABEL_LINE_LOWER_RE.match(line)
            or "<one of:" in line
        ):
            return True
    return False


def _a222_applies(ctx: Context) -> bool:
    if ctx.facts.output_format:
        return False
    return ctx.facts.recurrence == "recurring" or ctx.facts.task_type in _A222_TASKS


def _a222_apply(ctx: Context) -> None:
    rule = _rule("A2.22")
    text = _section_text(ctx.doc, SectionKey.OUTPUT_FORMAT)
    if _has_schema(text):
        ctx.record(
            rule, "validation", "fixed schema present (labels or numbered sections)"
        )
        return
    if ctx.facts.output_fields:
        lines = []
        for field in ctx.facts.output_fields:
            label = field.get("label", "") if isinstance(field, dict) else field.label
            hint = field.get("hint", "") if isinstance(field, dict) else field.hint
            lines.append(f"{label}: [{hint}]")
        ctx.doc.add_block(
            SectionKey.OUTPUT_FORMAT, Block(kind="text", text="\n".join(lines))
        )
    else:
        placeholder = ctx.need(
            rule,
            "output_fields",
            "[AUTHOR: 4–6 fixed fields as 'Label: [hint]' lines]",
            "repeated output needs a fixed schema",
        )
        ctx.doc.add_block(
            SectionKey.OUTPUT_FORMAT, Block(kind="text", text=placeholder)
        )
    ctx.record(rule, "inserted", "fixed output schema added")


# --- A2.28 ---


def _a228_applies(ctx: Context) -> bool:
    return ctx.facts.recurrence == "recurring"


def _a228_apply(ctx: Context) -> None:
    names = ", ".join(v.name for v in ctx.facts.variables) or "conversation history"
    ctx.record(
        _rule("A2.28"),
        "metadata",
        f"fixed core = role/instructions/constraints/output format; variable block = {names}",
    )


# --- A2.29 ---


def _a229_applies(ctx: Context) -> bool:
    return True


def _a229_apply(ctx: Context) -> None:
    name = (
        ctx.req.name
        or f"{ctx.facts.task_type.value}-{title_snake(ctx.facts.input_label)}"
    )
    ctx.record(
        _rule("A2.29"),
        "advisory",
        f"service templates are file-based; export the user template as templates/{name}.md.j2 (download in the UI) and evaluate it across varied inputs before production use",
    )


# --- A2.24 ---

_A224_TEXT = "---\nFollow-up:\nSelf-reflect on your response above. Identify what you did well and what you overlooked. Keep to 3-4 sentences."


def _a224_applies(ctx: Context) -> bool:
    return ctx.facts.risk_level == RiskLevel.high


def _a224_apply(ctx: Context) -> None:
    ctx.doc.add_block(
        SectionKey.FOLLOWUP,
        Block(kind="text", text=_A224_TEXT),
        "A2.24 self-reflection",
    )
    ctx.record(_rule("A2.24"), "inserted", "self-reflection follow-up appended")


# --- A2.26 ---


def _a226_applies(ctx: Context) -> bool:
    return "Self-reflect on your response above" in _section_text(
        ctx.doc, SectionKey.FOLLOWUP
    )


def _a226_apply(ctx: Context) -> None:
    ctx.doc.add_block(
        SectionKey.FOLLOWUP,
        Block(
            kind="text",
            text="Based on your self-reflection above, refine the original response to address the missing elements. Preserve the tone. Keep it concise.",
        ),
    )
    ctx.record(
        _rule("A2.26"), "inserted", "refinement step chained after self-reflection"
    )


# --- A2.25 ---

_A225_TRIGGER = re.compile(r"(?i)\b(review|proposal|rfc|plan|design|assess)\b")
_A225_DEFAULT_LENSES = (
    "security engineer (integrity and attack surface), SRE (complexity and reliability), "
    "junior developer (capability and transfer)"
)


def _a225_applies(ctx: Context) -> bool:
    if ctx.facts.task_type != TaskType.decision_analysis or ctx.facts.instruction_steps:
        return False
    return bool(_A225_TRIGGER.search(_section_text(ctx.doc, SectionKey.INSTRUCTIONS)))


def _a225_apply(ctx: Context) -> None:
    perspectives = (
        ", ".join(ctx.facts.stakeholders)
        if ctx.facts.stakeholders
        else _A225_DEFAULT_LENSES
    )
    ctx.doc.add_block(
        SectionKey.INSTRUCTIONS,
        Block(
            kind="text",
            text=f"Generate 2-3 one-sentence challenging questions from these perspectives: {perspectives}. Keep to 2-3 questions total, one sentence each.",
        ),
    )
    ctx.record(_rule("A2.25"), "inserted", "inversion questions appended")


# --- A2.30 ---

_A230_T1 = """# Role Assignment
You are a {profession} planning a high-risk change.
# Instructions
Before planning, ask 3 short questions that expose hidden dependencies, migration risk, and rollback needs for the request below. One question per line.
# Change Request
```text
{{{{change_request}}}}
```
# Output Format
1. [dependency question]
2. [migration-risk question]
3. [rollback question]"""

_A230_T2 = """# Role Assignment
You are a {profession} planning a high-risk change.
# Additional Context
# Assessment Answers
```text
{{{{assessment_answers}}}}
```
# Instructions
Using the Assessment Answers above, create a concise plan for the Change Request below with {parts}.
# Change Request
```text
{{{{change_request}}}}
```
# Constraints
- Base the plan only on the Change Request and the Assessment Answers.
# Output Format
## Phase 1
## Phase 2
## Checkpoint{rollout_section}"""


def _a230_applies(ctx: Context) -> bool:
    return (
        ctx.facts.task_type in (TaskType.decision_analysis, TaskType.planning)
        and ctx.facts.risk_level == RiskLevel.high
    )


def _a230_apply(ctx: Context) -> None:
    from prompt_contracts.responses import ChainTemplates

    rule = _rule("A2.30")
    profession = ctx.facts.role_profession
    rollout = ctx.facts.validation_rollout
    ctx.doc.chain_templates = ChainTemplates(
        step1_assessment=_A230_T1.format(profession=profession),
        step2_plan=_A230_T2.format(
            profession=profession,
            parts="Phase 1, Phase 2, a checkpoint, and rollout and rollback steps"
            if rollout
            else "Phase 1, Phase 2 and a checkpoint",
            rollout_section="\n## Rollout and rollback" if rollout else "",
        ),
    )
    for name in ("change_request", "assessment_answers"):
        if _find_variable(ctx.facts, name) is None:
            ctx.facts.variables.append(RegisteredVariable(name=name))
    ctx.record(
        rule,
        "metadata",
        "two-step inversion→refinement chain emitted (chain_templates)",
    )


# --- A2.23 ---


def _a223_applies(ctx: Context) -> bool:
    return (
        ctx.facts.shot_type == ShotType.zero_shot
        and not ctx.facts.reasoning_model
        and ctx.facts.risk_level == RiskLevel.high
    )


def _a223_apply(ctx: Context) -> None:
    rule = _rule("A2.23")
    parts = [p.strip() for p in re.split(r"(?m)^---\s*$", ctx.req.raw_prompt)]
    parts = [p for p in parts if p]
    if len(parts) == 2 and parts[0] == parts[1]:
        ctx.record(rule, "validation", "identical repetition preserved")
    else:
        ctx.record(
            rule,
            "advisory",
            "A2.23: for high-stakes single-shot retrieval with context before the question, repeat the identical prompt once with a `---` separator (skip above ~3000 tokens or with reasoning on); never paraphrase when repeating",
        )


# --- A2.27 ---

_A227_RE = re.compile(r"(?i)selected (text)?:\s*[\"“].+[\"”]\s*comment:\s*[\"“]")


def _a227_applies(ctx: Context) -> bool:
    if _A227_RE.search(ctx.req.raw_prompt):
        return True
    return ctx.facts.task_type == TaskType.decision_analysis


def _a227_apply(ctx: Context) -> None:
    rule = _rule("A2.27")
    if _A227_RE.search(ctx.req.raw_prompt):
        ctx.record(rule, "validation", "anchored reviewer comments present")
    else:
        ctx.record(
            rule,
            "advisory",
            'for targeted multi-point edits, batch every comment as `Selected text: "…"` + `Comment: "…"` blocks and resolve each in 2-3 sentences',
        )


def _make(
    advice_id: str,
    title: str,
    source_ref: str,
    detect_kind: str,
    summary: str,
    applies: Callable[[Context], bool],
    apply: Callable[[Context], None],
) -> Rule:
    return Rule(
        advice_id=advice_id,
        title=title,
        stage="pattern",
        source_file=DESIGN,
        source_ref=source_ref,
        detect_kind=detect_kind,
        summary=summary,
        applies=applies,
        apply=apply,
    )


RULES = [
    _make(
        "A2.20",
        "A2.20 Universal role assignment",
        "§4.2 (L1252-1259, L1330-1336)",
        "mechanical",
        "Prepends `# Role Assignment` built from the profession and its domain expertise",
        _a220_applies,
        _a220_apply,
    ),
    _make(
        "A2.22",
        "A2.22 Template-pattern fixed schema",
        "§4.4 (L1410-1424)",
        "mixed",
        "Ensures a `Label: [hint]` or numbered-section schema for repeated outputs; stands down for an explicit output format",
        _a222_applies,
        _a222_apply,
    ),
    _make(
        "A2.28",
        "A2.28 Reusable template with fixed core plus params",
        "§5.1 (L1982-1988)",
        "semantic",
        "Fixes role/instructions/constraints/format as the core and isolates the variable block",
        _a228_applies,
        _a228_apply,
    ),
    _make(
        "A2.29",
        "A2.29 Externalize and evaluate templates",
        "(L1974-1986, L2106-2108)",
        "mechanical",
        "Service templates live in files; user template exported as `.md.j2` for evaluation",
        _a229_applies,
        _a229_apply,
    ),
    _make(
        "A2.24",
        "A2.24 Self-reflection critique step",
        "§4.6 (L1590-1594)",
        "semantic",
        "Appends the 3–4 sentence self-reflection follow-up only for high-risk outputs",
        _a224_applies,
        _a224_apply,
    ),
    _make(
        "A2.26",
        "A2.26 Refinement implementation step",
        "§4.8 (L1728-1738)",
        "mixed",
        "Chains a refinement step after the self-reflection, never alone",
        _a226_applies,
        _a226_apply,
    ),
    _make(
        "A2.25",
        "A2.25 Inversion interrogation step",
        "§4.7 (L1656-1666)",
        "semantic",
        "Appends 2–3 one-sentence challenging questions from named stakeholder lenses; stands down when authored steps exist",
        _a225_applies,
        _a225_apply,
    ),
    _make(
        "A2.30",
        "A2.30 Multistep inversion-to-refinement chain",
        "§5.3 (L2112-2117)",
        "semantic",
        "Emits two templates (risk questions → plan consuming `{{assessment_answers}}`) for high-risk planning",
        _a230_applies,
        _a230_apply,
    ),
    _make(
        "A2.23",
        "A2.23 Repetition pattern for first-pass accuracy",
        "§4.5 (L1487-1493)",
        "mixed",
        "Advisory on identical repetition for high-stakes single-shot retrieval; preserves existing repetitions",
        _a223_applies,
        _a223_apply,
    ),
    _make(
        "A2.27",
        "A2.27 Comment-driven anchored batch review",
        "§4.9 (L1819-1837)",
        "mixed",
        "Validates anchored comment blocks; advises the batch format",
        _a227_applies,
        _a227_apply,
    ),
]

_RULES.update({r.advice_id: r for r in RULES})
