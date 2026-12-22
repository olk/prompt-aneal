"""Stage reliability: A3.26, A3.21, A3.22, A3.25, A3.20, A3.13, A3.15, A3.14, A3.16–A3.19."""

import re
from collections.abc import Callable

from prompt_contracts.enums import RiskLevel, TaskType
from prompt_service.core.detect import COT_RE, numbered
from prompt_service.core.document import Block, PromptDocument, SectionKey
from prompt_service.core.facts import Facts, RegisteredVariable, SamplingTechnique
from prompt_service.core.rules import Context, Rule

ADVANCED = "docs/10 Part 3 Advanced Prompting.md"

_RULES: dict[str, Rule] = {}


def _rule(advice_id: str) -> Rule:
    return _RULES[advice_id]


_NUMBER_RE = re.compile(r"(?i)\b(integer|number|score|rating)\b")
_ONE_TO_TEN_RE = re.compile(r"\b1\b\s*[-–to]+\s*10\b")
_LABEL_RE = re.compile(r"(?i)\b(label|classif|category)")
_ARTIFACT_RE = re.compile(
    r"(?i)\b(update|message|announcement|executive|notice|email)\b"
)

TECHNIQUE: dict[str, SamplingTechnique] = {
    "number": "mean",
    "label": "mode",
    "artifact": "best_of_n",
    "prose": "self_consistency",
}


def _section_text(doc: PromptDocument, key: SectionKey) -> str:
    section = doc.sections.get(key)
    if section is None:
        return ""
    return "\n".join(b.text for b in section.blocks)


def _add_constraint(doc: PromptDocument, text: str, aid: str) -> None:
    doc.add_block(
        SectionKey.CONSTRAINTS,
        Block(kind="text", text=f"- {text}"),
        f"{aid} falsifiable constraint",
    )


def _find_variable(facts: Facts, name: str) -> RegisteredVariable | None:
    for v in facts.variables:
        if v.name == name:
            return v
    return None


def _output_kind(ctx: Context) -> str:
    output_text = _section_text(ctx.doc, SectionKey.OUTPUT_FORMAT)
    allowed_text = " ".join(ctx.facts.allowed_values or [])
    if _NUMBER_RE.search(output_text) or _NUMBER_RE.search(allowed_text):
        return "number"
    if _ONE_TO_TEN_RE.search(output_text) or _ONE_TO_TEN_RE.search(allowed_text):
        return "number"
    if ctx.facts.task_type in (TaskType.classification, TaskType.domain_labeling):
        return "label"
    if _LABEL_RE.search(output_text):
        return "label"
    if _ARTIFACT_RE.search(output_text) or _ARTIFACT_RE.search(
        _section_text(ctx.doc, SectionKey.INSTRUCTIONS)
    ):
        return "artifact"
    return "prose"


# --- A3.26 ---


def _a326_applies(ctx: Context) -> bool:
    return True


def _a326_apply(ctx: Context) -> None:
    if ctx.facts.reasoning_mode == "react" and not ctx.req.include_observation:
        # The loop goes as a whole: Thought/Action lines without the Observation slot are
        # useless and still ask the model to write out its reasoning.
        ctx.facts.reasoning_mode = "direct"
        ctx.record(
            _rule("A3.26"),
            "downgraded",
            "ReAct loop left out: the request switches the Observation section off",
        )
        if ctx.facts.reasoning_mode_source == "request":
            ctx.warn(
                "A3.26: reasoning mode react needs the Observation section, which the request switches off; the prompt stays direct"
            )
    ctx.facts.output_kind = _output_kind(ctx)
    ctx.facts.reasoning = {
        "mode": ctx.facts.reasoning_mode,
        "note": "all signals available upfront → CoT; path depends on revealed data → ReAct; single-step or reasoning model → direct",
    }
    ctx.record(
        _rule("A3.26"), "metadata", f"reasoning route: {ctx.facts.reasoning_mode}"
    )


# --- A3.21 ---

_COT_INSTRUCTION = "Assess each section of the Output Format on its own evidence before stating the recommendation."
_COT_INSTRUCTION_OPEN = "Assess each section of the Output Format on its own evidence before writing the final section."
_COT_OUTPUT_LINE = (
    "Assess each item in turn, then state the recommendation and the deciding factor."
)
_COT_OUTPUT_LINE_OPEN = (
    "Assess each item in turn, then state the conclusion and the evidence behind it."
)


