"""Stage contextual: A3.2, A3.7–A3.12, A3.4, A3.23, A3.3, A3.24."""

import difflib
from collections.abc import Callable

from prompt_contracts.enums import RiskLevel, ShotType, TaskType
from prompt_service.core.detect import (
    EXAMPLE_LABEL_RE,
    FINE_TUNING_RE,
    LABEL_LINE_LOWER_RE,
    LABEL_LINE_RE,
)
from prompt_service.core.document import Block, PromptDocument, SectionKey
from prompt_service.core.rules import Context, Rule

ADVANCED = "docs/10 Part 3 Advanced Prompting.md"

_RULES: dict[str, Rule] = {}


def _rule(advice_id: str) -> Rule:
    return _RULES[advice_id]


def _section_text(doc: PromptDocument, key: SectionKey) -> str:
    section = doc.sections.get(key)
    if section is None:
        return ""
    return "\n".join(b.text for b in section.blocks)


_A32_LINE = "Review the Reference Examples first, and use them as the pattern for structure and level of detail."
_A323_LINE = "Use the reasoning pattern shown in the Reference Example and name the deciding factor explicitly."


# --- A3.2 ---


def _a32_applies(ctx: Context) -> bool:
    return ctx.facts.shot_type != ShotType.zero_shot


def _a32_apply(ctx: Context) -> None:
    section = ctx.doc.ensure(SectionKey.EXAMPLES)
    if section.justification is None:
        section.justification = "A3.2 few-shot on consistency or domain-fit need"
    for n, example in enumerate(ctx.req.examples, start=1):
        section.blocks.append(Block(kind="text", text=f"## Example {n}"))
        section.blocks.append(Block(kind="text", text="Input:"))
        section.blocks.append(Block(kind="fenced", text=example.input, fence="text"))
        section.blocks.append(Block(kind="text", text="Output:"))
        section.blocks.append(Block(kind="fenced", text=example.output, fence="text"))
    ctx.doc.add_block(SectionKey.INSTRUCTIONS, Block(kind="text", text=_A32_LINE))
    ctx.record(
        _rule("A3.2"), "inserted", f"{len(ctx.req.examples)} reference example(s) added"
    )


# --- A3.7 ---


def _format_labels(doc: PromptDocument) -> set[str]:
    labels: set[str] = set()
    for line in _section_text(doc, SectionKey.OUTPUT_FORMAT).splitlines():
        match = LABEL_LINE_RE.match(line)
        if match:
            labels.add(match.group(0).rstrip(": "))
            continue
        lower = LABEL_LINE_LOWER_RE.match(line)
        if lower:
            labels.add(lower.group(1))
    return labels


def _example_labels(output: str) -> set[str]:
    labels: set[str] = set()
    for line in output.splitlines():
        match = EXAMPLE_LABEL_RE.match(line.strip())
        if match:
            labels.add(match.group(1).strip())
    return labels


def _a37_applies(ctx: Context) -> bool:
    if not ctx.req.examples:
        return False
    return bool(_format_labels(ctx.doc))


def _a37_apply(ctx: Context) -> None:
    labels = _format_labels(ctx.doc)
    for n, example in enumerate(ctx.req.examples, start=1):
        missing = sorted(labels - _example_labels(example.output))
        if missing:
            ctx.warn(
                f"A3.7: example {n} output lacks labels {missing}; examples must use the identical field names and order"
            )
    ctx.record(
        _rule("A3.7"),
        "validation",
        "example outputs checked against Output Format labels",
    )


# --- A3.8 ---


def _a38_applies(ctx: Context) -> bool:
    return len(ctx.req.examples) >= 2


def _a38_apply(ctx: Context) -> None:
    outputs = [e.output for e in ctx.req.examples]
    label_sets = [_example_labels(o) for o in outputs]
    line_counts = {o.count("\n") for o in outputs}
    if any(s != label_sets[0] for s in label_sets[1:]) or len(line_counts) > 1:
        ctx.warn(
            "A3.8: example outputs differ in structure; normalise every example to the identical template"
        )
    ctx.record(_rule("A3.8"), "validation", "example output structure compared")


# --- A3.9 ---


def _a39_applies(ctx: Context) -> bool:
    return len(ctx.req.examples) >= 2


