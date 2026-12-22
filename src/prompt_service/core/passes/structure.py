"""Stage structure: 24 rules from A2.1 to A2.13."""

import re
from collections.abc import Callable, Iterator

from prompt_contracts.enums import TaskType
from prompt_service.core.detect import (
    CASUAL_RE,
    COVER_RE,
    EVIDENCE_SCOPE_RE,
    FENCE_LINE_RE,
    HEADING_RE,
    NUMBERED_LINE_RE,
    PLACEHOLDER_RE,
    SINGLE_BRACE_RE,
    TONE_RE,
    VAGUE_CONSTRAINT_RE,
    XML_DELIM_RE,
    find_word_counts,
    has_contradiction,
    map_sentences,
    numbered,
    rewrite_defect,
    title_snake,
)
from prompt_service.core.document import Block, PromptDocument, Section, SectionKey
from prompt_service.core.facts import (
    DEFAULT_CONFIDENCE_CRITERIA,
    DEFAULT_DECISION_OPTIONS,
    OUTPUT_TEMPLATES,
    Facts,
    RegisteredVariable,
)
from prompt_service.core.rules import Context, Rule
from prompt_service.llm.port import OutputSection

FOUNDATIONS = "docs/08 Part 1 Foundations.md"
DESIGN = "docs/09 Part 2 Prompt Design.md"

_RULES: dict[str, Rule] = {}


def _rule(advice_id: str) -> Rule:
    return _RULES[advice_id]


def _section_text(doc: PromptDocument, key: SectionKey) -> str:
    section = doc.sections.get(key)
    if section is None:
        return ""
    return "\n".join(b.text for b in section.blocks)


def _all_text(doc: PromptDocument) -> str:
    parts = [_section_text(doc, key) for key in doc.sections]
    parts.extend("\n".join(b.text for b in s.blocks) for s in doc.inputs)
    if doc.history_block is not None:
        parts.append(doc.history_block.text)
    return "\n".join(parts)


def _add_constraint(doc: PromptDocument, text: str, aid: str) -> None:
    doc.add_block(
        SectionKey.CONSTRAINTS,
        Block(kind="text", text=f"- {text}"),
        f"{aid} falsifiable constraint",
    )


def _placeholders(text: str) -> set[str]:
    return {m.group(1).strip() for m in PLACEHOLDER_RE.finditer(text)}


def _find_variable(facts: Facts, name: str) -> RegisteredVariable | None:
    for v in facts.variables:
        if v.name == name:
            return v
    return None


def _section_contains(doc: PromptDocument, name: str) -> bool:
    for section in doc.inputs:
        for block in section.blocks:
            if name in _placeholders(block.text):
                return True
    return False


def _var_label(facts: Facts, name: str) -> str:
    if len(facts.variables) == 1:
        return facts.input_label
    return name.replace("_", " ").title()


def _iter_text_blocks(doc: PromptDocument) -> Iterator[Block]:
    for section in list(doc.sections.values()):
        for block in section.blocks:
            if block.kind == "text":
                yield block
    for section in doc.inputs:
        for block in section.blocks:
            if block.kind == "text":
                yield block


def _iter_all_blocks(doc: PromptDocument) -> Iterator[Block]:
    for section in list(doc.sections.values()):
        for block in section.blocks:
            yield block
    for section in doc.inputs:
        for block in section.blocks:
            yield block


def _finish_sentence(text: str) -> str:
    text = text.strip()
    if not text:
        return text
    text = text[0].upper() + text[1:]
    if text[-1] not in ".?!:":
        text += "."
    return text


# --- A2.1 ---


def _a21_applies(ctx: Context) -> bool:
    return True


def _a21_apply(ctx: Context) -> None:
    rule = _rule("A2.1")
    section = ctx.doc.ensure(SectionKey.INSTRUCTIONS)
    primary = ctx.facts.primary_task
    first = next((b for b in section.blocks if b.kind == "text"), None)
    if primary:
        if first is None:
            section.blocks.append(Block(kind="text", text=_finish_sentence(primary)))
        elif first.text.strip() != primary.strip():
            section.blocks.remove(first)
            ctx.doc.add_block(
                SectionKey.CONTEXT, first, "A2.1 background separated from the task"
            )
            section.blocks.insert(0, Block(kind="text", text=_finish_sentence(primary)))
            ctx.record(
                rule,
                "rewrote",
                "existing instruction moved to Additional Context; primary task installed",
            )
    first = next((b for b in section.blocks if b.kind == "text"), None)
    if first is not None:
        first.text = _finish_sentence(first.text)
    ctx.record(
        rule,
        "validation",
        "one imperative instruction; background, data and format separated",
    )


# --- A1.2 ---


def _a12_applies(ctx: Context) -> bool:
    if ctx.facts.instruction_steps:
        return False
    if HEADING_RE.search(ctx.req.raw_prompt):
        return False
    if not CASUAL_RE.match(ctx.req.raw_prompt):
        return False
    facts = ctx.facts
    return (
        facts.audience is None
        and facts.dimensions is None
        and facts.output_format is None
    )


def _a12_apply(ctx: Context) -> None:
    rule = _rule("A1.2")
    ctx.facts.casual = True
    ctx.record(
        rule,
        "rewrote",
        "casual prompt redesigned: framing only, source facts preserved",
    )
    placeholder = ctx.need(
        rule,
        "dimensions",
        "[AUTHOR: 2–4 task dimensions]",
        "casual prompt without dimensions",
    )
    ctx.doc.add_block(SectionKey.INSTRUCTIONS, Block(kind="text", text=placeholder))


# --- A1.3 ---


def _a13_applies(ctx: Context) -> bool:
    if ctx.facts.instruction_steps:
        return False
    facts = ctx.facts
    if not (
        facts.task_type in (TaskType.summarization, TaskType.decision_analysis)
        or facts.casual
    ):
        return False
    return not COVER_RE.search(_section_text(ctx.doc, SectionKey.INSTRUCTIONS))


def _a13_apply(ctx: Context) -> None:
    rule = _rule("A1.3")
    if ctx.facts.dimensions:
        ctx.doc.add_block(
            SectionKey.INSTRUCTIONS,
            Block(
                kind="text", text="Cover in order:\n" + numbered(ctx.facts.dimensions)
            ),
        )
        ctx.record(rule, "inserted", "review dimensions added to Instructions")
    else:
        if any(item.field == "dimensions" for item in ctx.doc.author_inputs):
            ctx.record(
                rule,
                "validation",
                "dimensions already requested from the author (A1.2)",
            )
            return
        placeholder = ctx.need(
            rule,
            "dimensions",
            "[AUTHOR: 2–4 review dimensions]",
            "summary/assessment without named dimensions",
        )
        ctx.doc.add_block(SectionKey.INSTRUCTIONS, Block(kind="text", text=placeholder))
        ctx.record(rule, "inserted", "review dimensions requested from the author")


