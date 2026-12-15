"""Stage linguistic: A2.16, A2.15, A2.19, A2.17, A2.14."""

import re
from collections.abc import Callable

from prompt_contracts.enums import TaskType
from prompt_service.core.detect import (
    DECISION_RE,
    EMPHASIS_RE,
    FILLER_RE,
    HEDGE_RE,
    QUESTION_FORMS,
)
from prompt_service.core.document import Block, PromptDocument, SectionKey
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


def _first_text_block(doc: PromptDocument, key: SectionKey) -> Block | None:
    section = doc.sections.get(key)
    if section is None:
        return None
    return next((b for b in section.blocks if b.kind == "text"), None)


# --- A2.16 ---


def _a216_applies(ctx: Context) -> bool:
    return bool(FILLER_RE.search(_section_text(ctx.doc, SectionKey.INSTRUCTIONS)))


def _a216_apply(ctx: Context) -> None:
    rule = _rule("A2.16")
    section = ctx.doc.sections.get(SectionKey.INSTRUCTIONS)
    if section is None:
        return
    for block in section.blocks:
        if block.kind != "text":
            continue
        matches = FILLER_RE.findall(block.text)
        if not matches:
            continue
        text = FILLER_RE.sub("", block.text)
        text = re.sub(r" {2,}", " ", text)
        text = re.sub(r"^,\s*", "", text)
        text = re.sub(r"([.!?])\s*,\s*", r"\1 ", text)
        block.text = re.sub(r" {2,}", " ", text).strip()
        for match in matches:
            phrase = match[0] or match[1] if isinstance(match, tuple) else match
            ctx.record(rule, "deleted", f"filler removed: {phrase.strip()}")


# --- A2.15 ---


def _a215_applies(ctx: Context) -> bool:
    first = _first_text_block(ctx.doc, SectionKey.INSTRUCTIONS)
    if first is not None and HEDGE_RE.match(first.text.strip()):
        return True
    rewrite = ctx.facts.imperative_rewrite
    if rewrite and first is not None and first.text.strip() != rewrite.strip():
        return True
    if rewrite and first is None:
        return True
    if ctx.facts.task_type == TaskType.decision_analysis:
        return not DECISION_RE.search(_section_text(ctx.doc, SectionKey.INSTRUCTIONS))
    return False


def _a215_apply(ctx: Context) -> None:
    rule = _rule("A2.15")
    section = ctx.doc.ensure(SectionKey.INSTRUCTIONS)
    first = next((b for b in section.blocks if b.kind == "text"), None)
    rewrite = ctx.facts.imperative_rewrite
    if rewrite and (first is None or first.text.strip() != rewrite.strip()):
        if first is None:
            section.blocks.insert(0, Block(kind="text", text=rewrite.strip()))
        else:
            first.text = rewrite.strip()
        ctx.record(rule, "rewrote", "explicit directive")
    elif first is not None and HEDGE_RE.match(first.text.strip()):
        stripped = HEDGE_RE.sub("", first.text.strip()).strip()
        first.text = stripped[0].upper() + stripped[1:] if stripped else stripped
        ctx.record(rule, "rewrote", "explicit directive")
    if ctx.facts.task_type == TaskType.decision_analysis and not DECISION_RE.search(
        _section_text(ctx.doc, SectionKey.INSTRUCTIONS)
    ):
        section.blocks.append(
            Block(kind="text", text="State your decision, the required fixes, and the next steps.")
        )
        ctx.record(rule, "inserted", "decision directive added")


# --- A2.19 ---


def _question_blocks(doc: PromptDocument) -> list[Block]:
    section = doc.sections.get(SectionKey.INSTRUCTIONS)
    if section is None:
        return []
    return [b for b in section.blocks if b.kind == "text" and b.text.strip().endswith("?")]


def _a219_applies(ctx: Context) -> bool:
    return ctx.facts.task_type != TaskType.open_generation and bool(_question_blocks(ctx.doc))


def _a219_apply(ctx: Context) -> None:
    rule = _rule("A2.19")
    for block in _question_blocks(ctx.doc):
        text = block.text.strip()
        rewritten = None
        for pattern, template in QUESTION_FORMS:
            match = pattern.match(text)
            if match:
                groups = match.groupdict()
                x = groups.get("x", "").strip().rstrip("?").strip()
                if template == "{x}.":
                    x = x[0].upper() + x[1:] if x else x
                rewritten = template.format(x=x)
                break
        if rewritten is None and ctx.facts.imperative_rewrite:
            rewritten = ctx.facts.imperative_rewrite.strip()
        if rewritten is not None:
            block.text = rewritten
            ctx.record(rule, "rewrote", "question form flipped to an imperative")
        else:
            ctx.warn("A2.19: question form kept; rewrite as an imperative for execution tasks")
            ctx.record(rule, "advisory", "question form kept; rewrite as an imperative")