def _a321_applies(ctx: Context) -> bool:
    return ctx.facts.reasoning_mode == "cot"


def _a321_apply(ctx: Context) -> None:
    decision = ctx.facts.task_type == TaskType.decision_analysis
    instruction = _COT_INSTRUCTION if decision else _COT_INSTRUCTION_OPEN
    ctx.doc.add_block(SectionKey.INSTRUCTIONS, Block(kind="text", text=instruction))
    if not ctx.facts.output_sections:
        output_line = _COT_OUTPUT_LINE if decision else _COT_OUTPUT_LINE_OPEN
        ctx.doc.add_block(
            SectionKey.OUTPUT_FORMAT, Block(kind="text", text=output_line)
        )
    ctx.record(
        _rule("A3.21"), "inserted", "zero-shot chain-of-thought instructions added"
    )


# --- A3.22 ---


def _a322_applies(ctx: Context) -> bool:
    return ctx.facts.reasoning_model or ctx.facts.reasoning_mode == "direct"


def _a322_apply(ctx: Context) -> None:
    rule = _rule("A3.22")
    for key in (SectionKey.INSTRUCTIONS, SectionKey.OUTPUT_FORMAT):
        section = ctx.doc.sections.get(key)
        if section is None:
            continue
        for block in section.blocks:
            if block.kind != "text":
                continue
            matches = COT_RE.findall(block.text)
            if matches:
                block.text = COT_RE.sub("", block.text)
                block.text = re.sub(r" {2,}", " ", block.text).strip()
                for _ in matches:
                    ctx.record(rule, "deleted", "step-by-step phrasing removed")
        section.blocks = [
            b for b in section.blocks if b.kind != "text" or b.text.strip()
        ]
    if ctx.facts.reasoning_model:
        ctx.record(
            rule,
            "metadata",
            "no explicit chain-of-thought (A3.22); reasoning enabled at model level",
        )
    else:
        ctx.record(rule, "metadata", "prompt kept direct (A3.22)")


# --- A3.25 ---


def _a325_applies(ctx: Context) -> bool:
    return ctx.facts.reasoning_mode == "react"


def _a325_apply(ctx: Context) -> None:
    ctx.doc.add_block(
        SectionKey.INSTRUCTIONS,
        Block(
            kind="text",
            text="At each turn: Thought (understanding + gap) / Action (one request only); when supported: Thought + Conclusion.",
        ),
    )
    _add_constraint(ctx.doc, "One Action per turn.", "A3.25")
    _add_constraint(ctx.doc, "No speculation beyond observations.", "A3.25")
    _add_constraint(
        ctx.doc,
        "Stop when at least two independent observations support the conclusion.",
        "A3.25",
    )
    ctx.doc.add_block(
        SectionKey.OUTPUT_FORMAT, Block(kind="text", text="Thought: …\nAction: …")
    )
    if _find_variable(ctx.facts, "observation") is None:
        ctx.facts.variables.append(
            RegisteredVariable(
                name="observation",
                type="string",
                source="tool or operator",
                on_absent="first turn: no observation yet; start with the first Action",
            )
        )
    section = ctx.doc.add_input(
        "Observation",
        Block(
            kind="slot",
            text="{{observation}}",
            label="Observation",
            untrusted=ctx.req.input_untrusted,
            description="- `{{observation}}` — result of the previous Action (tool output or operator note); empty on the first turn.",
        ),
    )
    section.runtime = True
    ctx.facts.reasoning["note"] = (
        "tool-call or manual observations are re-injected as # Observation"
    )
    ctx.warn(
        "A3.25: loop template — leave {{observation}} empty on the first turn and fill it with each Action's result before the next turn"
    )
    ctx.record(_rule("A3.25"), "inserted", "ReAct loop with Observation slot added")


# --- A3.20 ---


def _a320_applies(ctx: Context) -> bool:
    return True


def _a320_apply(ctx: Context) -> None:
    if ctx.facts.sampling is not None:
        ctx.facts.sampling_on = ctx.facts.sampling
    else:
        ctx.facts.sampling_on = (
            ctx.facts.risk_level == RiskLevel.high
            and ctx.facts.output_kind
            in (
                "number",
                "label",
            )
        )
    if ctx.facts.sampling_on:
        ctx.facts.sampling_status = "justified"
        ctx.facts.sampling_reason = f"high-consequence {ctx.facts.output_kind} output"
    else:
        ctx.facts.sampling_status = "skipped"
        ctx.facts.sampling_reason = (
            "low-risk or heavily edited output → single generation"
        )
    ctx.record(
        _rule("A3.20"),
        "metadata",
        f"sampling {ctx.facts.sampling_status}: {ctx.facts.sampling_reason}",
    )