# --- A2.3 ---


def _a23_applies(ctx: Context) -> bool:
    if ctx.facts.instruction_steps:
        return True
    dims = ctx.facts.dimensions
    if dims is None or len(dims) < 2:
        return False
    text = _section_text(ctx.doc, SectionKey.INSTRUCTIONS)
    return not any(NUMBERED_LINE_RE.match(line) for line in text.splitlines())


def _a23_apply(ctx: Context) -> None:
    rule = _rule("A2.3")
    steps = ctx.facts.instruction_steps
    if steps is None:
        ctx.doc.add_block(
            SectionKey.INSTRUCTIONS,
            Block(kind="text", text=numbered(ctx.facts.dimensions or [])),
        )
        ctx.record(rule, "inserted", "ordered directives")
        return
    sections = ctx.facts.output_sections or []
    names = [s.name.casefold() for s in sections]
    lines: list[str] = []
    unmapped: list[str] = []
    for index, item in enumerate(steps, start=1):
        section = item.output_section.casefold()
        if names and not section:
            unmapped.append(str(index))
        elif names and section not in names:
            title = item.output_section.strip()
            sections.append(
                OutputSection(
                    name=title, content="[AUTHOR: what this section contains]"
                )
            )
            ctx.need(
                rule,
                f"output_sections.{title_snake(title)}",
                "[AUTHOR: what this section contains]",
                f"step {index} presents its result in a section the inference did not describe",
            )
            names.append(section)
        lines.append(f"{index}. {_finish_sentence(item.step)}")
    if unmapped:
        ctx.warn(
            f"A2.3: step(s) {', '.join(unmapped)} name no output section; "
            "the answer has no slot for their result"
        )
    ctx.doc.add_block(
        SectionKey.INSTRUCTIONS,
        Block(
            kind="text",
            text="Complete the request above in these steps:\n" + "\n".join(lines),
        ),
        "A2.3 ordered directives",
    )
    ctx.record(rule, "inserted", f"{len(lines)} ordered imperative steps")


# --- A2.2 ---


def _a22_applies(ctx: Context) -> bool:
    audience = ctx.facts.audience
    if audience is None:
        return False
    return (
        audience.lower() not in _section_text(ctx.doc, SectionKey.INSTRUCTIONS).lower()
    )


def _a22_apply(ctx: Context) -> None:
    ctx.doc.add_block(
        SectionKey.INSTRUCTIONS,
        Block(kind="text", text=f"Write for {ctx.facts.audience}."),
    )
    ctx.record(_rule("A2.2"), "inserted", f"audience boundary: {ctx.facts.audience}")


# --- A2.6 ---


def _a26_applies(ctx: Context) -> bool:
    return SectionKey.CONTEXT in ctx.doc.sections


def _improve_context(ctx: Context, rule: Rule, section: Section) -> None:
    """Replace the author's raw wording with the inferred rewrite when that keeps every detail.

    At this point the section holds author text only: the context slice, the instruction A2.1
    moved here, or a whole request the inference could not partition.
    """
    original = "\n".join(block.text for block in section.blocks).strip()
    if not original:
        return
    facts = ctx.facts
    if facts.context_rewrite is None:
        if facts.inference_status != "ok":
            return
        reason = "the inference returned no rewrite"
    elif not facts.partition_valid and (facts.input_text or "").strip():
        reason = "the pasted input could not be separated from it"
    else:
        # A2.7 runs later and turns these values into parameters by exact match.
        values = (
            [
                item["example_value"]
                for item in facts.suggested_variables or []
                if "example_value" in item
            ]
            if facts.recurrence == "recurring"
            else []
        )
        defect = rewrite_defect(
            original, facts.context_rewrite, ctx.req.raw_prompt, values
        )
        if not defect:
            section.blocks = [Block(kind="text", text=facts.context_rewrite)]
            ctx.record(
                rule,
                "rewrote",
                "Additional Context reworded by the inference; numbers, paths, references and identifiers verified",
            )
            return
        reason = f"the rewrite {defect}"
    ctx.warn(f"A2.6: Additional Context keeps the original wording: {reason}")


def _a26_apply(ctx: Context) -> None:
    rule = _rule("A2.6")
    section = ctx.doc.ensure(SectionKey.CONTEXT)
    if section.justification is None:
        section.justification = "A2.6 static background precedes instructions"
    moved = False
    if ctx.facts.partition_valid and ctx.facts.context_text:
        target = ctx.facts.context_text.strip()
        instr = ctx.doc.sections.get(SectionKey.INSTRUCTIONS)
        if instr is not None:
            for block in list(instr.blocks):
                if block.kind == "text" and block.text.strip() == target:
                    instr.blocks.remove(block)
                    section.blocks.append(block)
                    moved = True
    if moved:
        ctx.record(rule, "moved", "static background moved to Additional Context")
    else:
        ctx.record(
            rule, "validation", "Additional Context already precedes Instructions"
        )
    _improve_context(ctx, rule, section)


# --- A1.8 ---


def _a18_applies(ctx: Context) -> bool:
    return bool(ctx.facts.missing_context) or bool(ctx.req.history)


def _a18_apply(ctx: Context) -> None:
    rule = _rule("A1.8")
    if ctx.facts.missing_context:
        for item in ctx.facts.missing_context:
            ctx.doc.add_block(
                SectionKey.CONTEXT, Block(kind="text", text=f"Team context: {item}")
            )
            ctx.record(rule, "inserted", f"team context: {item}")
    if ctx.req.history:
        lines = [f"{m.role}: {m.content}" for m in ctx.req.history]
        ctx.doc.history_block = Block(
            kind="slot",
            text="\n".join(lines),
            label="Conversation History",
            untrusted=True,
        )
        ctx.record(
            rule,
            "advisory",
            "history included as an untrusted Conversation History block (A1.8: history counts only when sent with the request)",
        )


# --- A1.10 ---


def _a110_applies(ctx: Context) -> bool:
    return ctx.facts.task_type in (TaskType.classification, TaskType.domain_labeling)