def _a39_apply(ctx: Context) -> None:
    first, second = ctx.req.examples[0], ctx.req.examples[1]
    ratio = difflib.SequenceMatcher(None, first.input, second.input).ratio()
    classification = ctx.facts.task_type in (
        TaskType.classification,
        TaskType.domain_labeling,
    )
    if ratio > 0.9 or (classification and first.output == second.output):
        ctx.warn(
            "A3.9: both examples cover the same easy case; swap the second for a distinct pattern or label"
        )
    ctx.record(_rule("A3.9"), "validation", "example diversity checked")


# --- A3.10 ---


def _a310_applies(ctx: Context) -> bool:
    if len(ctx.req.examples) < 2:
        return False
    if ctx.facts.risk_level == RiskLevel.high:
        return True
    return ctx.req.input_untrusted and ctx.facts.task_type in (
        TaskType.classification,
        TaskType.domain_labeling,
    )


def _a310_apply(ctx: Context) -> None:
    rule = _rule("A3.10")
    if ctx.req.examples[0].output == ctx.req.examples[1].output:
        ctx.warn("A3.10: reserve example 2 for the nearest boundary case")
    else:
        ctx.record(
            rule,
            "advisory",
            "example 2 should be the nearest boundary case for the target distribution",
        )


# --- A3.11 ---


def _a311_applies(ctx: Context) -> bool:
    if ctx.facts.task_type not in (TaskType.classification, TaskType.domain_labeling):
        return False
    if not ctx.facts.allowed_values:
        return False
    return len(ctx.facts.allowed_values) > len(ctx.req.examples)


def _a311_apply(ctx: Context) -> None:
    omitted = [
        label
        for label in (ctx.facts.allowed_values or [])
        if not any(label in e.output for e in ctx.req.examples)
    ]
    ctx.facts.omitted_labels = omitted
    ctx.record(
        _rule("A3.11"),
        "metadata",
        f"labels not covered by examples need a separate pair test: {', '.join(omitted)}",
    )


# --- A3.12 ---


def _a312_applies(ctx: Context) -> bool:
    return len(ctx.req.examples) == 2


def _a312_apply(ctx: Context) -> None:
    ctx.facts.order_swapped_variant = True
    ctx.record(
        _rule("A3.12"),
        "metadata",
        "order-swapped variant emitted for robustness checks; match example cleanliness to production inputs",
    )


# --- A3.4 ---


def _a34_applies(ctx: Context) -> bool:
    return ctx.facts.task_type in (
        TaskType.classification,
        TaskType.domain_labeling,
    ) and bool(ctx.facts.allowed_values)


def _a34_apply(ctx: Context) -> None:
    rule = _rule("A3.4")
    definitions = {}
    for item in ctx.facts.label_definitions or []:
        label = item.get("label", "") if isinstance(item, dict) else item.label
        definition = (
            item.get("definition", "") if isinstance(item, dict) else item.definition
        )
        definitions[label] = definition
    lines = [
        f"{label}: {definitions[label]}"
        for label in ctx.facts.allowed_values or []
        if definitions.get(label)
    ]
    if not lines:
        ctx.record(
            rule, "validation", "no label definitions supplied; labels stand as named"
        )
        return
    ctx.doc.add_block(
        SectionKey.CONTEXT,
        Block(kind="text", text="\n".join(lines)),
        "A3.4 label definitions",
    )
    ctx.record(rule, "inserted", "label definitions added to system-side context")


# --- A3.23 ---


def _a323_applies(ctx: Context) -> bool:
    return ctx.facts.reasoning_mode == "cot" and bool(ctx.req.examples)


def _a323_apply(ctx: Context) -> None:
    section = ctx.doc.ensure(SectionKey.EXAMPLES)
    section.heading = "# Reference Example"
    blocks: list[Block] = []
    for example in ctx.req.examples:
        blocks.append(Block(kind="text", text="Input:"))
        blocks.append(Block(kind="fenced", text=example.input, fence="text"))
        blocks.append(Block(kind="text", text="Reasoning and recommendation:"))
        blocks.append(Block(kind="fenced", text=example.output, fence="text"))
    section.blocks = blocks
    instr = ctx.doc.sections.get(SectionKey.INSTRUCTIONS)
    swapped = False
    if instr is not None:
        for block in instr.blocks:
            if block.kind == "text" and _A32_LINE in block.text:
                block.text = block.text.replace(_A32_LINE, _A323_LINE)
                swapped = True
    if not swapped:
        ctx.doc.add_block(SectionKey.INSTRUCTIONS, Block(kind="text", text=_A323_LINE))
    ctx.record(
        _rule("A3.23"), "rewrote", "examples converted to reasoning demonstrations"
    )