# --- A3.13 ---


def _a313_applies(ctx: Context) -> bool:
    return ctx.facts.sampling_on


def _a313_apply(ctx: Context) -> None:
    ctx.facts.sampling_technique = TECHNIQUE[ctx.facts.output_kind]
    ctx.record(
        _rule("A3.13"),
        "metadata",
        f"sampling route: {ctx.facts.output_kind} → {ctx.facts.sampling_technique}",
    )


# --- A3.15 ---


def _a315_applies(ctx: Context) -> bool:
    return ctx.facts.sampling_on


def _a315_apply(ctx: Context) -> None:
    ambiguous = (
        ctx.facts.risk_level == RiskLevel.high
        or ctx.facts.task_type == TaskType.open_generation
    )
    technique = ctx.facts.sampling_technique
    if technique == "mean":
        n = 8 if ambiguous else 4
    elif technique == "mode":
        n = 4
    elif technique == "self_consistency":
        n = 4 if ambiguous else 2
    else:
        n = 3
    ctx.facts.sampling_n = n
    ctx.record(_rule("A3.15"), "metadata", f"n = {n}")


# --- A3.14 ---


def _a314_applies(ctx: Context) -> bool:
    return ctx.facts.sampling_on


def _a314_apply(ctx: Context) -> None:
    ctx.facts.sampling_temperature = 0.7
    ctx.record(
        _rule("A3.14"),
        "metadata",
        "temperature 0.7 for sampling; N independent calls with the identical prompt",
    )


# --- A3.16 ---


def _a316_applies(ctx: Context) -> bool:
    return ctx.facts.sampling_on and ctx.facts.sampling_technique == "mean"


def _a316_apply(ctx: Context) -> None:
    ctx.doc.add_block(
        SectionKey.OUTPUT_FORMAT,
        Block(kind="text", text="Return only the numerical score as a single integer."),
    )
    ctx.facts.aggregation = "Compute the arithmetic mean of the N independent scores; keep the spread (min-max) as a confidence signal; wide spread → needs reviewer attention."
    ctx.record(_rule("A3.16"), "inserted", "mean aggregation locked")


# --- A3.17 ---


def _a317_applies(ctx: Context) -> bool:
    return ctx.facts.sampling_on and ctx.facts.sampling_technique == "mode"


def _a317_apply(ctx: Context) -> None:
    rule = _rule("A3.17")
    if ctx.facts.allowed_values:
        labels = ", ".join(ctx.facts.allowed_values)
    else:
        labels = ctx.need(
            rule,
            "allowed_values",
            "[AUTHOR: fixed label set]",
            "mode aggregation needs a fixed label set",
        )
    ctx.doc.add_block(
        SectionKey.OUTPUT_FORMAT,
        Block(kind="text", text=f"Return only the label: one of {labels}."),
    )
    ctx.facts.aggregation = "Count votes across N independent runs; route by majority label; a tie (e.g. 2/2) → more samples or human review, never force."
    ctx.record(rule, "inserted", "mode aggregation locked")


# --- A3.18 ---


def _a318_applies(ctx: Context) -> bool:
    if ctx.facts.output_sections:
        return False
    return ctx.facts.sampling_on and ctx.facts.sampling_technique == "self_consistency"


def _a318_apply(ctx: Context) -> None:
    fields = (
        [s.name for s in ctx.facts.output_sections or []]
        or ctx.facts.dimensions
        or ["trigger", "impact", "corrective action"]
    )
    ctx.doc.add_block(
        SectionKey.OUTPUT_FORMAT,
        Block(kind="text", text="Shared fields, in order:\n" + numbered(fields)),
    )
    ctx.facts.aggregation = "Generate 2–4 independent drafts; normalise each to the shared fields; run a separate reviewer prompt returning Shared conclusion / Divergences / Confidence (high, medium, low); material divergence → increase n or escalate."
    ctx.record(_rule("A3.18"), "inserted", "self-consistency reviewer pass added")