def _a110_apply(ctx: Context) -> None:
    rule = _rule("A1.10")
    alias_map = ctx.facts.alias_map
    if alias_map:
        rows = [
            "Feature map — map user descriptions to canonical names before classifying:",
            "| Canonical | Common descriptions |",
            "|---|---|",
        ]
        for entry in alias_map:
            canonical = (
                entry.canonical if hasattr(entry, "canonical") else entry["canonical"]
            )
            descriptions = (
                entry.descriptions
                if hasattr(entry, "descriptions")
                else entry["descriptions"]
            )
            rows.append(f"| {canonical} | {'; '.join(descriptions)} |")
        ctx.doc.add_block(
            SectionKey.CONTEXT, Block(kind="fenced", text="\n".join(rows), fence="text")
        )
        ctx.record(rule, "inserted", "paraphrase-to-taxonomy feature map")
    else:
        ctx.record(
            rule,
            "advisory",
            "add a paraphrase→taxonomy map when users describe features in their own words (A1.10)",
        )


# --- A2.7 ---


def _a27_applies(ctx: Context) -> bool:
    return ctx.facts.recurrence == "recurring"


def _a27_apply(ctx: Context) -> None:
    rule = _rule("A2.7")
    suggested = ctx.facts.suggested_variables or []
    replaced: list[str] = []
    for item in suggested:
        if isinstance(item, dict):
            name = item.get("name", "")
            example = item.get("example_value", "")
        else:
            name = item.name
            example = item.example_value or ""
        if not name or not example:
            continue
        hit = False
        for block in _iter_text_blocks(ctx.doc):
            if example in block.text:
                block.text = block.text.replace(example, "{{" + name + "}}")
                hit = True
        if _find_variable(ctx.facts, name) is None:
            ctx.facts.variables.append(
                RegisteredVariable(name=name, example_value=example)
            )
        if hit:
            replaced.append(name)
    if replaced:
        for name in replaced:
            ctx.record(rule, "replaced", "value parameterised as {{" + name + "}}")
    else:
        ctx.record(
            rule,
            "advisory",
            "replace values that change across runs (dates, versions, service names) with {{snake_case}} parameters (A2.7)",
        )


# --- A1.6 ---

_A16_TASKS = frozenset(
    {
        TaskType.summarization,
        TaskType.classification,
        TaskType.structured_extraction,
        TaskType.domain_labeling,
        TaskType.decision_analysis,
        TaskType.planning,
        TaskType.question_answering,
        TaskType.open_generation,
        TaskType.format_conversion,
    }
)


def _a16_applies(ctx: Context) -> bool:
    if not (
        ctx.facts.variables
        or ctx.doc.inputs
        or ctx.req.history
        or ctx.facts.input_materials
    ):
        # An authored shape with nothing to cite still needs a grounding rule.
        return bool(ctx.facts.output_sections)
    if ctx.facts.evidence_contract:
        return True
    if ctx.facts.task_type not in _A16_TASKS:
        return False
    return not EVIDENCE_SCOPE_RE.search(_all_text(ctx.doc))


def _a16_apply(ctx: Context) -> None:
    rule = _rule("A1.6")
    ref = _input_ref(ctx)
    evidence = ctx.facts.evidence_contract
    if evidence:
        for bullet in evidence:
            _add_constraint(ctx.doc, bullet, "A1.6")
        _add_constraint(
            ctx.doc,
            f"Label each claim `[Observed: <artifact in # Input>]` when it rests on {ref}, "
            "`[Documented: <source>]` when it rests on external documentation, and `[Inference]` otherwise.",
            "A1.6",
        )
        # A4.5's verbatim refusal governs missing input once hardening is on.
        hardened = ctx.req.input_untrusted and bool(
            ctx.doc.inputs
            or ctx.doc.history_block is not None
            or ctx.facts.input_materials
            or ctx.facts.variables
        )
        if not hardened:
            _add_constraint(
                ctx.doc,
                f"If {ref} is missing or empty, state that findings about the supplied material "
                "cannot be verified and label them `[Inference]`.",
                "A1.6",
            )
        for bullet in ctx.facts.scope_boundary or []:
            _add_constraint(ctx.doc, bullet, "A1.6")
        ctx.record(
            rule,
            "inserted",
            f"evidence contract: {len(evidence)} citation rule(s), claim labels, "
            f"missing-material fallback={not hardened}, scope={len(ctx.facts.scope_boundary or [])}",
        )
        return
    if not (
        ctx.facts.variables
        or ctx.doc.inputs
        or ctx.req.history
        or ctx.facts.input_materials
    ):
        if ctx.facts.task_type == TaskType.open_generation:
            bullet = (
                "Stay on the request's topic and tone. Flag any specific name, number, "
                "or event for the author to verify rather than asserting it."
            )
        elif ctx.facts.task_type == TaskType.question_answering:
            bullet = (
                "Where the output format allows explanation, cite documentation for "
                "version-sensitive or factual claims as [Documented: <source>] and "
                "mark uncertain claims [Inference]."
            )
        elif ctx.facts.task_type == TaskType.decision_analysis:
            bullet = (
                "Decide from the facts stated in the request and established domain "
                "knowledge; do not present invented names, numbers, dates, or events as facts."
            )
        else:
            bullet = "Use only the facts stated in the request. Do not present invented names, numbers, dates, or events as facts."
        _add_constraint(ctx.doc, bullet, "A1.6")
        ctx.record(rule, "inserted", "anti-invention grounding to the request")
        return
    task = ctx.facts.task_type
    if task == TaskType.structured_extraction:
        bullet = f"Copy each value exactly as it appears in {ref}. Do not normalize or reformat. Write UNKNOWN when a value is missing."
    elif task in (TaskType.classification, TaskType.domain_labeling):
        if ctx.facts.allowed_values:
            bullet = f"Choose only from the allowed labels, using nothing but the content in {ref}."
        else:
            bullet = f"Choose the single best-fitting label using nothing but the content in {ref}."
    elif task == TaskType.format_conversion:
        bullet = f"Convert only the content in {ref}. Strip source list markers and extra whitespace. Do not add, omit, or reorder items."
    else:
        bullet = (
            f"Use only the facts provided in {ref}. Do not infer beyond what is stated."
        )
    _add_constraint(ctx.doc, bullet, "A1.6")
    ctx.record(rule, "inserted", f"evidence grounded to {ref}")


# --- A1.5 / A2.9 ---

_OUTPUT_JUSTIFICATION = "A2.9 mandatory output format"


def _output_missing(doc: PromptDocument) -> bool:
    section = doc.sections.get(SectionKey.OUTPUT_FORMAT)
    if section is None:
        return True
    return not any(b.text.strip() for b in section.blocks)