# --- A3.3 ---


def _a33_applies(ctx: Context) -> bool:
    return bool(FINE_TUNING_RE.search(ctx.req.raw_prompt))


def _a33_apply(ctx: Context) -> None:
    ctx.record(
        _rule("A3.3"),
        "advisory",
        "prefer a prompt-level fix (definitions + 1–2 examples + format lock) before recommending fine-tuning (A3.3)",
    )


# --- A3.24 ---


def _a324_applies(ctx: Context) -> bool:
    return True


def _a324_apply(ctx: Context) -> None:
    rule = _rule("A3.24")
    if ctx.facts.inference_status == "ok":
        ctx.record(
            rule,
            "metadata",
            "LLM inference ran under the A3.24 meta-prompt vocabulary: Role Assignment + triple-backtick delimiters + template output + Jinja2 {{params}} + Constraints only for hard limits",
        )
    else:
        ctx.record(
            rule,
            "advisory",
            "no inference: recurring tasks with precise requirements can be templated through a meta-prompt (A3.24)",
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
        stage="contextual",
        source_file=ADVANCED,
        source_ref=source_ref,
        detect_kind=detect_kind,
        summary=summary,
        applies=applies,
        apply=apply,
    )


RULES = [
    _make(
        "A3.2",
        "A3.2 Escalate zero-shot → few-shot on consistency/domain-fit failure",
        "§7.3 (L76-93)",
        "mixed",
        "Injects `# Reference Examples` with `## Example n` blocks and the pattern instruction",
        _a32_applies,
        _a32_apply,
    ),
    _make(
        "A3.7",
        "A3.7 Encode team schema via examples, not extra facts",
        "§7.3.1 (L95-207)",
        "mixed",
        "Checks example outputs carry the Output Format labels",
        _a37_applies,
        _a37_apply,
    ),
    _make(
        "A3.8",
        "A3.8 Enforce strict format consistency across examples",
        "§7.3.2 (L209-292)",
        "mechanical",
        "Warns when example outputs differ in structure",
        _a38_applies,
        _a38_apply,
    ),
    _make(
        "A3.9",
        "A3.9 Maximize content diversity within budget",
        "§7.3.3 (L294-344)",
        "mixed",
        "Warns when both examples cover the same easy case",
        _a39_applies,
        _a39_apply,
    ),
    _make(
        "A3.10",
        "A3.10 Reserve one slot for high-risk boundary/edge case",
        "(L299, L346-388)",
        "semantic",
        "Advises reserving example 2 for the nearest boundary case",
        _a310_applies,
        _a310_apply,
    ),
    _make(
        "A3.11",
        "A3.11 Handle label-coverage tradeoff explicitly",
        "(L300, L417)",
        "mechanical",
        "Records labels not covered by examples as needing a separate test",
        _a311_applies,
        _a311_apply,
    ),
    _make(
        "A3.12",
        "A3.12 Mitigate order bias and match production noise",
        "(L390-394)",
        "mixed",
        "Emits an order-swapped example variant for robustness checks",
        _a312_applies,
        _a312_apply,
    ),
    _make(
        "A3.4",
        "A3.4 Split classification: definitions in system, examples in user",
        "(L80)",
        "mixed",
        "Supplied label definitions go to the system-side context; undefined labels stand as named",
        _a34_applies,
        _a34_apply,
    ),
    _make(
        "A3.23",
        "A3.23 Upgrade to few-shot CoT for domain-specific reasoning patterns",
        "(L1030-1112)",
        "semantic",
        "Turns the example into a Reference Example with reasoning and asks for the deciding factor",
        _a323_applies,
        _a323_apply,
    ),
    _make(
        "A3.3",
        "A3.3 Prefer in-context adaptation over fine-tuning escalation",
        "§7.1 (L34-44)",
        "mechanical",
        "Advisory when the prompt mentions fine-tuning or retraining",
        _a33_applies,
        _a33_apply,
    ),
    _make(
        "A3.24",
        "A3.24 Generate reusable templates via meta-prompting for stable recurring tasks",
        "§9.2 (L1126-1166)",
        "semantic",
        "The inference meta-prompt enforces role, fences, template output, Jinja2 params, constraints for hard limits",
        _a324_applies,
        _a324_apply,
    ),
]

_RULES.update({r.advice_id: r for r in RULES})