# --- A2.17 ---

_PROHIBITION_COUNT_RE = re.compile(r"(?i)\b(do not|don't|never|avoid)\b")


def _a217_applies(ctx: Context) -> bool:
    text = _section_text(ctx.doc, SectionKey.INSTRUCTIONS)
    if EMPHASIS_RE.search(text):
        return True
    return len(_PROHIBITION_COUNT_RE.findall(text)) > 2


def _a217_apply(ctx: Context) -> None:
    rule = _rule("A2.17")
    section = ctx.doc.sections.get(SectionKey.INSTRUCTIONS)
    if section is not None:
        for block in section.blocks:
            if block.kind != "text":
                continue
            matches = EMPHASIS_RE.findall(block.text)
            if matches:
                block.text = EMPHASIS_RE.sub("", block.text)
                block.text = re.sub(r"!\s*", ". ", block.text)
                block.text = re.sub(r" {2,}", " ", block.text).strip()
                for _ in matches:
                    ctx.record(rule, "deleted", "gratuitous emphasis removed")
    text = _section_text(ctx.doc, SectionKey.INSTRUCTIONS)
    if len(_PROHIBITION_COUNT_RE.findall(text)) > 2:
        applied = False
        for item in ctx.facts.positive_rewrites or []:
            frm = item.get("from", "") if isinstance(item, dict) else getattr(item, "from", "")
            to = item.get("to", "") if isinstance(item, dict) else getattr(item, "to", "")
            if frm and to and frm in text:
                for block in section.blocks if section else []:
                    if block.kind == "text" and frm in block.text:
                        block.text = block.text.replace(frm, to)
                applied = True
        n = len(_PROHIBITION_COUNT_RE.findall(_section_text(ctx.doc, SectionKey.INSTRUCTIONS)))
        if not applied:
            ctx.warn(
                f"A2.17: {n} prohibitions; prefer positive specifications, keep at most 1–2 precise prohibitions"
            )
        ctx.record(rule, "advisory", "positive framing checked")


# --- A2.14 ---

_A214_TASKS = frozenset(
    {
        TaskType.classification,
        TaskType.structured_extraction,
        TaskType.format_conversion,
        TaskType.domain_labeling,
        TaskType.summarization,
        TaskType.planning,
    }
)


def _a214_applies(ctx: Context) -> bool:
    if ctx.facts.task_type == TaskType.open_generation:
        return True
    if ctx.facts.task_type not in _A214_TASKS:
        return False
    text = _section_text(ctx.doc, SectionKey.OUTPUT_FORMAT)
    return re.search(r"\d", text) is None and "exactly" not in text.lower()


def _a214_apply(ctx: Context) -> None:
    rule = _rule("A2.14")
    if ctx.facts.task_type == TaskType.open_generation:
        ctx.record(rule, "advisory", "exploration task: keep the prompt open (low precision)")
        return
    facts = ctx.facts
    if facts.dimensions or facts.allowed_values or facts.max_words is not None:
        ctx.record(rule, "advisory", "precision injected: counts/sections/allowed values")
    else:
        ctx.warn("A2.14: execution task without numbers/sections; add counts and ordered sections")


def _make(advice_id: str, title: str, source_ref: str, detect_kind: str, summary: str, applies: Callable[[Context], bool], apply: Callable[[Context], None]) -> Rule:
    return Rule(
        advice_id=advice_id,
        title=title,
        stage="linguistic",
        source_file=DESIGN,
        source_ref=source_ref,
        detect_kind=detect_kind,
        summary=summary,
        applies=applies,
        apply=apply,
    )


RULES = [
    _make("A2.16", "A2.16 Minimum effective brevity", "§3.3 (L1044-1052)", "mixed", "Deletes politeness/filler phrases", _a216_applies, _a216_apply),
    _make("A2.15", "A2.15 Explicit directness by default", "§3.2 (L962-973)", "semantic", "Strips hedging openers into direct imperatives; adds decision/fixes/next-steps directive for decisions", _a215_applies, _a215_apply),
    _make("A2.19", "A2.19 Question vs statement selection", "§3.4.1 (L1189-1192)", "mixed", "Flips question forms into imperatives for execution tasks", _a219_applies, _a219_apply),
    _make("A2.17", "A2.17 Positive framing and deliberate emphasis", "§3.4 (L1181-1187)", "mixed", "Removes gratuitous emphasis; applies positive rewrites or warns on prohibition-heavy instructions", _a217_applies, _a217_apply),
    _make("A2.14", "A2.14 Precision calibration", "§3.1 (L864-876)", "semantic", "Warns when execution tasks lack counts/sections; keeps exploration prompts open", _a214_applies, _a214_apply),
]

_RULES.update({r.advice_id: r for r in RULES})