_DECISION_SECTIONS = frozenset({"recommendation", "decision"})


def _recommendation_block(facts: Facts) -> str:
    options = ", ".join(facts.decision_options or DEFAULT_DECISION_OPTIONS)
    criteria = {**DEFAULT_CONFIDENCE_CRITERIA, **(facts.confidence_criteria or {})}
    lines = [
        f"Decision: [one of: {options}]",
        "Conditions: [what must hold for the decision to apply]",
        "Deciding factor: [the evidence that decides]",
        "Next steps: [the immediate actions that follow from the decision]",
        "Confidence: [high, medium, or low]",
    ]
    lines += [f"- {level}: {criteria[level]}" for level in ("high", "medium", "low")]
    return "## Recommendation\n" + "\n".join(lines)


def _render_sections(facts: Facts) -> str:
    decision = facts.task_type is TaskType.decision_analysis
    blocks = [
        f"## {section.name}\n{section.content}"
        for section in facts.output_sections or []
        if not (decision and section.name.casefold() in _DECISION_SECTIONS)
    ]
    if decision:
        blocks.append(_recommendation_block(facts))
    return "\n\n".join(blocks)


def _render_output_template(ctx: Context) -> tuple[str, list[tuple[str, str, str]]]:
    facts = ctx.facts
    if facts.output_format:
        return facts.output_format, []
    task = facts.task_type
    needs: list[tuple[str, str, str]] = []
    if facts.output_sections:
        return _render_sections(facts), needs
    if task == TaskType.summarization:
        if facts.dimensions:
            text = OUTPUT_TEMPLATES[task].format(
                n=len(facts.dimensions), dims=numbered(facts.dimensions)
            )
        else:
            placeholder = "[AUTHOR: 3 summary dimensions]"
            needs.append(("dimensions", placeholder, "summary needs named dimensions"))
            text = OUTPUT_TEMPLATES[task].format(n=3, dims=placeholder)
        return text, needs
    if task in (TaskType.classification, TaskType.domain_labeling):
        if facts.allowed_values:
            allowed = ", ".join(facts.allowed_values)
            return OUTPUT_TEMPLATES[task].format(allowed=allowed), needs
        # The request states no labels; a canonical-name slot beats an unfillable placeholder.
        return (
            "Respond with exactly one line containing only the label:\n<the canonical label name>",
            needs,
        )
    if task == TaskType.question_answering:
        words = (
            f" Keep the answer under {facts.max_words} words."
            if facts.max_words
            else ""
        )
        return OUTPUT_TEMPLATES[task].format(words=words), needs
    if task == TaskType.decision_analysis:
        if facts.dimensions:
            dims = numbered(facts.dimensions)
        else:
            dims = "[AUTHOR: 2–4 assessment dimensions]"
            needs.append(("dimensions", dims, "assessment needs named dimensions"))
        return OUTPUT_TEMPLATES[task].format(dims=dims), needs
    if task == TaskType.planning:
        if facts.dimensions:
            dims = numbered(facts.dimensions)
        else:
            dims = "[AUTHOR: 2–4 plan phases]"
            needs.append(("dimensions", dims, "plan needs named phases"))
        return OUTPUT_TEMPLATES[task].format(dims=dims), needs
    if task == TaskType.structured_extraction:
        if facts.output_fields:
            lines = []
            for field in facts.output_fields:
                label = (
                    field.get("label", "") if isinstance(field, dict) else field.label
                )
                hint = field.get("hint", "") if isinstance(field, dict) else field.hint
                lines.append(f"{label}: [{hint or 'value'}]")
            text = (
                "Respond with exactly these labeled lines, in this order, one value per line:\n"
                + "\n".join(lines)
            )
            return text, needs
        needs.append(
            ("output_fields", "[AUTHOR: field names]", "extraction needs field names")
        )
        return OUTPUT_TEMPLATES[task], needs
    if task == TaskType.format_conversion:
        needs.append(
            (
                "output_format",
                "[AUTHOR: target format]",
                "conversion needs a target format",
            )
        )
        return OUTPUT_TEMPLATES[task], needs
    needs.append(
        (
            "output_format",
            "[AUTHOR: output form — sections, length, or free form]",
            "open task needs an output form",
        )
    )
    return OUTPUT_TEMPLATES[task], needs


def _create_output_format(ctx: Context, rule: Rule) -> None:
    text, needs = _render_output_template(ctx)
    for field, placeholder, reason in needs:
        ctx.need(rule, field, placeholder, reason)
    ctx.doc.add_block(
        SectionKey.OUTPUT_FORMAT, Block(kind="text", text=text), _OUTPUT_JUSTIFICATION
    )


def _a15_applies(ctx: Context) -> bool:
    return _output_missing(ctx.doc)


def _a15_apply(ctx: Context) -> None:
    rule = _rule("A1.5")
    _create_output_format(ctx, rule)
    ctx.record(rule, "added_section", "Output Format section added")


def _a29_applies(ctx: Context) -> bool:
    return True


def _a29_apply(ctx: Context) -> None:
    rule = _rule("A2.9")
    if _output_missing(ctx.doc):
        _create_output_format(ctx, rule)
        ctx.record(rule, "added_section", "Output Format section added")
        return
    section = ctx.doc.sections.get(SectionKey.OUTPUT_FORMAT)
    if section is not None and section.justification == _OUTPUT_JUSTIFICATION:
        ctx.record(rule, "added_section", "Output Format section added")
    else:
        ctx.record(rule, "validation", "Output Format present")


# --- A1.7 ---


def _a17_applies(ctx: Context) -> bool:
    if ctx.facts.evidence_contract:
        return False
    text = (
        _section_text(ctx.doc, SectionKey.OUTPUT_FORMAT)
        + "\n"
        + _section_text(ctx.doc, SectionKey.CONSTRAINTS)
    )
    if "exactly" in text.lower():
        return False
    if re.search(r"\d", text) is not None:
        return False
    if ctx.facts.max_words is not None or ctx.facts.allowed_values:
        return True
    # The authored shape already constrains the output; a generic
    # placeholder would only read as an unfinished template.
    return not (ctx.facts.output_sections or ctx.facts.output_format)