# --- A3.19 ---


def _a319_applies(ctx: Context) -> bool:
    return ctx.facts.sampling_on and ctx.facts.sampling_technique == "best_of_n"


def _a319_apply(ctx: Context) -> None:
    ctx.facts.rubric = ctx.facts.dimensions or [
        "clarity",
        "leadership tone",
        "concrete mitigation",
        "update commitment",
    ]
    ctx.facts.aggregation = "Define the rubric before reading candidates; generate 3 candidates under identical constraints; score, select one, archive the rubric."
    ctx.record(_rule("A3.19"), "metadata", "best-of-N rubric pre-committed")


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
        stage="reliability",
        source_file=ADVANCED,
        source_ref=source_ref,
        detect_kind=detect_kind,
        summary=summary,
        applies=applies,
        apply=apply,
    )


RULES = [
    _make(
        "A3.26",
        "A3.26 Select CoT vs ReAct by information availability",
        "(L1124, L1425-1438)",
        "semantic",
        "Records the reasoning route by information availability; ReAct falls back to direct when the request switches the Observation section off",
        _a326_applies,
        _a326_apply,
    ),
    _make(
        "A3.21",
        "A3.21 Restructure to zero-shot chain-of-thought for auditable multistep decisions",
        "§9.1 (L924-930, L988-1028)",
        "semantic",
        "Adds the evidence-first reasoning instruction, and the deciding-factor output line when the task has no authored sections",
        _a321_applies,
        _a321_apply,
    ),
    _make(
        "A3.22",
        "A3.22 Suppress explicit CoT on reasoning models or single-step tasks",
        "(L928, L1119-1122)",
        "mechanical",
        "Removes step-by-step phrasing for reasoning models or single-step tasks",
        _a322_applies,
        _a322_apply,
    ),
    _make(
        "A3.25",
        "A3.25 Restructure to ReAct thought-action-observation loop for sequential-discovery tasks",
        "§9.3 (L1299-1317)",
        "semantic",
        "Emits the Thought/Action loop, its constraints and an `# Observation` slot",
        _a325_applies,
        _a325_apply,
    ),
    _make(
        "A3.20",
        "A3.20 Apply sampling cost/consequence gate",
        "§8.6 (L852-880)",
        "semantic",
        "Justifies or skips sampling by consequence; adds the human-review note",
        _a320_applies,
        _a320_apply,
    ),
    _make(
        "A3.13",
        "A3.13 Route sampling technique by output type",
        "§8.1.3 (L483-490)",
        "mechanical",
        "Routes output type to mean, mode, self-consistency or best-of-N",
        _a313_applies,
        _a313_apply,
    ),
    _make(
        "A3.15",
        "A3.15 Size samples by output type and ambiguity",
        "§8.1.2 (L477-481)",
        "semantic",
        "Sets n per technique and ambiguity",
        _a315_applies,
        _a315_apply,
    ),
    _make(
        "A3.14",
        "A3.14 Set bounded temperature and independent generations for sampling",
        "§8.1.1 (L467-475)",
        "mechanical",
        "Pins temperature 0.7 and independent generations when sampling",
        _a314_applies,
        _a314_apply,
    ),
    _make(
        "A3.16",
        "A3.16 Aggregate numerics with mean; keep spread as confidence signal",
        "§8.2 (L494-508)",
        "mixed",
        "Locks single-integer output; mean plus spread as confidence signal",
        _a316_applies,
        _a316_apply,
    ),
    _make(
        "A3.17",
        "A3.17 Aggregate labels with mode; escalate ties/splits",
        "§8.3 (L562-576)",
        "mixed",
        "Locks `Return only the label …`; majority route with tie escalation",
        _a317_applies,
        _a317_apply,
    ),
    _make(
        "A3.18",
        "A3.18 Check self-consistency via normalize-then-compare pass",
        "§8.4 (L637-649)",
        "semantic",
        "Adds shared comparison fields and the normalize-then-compare reviewer pass",
        _a318_applies,
        _a318_apply,
    ),
    _make(
        "A3.19",
        "A3.19 Select with best-of-N against predefined rubric",
        "§8.5 (L784-798)",
        "semantic",
        "Pre-commits the rubric and the three-candidate selection",
        _a319_applies,
        _a319_apply,
    ),
]

_RULES.update({r.advice_id: r for r in RULES})