def _a17_apply(ctx: Context) -> None:
    rule = _rule("A1.7")
    facts = ctx.facts
    if facts.max_words is not None:
        _add_constraint(
            ctx.doc, f"Keep the response under {facts.max_words} words.", "A1.7"
        )
        ctx.record(rule, "inserted", "measurable word-cap criterion")
    elif facts.allowed_values:
        _add_constraint(
            ctx.doc,
            f"Assign exactly one of: {', '.join(facts.allowed_values)}.",
            "A1.7",
        )
        ctx.record(rule, "inserted", "measurable allowed-values criterion")
    else:
        placeholder = ctx.need(
            rule,
            "acceptance_criteria",
            "[AUTHOR: measurable acceptance criterion, e.g. a word cap or allowed values]",
            "no testable criterion",
        )
        _add_constraint(ctx.doc, placeholder, "A1.7")
        ctx.record(rule, "inserted", "measurable criterion requested from the author")


def _input_ref(ctx: Context) -> str:
    """How a constraint names the input area: `# Input`, the one block's label, or the group."""
    if ctx.facts.input_materials and not ctx.doc.inputs:
        return "`# Input`"
    labels = [s.label for s in ctx.doc.inputs if s.label]
    if labels == ["Input"]:
        return "`# Input`"
    if len(labels) == 1:
        return f"the {labels[0]} block"
    if labels:
        return "the labelled input blocks"
    return f"the {ctx.facts.input_label} block"


def _add_materials(ctx: Context, rule: Rule) -> None:
    slots: list[Block] = []
    for material in ctx.facts.input_materials or []:
        if _section_contains(ctx.doc, material.name):
            continue
        if _find_variable(ctx.facts, material.name) is None:
            ctx.facts.variables.append(RegisteredVariable(name=material.name))
        description = material.description or ctx.need(
            rule,
            f"input_materials.{material.name}",
            "[AUTHOR: what this material must contain]",
            "input slot without a description",
        )
        slots.append(
            Block(
                kind="slot",
                text="{{" + material.name + "}}",
                label=material.name.replace("_", " ").title(),
                description=f"- `{{{{{material.name}}}}}` — {description}",
                untrusted=ctx.req.input_untrusted,
            )
        )
        ctx.record(rule, "added_section", "input slot for {{" + material.name + "}}")
    if not slots:
        return
    first, *rest = slots
    section = ctx.doc.add_input("Input", first)
    section.justification = "A1.4 material the request operates on"
    section.blocks.extend(rest)


# --- A1.4 ---


def _a14_applies(ctx: Context) -> bool:
    if ctx.facts.input_materials:
        return any(
            not _section_contains(ctx.doc, m.name) for m in ctx.facts.input_materials
        )
    if ctx.facts.variables:
        return any(not _section_contains(ctx.doc, v.name) for v in ctx.facts.variables)
    # Pasted data becomes a slot only when the prompt recurs (A1.12); a one-off keeps it verbatim.
    return bool(
        ctx.facts.partition_valid
        and ctx.facts.input_text
        and ctx.facts.recurrence == "recurring"
    )


def _a14_apply(ctx: Context) -> None:
    rule = _rule("A1.4")
    if ctx.facts.input_materials:
        _add_materials(ctx, rule)
        return
    if ctx.facts.variables:
        for variable in ctx.facts.variables:
            if _section_contains(ctx.doc, variable.name):
                continue
            label = _var_label(ctx.facts, variable.name)
            ctx.doc.add_input(
                label,
                Block(
                    kind="slot",
                    text="{{" + variable.name + "}}",
                    label=label,
                    untrusted=ctx.req.input_untrusted,
                ),
            )
            ctx.record(
                rule, "added_section", "input block for {{" + variable.name + "}}"
            )
        return
    label = ctx.facts.input_label
    name = title_snake(label)
    target = None
    for section in ctx.doc.inputs:
        for block in section.blocks:
            if (
                block.kind == "text"
                and (ctx.facts.input_text or "").strip() in block.text
            ):
                target = section
                break
        if target is not None:
            break
    ctx.facts.variables.append(
        RegisteredVariable(name=name, example_value=ctx.facts.input_text)
    )
    slot = Block(
        kind="slot",
        text="{{" + name + "}}",
        label=(target.label if target else label),
        untrusted=ctx.req.input_untrusted,
    )
    if target is not None:
        target.blocks = [slot]
    else:
        ctx.doc.add_input(label, slot)
    ctx.record(rule, "replaced", "inline data moved into a delimited block")


# --- A1.12 ---


def _a112_applies(ctx: Context) -> bool:
    return ctx.facts.recurrence == "recurring" and bool(ctx.doc.inputs)


def _a112_apply(ctx: Context) -> None:
    rule = _rule("A1.12")
    changed = 0
    for section in ctx.doc.inputs:
        for i, block in enumerate(section.blocks):
            if block.kind != "text":
                continue
            stripped = block.text.strip()
            if PLACEHOLDER_RE.fullmatch(stripped):
                section.blocks[i] = Block(
                    kind="slot",
                    text=stripped,
                    label=section.label,
                    untrusted=ctx.req.input_untrusted,
                )
                changed += 1
            elif not PLACEHOLDER_RE.search(stripped):
                name = title_snake(section.label or "input")
                variable = _find_variable(ctx.facts, name)
                if variable is None:
                    ctx.facts.variables.append(
                        RegisteredVariable(name=name, example_value=block.text)
                    )
                elif variable.example_value is None:
                    variable.example_value = block.text
                section.blocks[i] = Block(
                    kind="slot",
                    text="{{" + name + "}}",
                    label=section.label,
                    untrusted=ctx.req.input_untrusted,
                )
                changed += 1
    if changed:
        ctx.record(rule, "replaced", f"{changed} input block(s) parameterised")
    else:
        ctx.record(rule, "validation", "changing input parameterised")


# --- A2.8 ---

_SNAKE_RE = re.compile(r"[a-z][a-z0-9_]*\Z")


def _a28_applies(ctx: Context) -> bool:
    return True


def _a28_apply(ctx: Context) -> None:
    from prompt_service.core.detect import GENERIC_NAME_RE

    rule = _rule("A2.8")
    changes = 0
    blocks = list(_iter_all_blocks(ctx.doc))
    for block in blocks:
        rewritten = SINGLE_BRACE_RE.sub(
            lambda m: "{{" + m.group(1).strip() + "}}", block.text
        )
        if rewritten != block.text:
            block.text = rewritten
            changes += 1
    renames: dict[str, str] = dict(ctx.facts.variable_renames or {})
    for block in blocks:
        for match in PLACEHOLDER_RE.finditer(block.text):
            name = match.group(1).strip()
            if name not in renames and _SNAKE_RE.fullmatch(name) is None:
                renames[name] = title_snake(name)
    for old, new in renames.items():
        pattern = re.compile(r"\{\{\s*" + re.escape(old) + r"\s*\}\}")
        for block in blocks:
            replaced = pattern.sub("{{" + new + "}}", block.text)
            if replaced != block.text:
                block.text = replaced
                changes += 1
        variable = _find_variable(ctx.facts, old)
        if variable is not None:
            variable.name = new
    seen_generic: set[str] = set()
    for block in blocks:
        for name in _placeholders(block.text):
            if name not in seen_generic and GENERIC_NAME_RE.match(name):
                seen_generic.add(name)
                ctx.warn(
                    "A2.8: '{{"
                    + name
                    + "}}' is generic; use a descriptive snake_case name"
                )
                ctx.need(
                    rule,
                    f"variables.{name}",
                    "[AUTHOR: descriptive name for {{" + name + "}}]",
                    "generic placeholder name",
                )
    if changes:
        ctx.record(
            rule,
            "rewrote",
            f"{changes} placeholder occurrence(s) normalised to {{{{snake_case}}}}",
        )
    else:
        ctx.record(
            rule, "validation", "one placeholder syntax ({{snake_case}}) throughout"
        )


# --- A2.10 ---


def _a210_applies(ctx: Context) -> bool:
    return True


def _a210_apply(ctx: Context) -> None:
    rule = _rule("A2.10")
    fixed = 0
    for section in ctx.doc.inputs:
        for block in section.blocks:
            if block.kind != "text":
                continue
            if block.label is None:
                block.label = section.label
            if "```" in block.text or "</" in block.text:
                block.kind = "fenced"
                block.fence = "xml"
                ctx.record(
                    rule, "inserted", "XML tags (content carries backticks/markup)"
                )
            else:
                block.kind = "fenced"
                block.fence = "text"
                ctx.record(rule, "inserted", "```text fence")
            fixed += 1
    if not fixed:
        ctx.record(rule, "validation", "all input blocks delimited (```text)")


# --- A2.11 ---


def _a211_applies(ctx: Context) -> bool:
    return True


def _a211_apply(ctx: Context) -> None:
    rule = _rule("A2.11")
    fixed = False
    fence_lines = [
        line for line in ctx.req.raw_prompt.splitlines() if FENCE_LINE_RE.match(line)
    ]
    if len(fence_lines) % 2 == 1:
        candidates = [
            block
            for block in _iter_text_blocks(ctx.doc)
            if sum(1 for line in block.text.splitlines() if FENCE_LINE_RE.match(line))
            % 2
            == 1
        ]
        if candidates:
            candidates[-1].text = candidates[-1].text.rstrip() + "\n```"
            ctx.record(rule, "rewrote", "closed unclosed fence")
            fixed = True
    if "```" in ctx.req.raw_prompt and re.search(
        r"<\w+>.*?</\w+>", ctx.req.raw_prompt, re.DOTALL
    ):
        for block in _iter_text_blocks(ctx.doc):
            if "```" in block.text:
                continue
            match = XML_DELIM_RE.search(block.text)
            if match and block.text.strip() == match.group(0).strip():
                span = match.group(0)
                inner = span[span.index(">") + 1 : span.rindex("<")].strip()
                block.text = inner
                block.kind = "fenced"
                block.fence = "text"
                ctx.record(rule, "rewrote", "unified XML delimiters to fences")
                fixed = True
    if not fixed:
        ctx.record(rule, "validation", "one delimiter style; all fences closed")


# --- A2.21 ---


def _a221_applies(ctx: Context) -> bool:
    if len(ctx.facts.variables) < 2:
        return False
    for section in ctx.doc.sections.values():
        for block in section.blocks:
            if block.kind != "text":
                continue
            for line in block.text.splitlines():
                if len(PLACEHOLDER_RE.findall(line)) >= 2:
                    return True
    for key in (SectionKey.INSTRUCTIONS, SectionKey.CONTEXT):
        if PLACEHOLDER_RE.search(_section_text(ctx.doc, key)):
            return True
    return False


def _a221_apply(ctx: Context) -> None:
    rule = _rule("A2.21")
    touched: set[str] = set()
    for section in ctx.doc.sections.values():
        for block in section.blocks:
            if block.kind != "text" or not PLACEHOLDER_RE.search(block.text):
                continue
            touched |= _placeholders(block.text)
            block.text = PLACEHOLDER_RE.sub("", block.text)
            block.text = re.sub(r"[ \t]{2,}", " ", block.text).strip()
        section.blocks = [
            b for b in section.blocks if b.kind != "text" or b.text.strip()
        ]
    for variable in ctx.facts.variables:
        if _section_contains(ctx.doc, variable.name):
            continue
        label = variable.name.replace("_", " ").title()
        ctx.doc.add_input(
            label,
            Block(
                kind="slot",
                text="{{" + variable.name + "}}",
                label=label,
                untrusted=ctx.req.input_untrusted,
            ),
        )
    instr = ctx.doc.ensure(SectionKey.INSTRUCTIONS)
    if not any("Use the labelled sections above." in b.text for b in instr.blocks):
        instr.blocks.append(Block(kind="text", text="Use the labelled sections above."))
    for name in sorted(touched):
        ctx.record(rule, "moved", "{{" + name + "}} given its own section")


# --- A2.18 ---


def _a218_applies(ctx: Context) -> bool:
    facts = ctx.facts
    if facts.tone is not None:
        text = (
            _section_text(ctx.doc, SectionKey.INSTRUCTIONS)
            + "\n"
            + _section_text(ctx.doc, SectionKey.CONSTRAINTS)
        )
        return not TONE_RE.search(text)
    return facts.task_type in (TaskType.summarization, TaskType.decision_analysis)


def _a218_apply(ctx: Context) -> None:
    rule = _rule("A2.18")
    if ctx.facts.tone is not None:
        _add_constraint(ctx.doc, f"Use {ctx.facts.tone} tone.", "A2.18")
        ctx.record(rule, "inserted", f"tone set to {ctx.facts.tone}")
    else:
        ctx.record(
            rule,
            "advisory",
            "add a tone/register when audience or standard is not obvious (A2.18)",
        )


# --- A2.5 ---


def _a25_applies(ctx: Context) -> bool:
    return True


def _a25_apply(ctx: Context) -> None:
    rule = _rule("A2.5")
    text = (
        _section_text(ctx.doc, SectionKey.INSTRUCTIONS)
        + "\n"
        + _section_text(ctx.doc, SectionKey.CONSTRAINTS)
    )
    if has_contradiction(text, ctx.facts.max_words):
        section = ctx.doc.sections.get(SectionKey.CONSTRAINTS)
        if section is not None:
            counted = [
                (b, line)
                for b in section.blocks
                if b.kind == "text"
                for line in b.text.splitlines()
                if find_word_counts(line)
            ]
            if counted:
                keep = None
                if ctx.facts.max_words is not None:
                    keep = next(
                        (
                            line
                            for _, line in counted
                            if str(ctx.facts.max_words) in line
                        ),
                        None,
                    )
                keep = keep or counted[0][1]
                for block, line in counted:
                    if line != keep:
                        lines = block.text.splitlines()
                        lines.remove(line)
                        block.text = "\n".join(lines).strip()
                section.blocks = [
                    b for b in section.blocks if b.kind != "text" or b.text.strip()
                ]
                ctx.record(rule, "deleted", "contradictory word counts resolved")
    section = ctx.doc.sections.get(SectionKey.CONSTRAINTS)
    n_bullets = sum(
        1
        for b in (section.blocks if section else [])
        for line in b.text.splitlines()
        if line.strip().startswith("- ")
    )
    if n_bullets > 5:
        ctx.warn(
            f"A2.5: {n_bullets} constraints; keep only task-relevant ones (at most 5)"
        )
    ctx.record(
        rule, "advisory", "constraints kept minimal and consistent with the instruction"
    )


# --- A2.4 ---


def _a24_applies(ctx: Context) -> bool:
    return True


def _a24_apply(ctx: Context) -> None:
    rule = _rule("A2.4")
    removed: list[str] = []

    def _drop_vague(sentence: str) -> str | None:
        match = VAGUE_CONSTRAINT_RE.search(sentence)
        if match:
            removed.append(match.group(0))
            return None
        return sentence

    for key in (SectionKey.INSTRUCTIONS, SectionKey.CONSTRAINTS):
        section = ctx.doc.sections.get(key)
        if section is None:
            continue
        for block in section.blocks:
            if block.kind != "text":
                continue
            block.text = map_sentences(block.text, _drop_vague)
        section.blocks = [
            b for b in section.blocks if b.kind != "text" or b.text.strip()
        ]
    if removed:
        for phrase in removed:
            ctx.record(rule, "deleted", f"vague qualifier removed: {phrase}")
    else:
        ctx.record(
            rule,
            "validation",
            "every constraint is specific and verifiable; vague qualifiers absent",
        )


# --- A1.1 ---

_A11_PARTS = (
    ("instructions", SectionKey.INSTRUCTIONS),
    ("context", SectionKey.CONTEXT),
    ("constraints", SectionKey.CONSTRAINTS),
    ("output_format", SectionKey.OUTPUT_FORMAT),
)


def _a11_applies(ctx: Context) -> bool:
    return True


def _a11_apply(ctx: Context) -> None:
    rule = _rule("A1.1")
    for key in list(ctx.doc.sections.keys()):
        section = ctx.doc.sections[key]
        section.blocks = [b for b in section.blocks if b.text.strip()]
        if not section.blocks:
            ctx.doc.remove_section(key)
    ctx.doc.inputs = [
        s for s in ctx.doc.inputs if any(b.text.strip() for b in s.blocks)
    ]
    for key in (SectionKey.INSTRUCTIONS, SectionKey.OUTPUT_FORMAT):
        if key not in ctx.doc.sections:
            placeholder = ctx.need(
                rule,
                key.value,
                f"[AUTHOR: {key.value}]",
                f"missing mandatory {key.value}",
            )
            ctx.doc.add_block(key, Block(kind="text", text=placeholder))
    present = [name for name, key in _A11_PARTS if key in ctx.doc.sections]
    omitted = [name for name, key in _A11_PARTS if key not in ctx.doc.sections]
    if ctx.doc.inputs:
        present.append("inputs")
    else:
        omitted.append("inputs")
    ctx.record(
        rule,
        "validation",
        f"five-part interface: present = {present}; omitted = {omitted} (opt-in, A2.13)",
    )


# --- A2.13 ---

_A213_OPTIONAL = (
    (SectionKey.CONTEXT, "context"),
    (SectionKey.CONSTRAINTS, "constraints"),
    (SectionKey.EXAMPLES, "examples"),
    (SectionKey.FOLLOWUP, "followup"),
)


def _a213_applies(ctx: Context) -> bool:
    return True


def _a213_apply(ctx: Context) -> None:
    if ctx.facts.left_out:
        ctx.warn(
            "A2.13: validation and rollout are switched off, so the plan leaves out: "
            + "; ".join(ctx.facts.left_out)
        )
    entries: list[str] = []
    for key, name in _A213_OPTIONAL:
        section = ctx.doc.sections.get(key)
        if section is not None and section.blocks:
            if section.justification is None:
                section.justification = "requested by caller"
            entries.append(f"{name}: {section.justification}")
    for section in ctx.doc.inputs:
        if section.justification is None:
            section.justification = "requested by caller"
        entries.append(f"input({section.label}): {section.justification}")
    switched_off = [
        name
        for name, included in (
            ("Validation and Rollout", ctx.facts.validation_rollout),
            ("Observation", ctx.req.include_observation),
        )
        if not included
    ]
    ctx.record(
        _rule("A2.13"),
        "advisory",
        f"base pair Instructions + Output Format present; optional sections: {', '.join(entries) if entries else 'none'}"
        + (
            f"; switched off by the request: {', '.join(switched_off)}"
            if switched_off
            else ""
        ),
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
        stage="structure",
        source_file=source_file,
        source_ref=source_ref,
        detect_kind=detect_kind,
        summary=summary,
        applies=applies,
        apply=apply,
    )


RULES = [
    _make(
        "A2.1",
        "A2.1 Single-action imperative instructions",
        DESIGN,
        "§2.2 (L50-63)",
        "mixed",
        "Ensures one imperative `# Instructions` block; separates background from the task",
        _a21_applies,
        _a21_apply,
    ),
    _make(
        "A1.2",
        "A1.2: Rewrite casual prompts into designed prompts",
        FOUNDATIONS,
        "§1.2 (L56-86)",
        "mixed",
        "Detects single-verb casual prompts; triggers dimensions, output format and grounding; flags missing dimensions as author input",
        _a12_applies,
        _a12_apply,
    ),
    _make(
        "A1.3",
        "A1.3: Specify review/decision focus dimensions",
        FOUNDATIONS,
        "§1.2, §1.6.1 (L86-98, L254)",
        "mixed",
        "Inserts `Cover in order:` with the 2–4 named dimensions for summary/assessment tasks",
        _a13_applies,
        _a13_apply,
    ),
    _make(
        "A2.3",
        "A2.3 Ordered directives for multistep outputs",
        DESIGN,
        "§2.2 (L61)",
        "mixed",
        "Writes authored steps as numbered imperatives and gives every step an output section; otherwise orders the review dimensions",
        _a23_applies,
        _a23_apply,
    ),
    _make(
        "A2.2",
        "A2.2 Audience + task boundary in instructions",
        DESIGN,
        "§2.2 (L59-60)",
        "semantic",
        "Appends `Write for <audience>.` when an audience is given",
        _a22_applies,
        _a22_apply,
    ),
    _make(
        "A2.6",
        "A2.6 Static context before instructions",
        DESIGN,
        "§2.4 (L157-175)",
        "mixed",
        "Moves static background into `# Additional Context` ahead of `# Instructions` and replaces its raw wording with the inferred rewrite when that keeps every number, path, reference and identifier",
        _a26_applies,
        _a26_apply,
    ),
    _make(
        "A1.8",
        "A1.8: Make prompts self-contained",
        FOUNDATIONS,
        "§1.6.2 (L258-266)",
        "semantic",
        "Inlines missing team context into `# Additional Context`; history becomes an untrusted Conversation History block",
        _a18_applies,
        _a18_apply,
    ),
    _make(
        "A1.10",
        "A1.10: Add paraphrase-to-taxonomy mapping",
        FOUNDATIONS,
        "(L274)",
        "semantic",
        "Adds a canonical-name → user-descriptions feature map for classification tasks",
        _a110_applies,
        _a110_apply,
    ),
    _make(
        "A2.7",
        "A2.7 Parameterize volatile inputs",
        DESIGN,
        "§2.5 (L227-240)",
        "semantic",
        "Turns changing values into `{{name}}` parameters (inference-suggested) or advises it",
        _a27_applies,
        _a27_apply,
    ),
    _make(
        "A1.6",
        "A1.6: Ground evidence to supplied input",
        FOUNDATIONS,
        "(L96, L214)",
        "mechanical",
        "Adds the evidence contract: inferred citation rules, claim labels, missing-material fallback and scope; otherwise grounds the answer to the input block",
        _a16_applies,
        _a16_apply,
    ),
    _make(
        "A1.5",
        "A1.5: Constrain output shape",
        FOUNDATIONS,
        "§1.2 (L98, L112-129)",
        "mechanical",
        "Adds `# Output Format` (explicit text or task-type template: sections, labels, lines)",
        _a15_applies,
        _a15_apply,
    ),
    _make(
        "A2.9",
        "A2.9 Mandatory output format",
        DESIGN,
        "§2.6 (L390-394)",
        "mechanical",
        "Same action as A1.5: `# Output Format` always present",
        _a29_applies,
        _a29_apply,
    ),
    _make(
        "A1.7",
        "A1.7: Apply specification thinking (task + constraints + acceptance criteria)",
        FOUNDATIONS,
        "§1.6.1 (L246-256)",
        "mixed",
        "Adds a measurable criterion (word cap or allowed values) or flags one as author input",
        _a17_applies,
        _a17_apply,
    ),
    _make(
        "A1.4",
        "A1.4: Label and delimit variable input",
        FOUNDATIONS,
        "§1.2 (L100-108)",
        "mechanical",
        "Gives every variable a `# <Label>` fenced block; turns inferred materials into one described `# Input` section; parameterises pasted data only for recurring prompts",
        _a14_applies,
        _a14_apply,
    ),
    _make(
        "A1.12",
        "A1.12: Templatize stable design vs. changing input",
        FOUNDATIONS,
        "§1.4 (L193-195)",
        "mechanical",
        "Replaces changing inline input with `{{snake_case}}` and keeps the surrounding design fixed",
        _a112_applies,
        _a112_apply,
    ),
    _make(
        "A2.8",
        "A2.8 Consistent parameter syntax and descriptive names",
        DESIGN,
        "§2.5 (L233-236, L380-386)",
        "mechanical",
        "Normalizes to one Jinja2 style with snake_case names; flags generic names",
        _a28_applies,
        _a28_apply,
    ),
    _make(
        "A2.10",
        "A2.10 Default triple-backtick delimiting with XML fallback",
        DESIGN,
        "§2.7 (L491-502, L546-552)",
        "mechanical",
        "Wraps data in ```` ```text ````; switches to XML tags on backtick/markup collision",
        _a210_applies,
        _a210_apply,
    ),
    _make(
        "A2.11",
        "A2.11 Delimiter hygiene and consistency",
        DESIGN,
        "(L554-559, L610-615)",
        "mechanical",
        "Closes unclosed fences, unifies mixed delimiter styles",
        _a211_applies,
        _a211_apply,
    ),
    _make(
        "A2.21",
        "A2.21 Delimiter-pattern multisource sections",
        DESIGN,
        "§4.3 (L1340-1368)",
        "mechanical",
        "Gives each variable its own headed fenced section with `---` separators",
        _a221_applies,
        _a221_apply,
    ),
    _make(
        "A2.18",
        "A2.18 Tone and register calibration",
        DESIGN,
        "§3.4 (L1183)",
        "semantic",
        "Adds `Use <tone> tone.` when a tone is given; advises one for stakeholder outputs",
        _a218_applies,
        _a218_apply,
    ),
    _make(
        "A2.5",
        "A2.5 Constraint minimality and consistency",
        DESIGN,
        "§2.3 (L123-130)",
        "semantic",
        "Resolves contradictory word counts, warns above five constraints",
        _a25_applies,
        _a25_apply,
    ),
    _make(
        "A2.4",
        "A2.4 Falsifiable constraints section",
        DESIGN,
        "§2.3 (L107-130)",
        "mixed",
        "Collects constraints as bullets in `# Constraints`; deletes vague qualifiers",
        _a24_applies,
        _a24_apply,
    ),
    _make(
        "A1.1",
        "A1.1: Enforce five-part engineered interface",
        FOUNDATIONS,
        "§1.1 (L33-39)",
        "mechanical",
        "Guarantees Instructions and Output Format, adds Context/Constraints/Inputs only when justified, splits task from data, reports present and omitted parts",
        _a11_applies,
        _a11_apply,
    ),
    _make(
        "A2.13",
        "A2.13 Minimal composition",
        DESIGN,
        "§2.8 (L619-625)",
        "mixed",
        "Keeps the base pair, drops empty sections, records a justification per optional section and the sections the request switches off",
        _a213_applies,
        _a213_apply,
    ),
]

_RULES.update({r.advice_id: r for r in RULES})
