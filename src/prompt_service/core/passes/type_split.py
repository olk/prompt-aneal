"""Stage type_split: A2.31, A2.32, A2.33, A2.34, A2.36."""

from collections.abc import Callable

from prompt_service.core.detect import PLACEHOLDER_RE, estimate_tokens
from prompt_service.core.document import Block, PromptDocument, SectionKey
from prompt_service.core.facts import Facts, RegisteredVariable
from prompt_service.core.render import render_system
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


def _placeholders(text: str) -> set[str]:
    return {m.group(1).strip() for m in PLACEHOLDER_RE.finditer(text)}


def _find_variable(facts: Facts, name: str) -> RegisteredVariable | None:
    for v in facts.variables:
        if v.name == name:
            return v
    return None


def _input_label_for(facts: Facts, name: str) -> str:
    if len(facts.variables) == 1:
        return facts.input_label
    return name.replace("_", " ").title()


# --- A2.31 ---


def _a231_applies(ctx: Context) -> bool:
    return ctx.facts.split_mode == "system_user"


def _a231_apply(ctx: Context) -> None:
    user = ", ".join(v.name for v in ctx.facts.variables) or "{{user_question}}"
    ctx.record(
        _rule("A2.31"),
        "metadata",
        f"system = role/instructions/constraints/static context/output format; user = {user}",
    )


# --- A2.32 ---


def _a232_applies(ctx: Context) -> bool:
    return ctx.facts.split_mode == "system_user"


def _a232_apply(ctx: Context) -> None:
    rule = _rule("A2.32")
    moved = 0
    for section in list(ctx.doc.sections.values()):
        for block in list(section.blocks):
            if block.kind != "text":
                continue
            names = _placeholders(block.text)
            if not names:
                continue
            section.blocks.remove(block)
            for name in sorted(names):
                target = None
                for candidate in ctx.doc.inputs:
                    if any(name in _placeholders(b.text) for b in candidate.blocks):
                        target = candidate
                        break
                if target is None:
                    label = _input_label_for(ctx.facts, name)
                    target = ctx.doc.add_input(
                        label,
                        Block(kind="slot", text="{{" + name + "}}", label=label, untrusted=ctx.req.input_untrusted),
                    )
                else:
                    label = target.label or name
                if block not in target.blocks:
                    target.blocks.append(block)
                section.blocks.append(Block(kind="text", text=f"See the {label} section."))
                moved += 1
    if moved:
        ctx.record(rule, "moved", f"{moved} placeholder block(s) moved out of the system prompt")
    else:
        ctx.record(rule, "validation", "system prompt static: zero placeholders")


# --- A2.33 ---


def _a233_applies(ctx: Context) -> bool:
    return ctx.facts.split_mode == "system_user"


def _a233_apply(ctx: Context) -> None:
    tokens = estimate_tokens(render_system(ctx.doc))
    if tokens > 500:
        ctx.warn("A2.33: system prompt above 500 tokens (target 100-500; 1000+ only for complex workflows)")
    if _section_text(ctx.doc, SectionKey.INSTRUCTIONS).count(" or ") >= 2:
        ctx.warn("A2.33: multiple duties in one system prompt; split into separate system prompts per duty")
    ctx.record(_rule("A2.33"), "advisory", "single-responsibility system prompt checked")


# --- A2.34 (type_split) ---


def _a234_applies(ctx: Context) -> bool:
    return ctx.facts.split_mode == "system_user"


def _a234_apply(ctx: Context) -> None:
    rule = _rule("A2.34")
    shape = ctx.facts.user_shape
    from_request_or_llm = ctx.facts.prompt_type_source in ("request", "llm")
    if shape == "plain" or (shape == "question_plus_data" and from_request_or_llm):
        if _find_variable(ctx.facts, "user_question") is None:
            ctx.facts.variables.append(
                RegisteredVariable(
                    name="user_question",
                    type="string",
                    source="end user",
                    on_absent="respond with the fallback response",
                )
            )
        ctx.facts.user_question_block = True
    ctx.record(rule, "metadata", f"user template shaped for {shape}")


# --- A2.36 ---


def _a236_applies(ctx: Context) -> bool:
    return True

def _a236_apply(ctx: Context) -> None:
    rule = _rule("A2.36")
    fixed_deleted = 0
    fixed_inserted = 0
    if ctx.facts.split_mode == "system_user":
        system_lines = {
            line.strip() for line in render_system(ctx.doc).splitlines() if line.strip()
        }
        for section in ctx.doc.inputs:
            for block in section.blocks:
                if block.kind != "text":
                    continue
                lines = block.text.splitlines()
                kept = [line for line in lines if not (line.strip() and line.strip() in system_lines)]
                if len(kept) != len(lines):
                    block.text = "\n".join(kept).strip()
                    fixed_deleted += 1
            section.blocks = [b for b in section.blocks if b.text.strip()]
    for section in ctx.doc.inputs:
        for block in section.blocks:
            if block.kind == "text" and PLACEHOLDER_RE.search(block.text):
                block.kind = "fenced"
                block.fence = "text"
                fixed_inserted += 1
    if fixed_deleted:
        ctx.record(rule, "deleted", f"{fixed_deleted} duplicated line(s) removed from the user template")
    if fixed_inserted:
        ctx.record(rule, "inserted", f"{fixed_inserted} bare variable block(s) fenced")
    if not fixed_deleted and not fixed_inserted:
        ctx.record(rule, "validation", "no duplicated instructions; all variable blocks fenced")


def _make(advice_id: str, title: str, source_ref: str, detect_kind: str, summary: str, applies: Callable[[Context], bool], apply: Callable[[Context], None]) -> Rule:
    return Rule(
        advice_id=advice_id,
        title=title,
        stage="type_split",
        source_file=DESIGN,
        source_ref=source_ref,
        detect_kind=detect_kind,
        summary=summary,
        applies=applies,
        apply=apply,
    )


RULES = [
    _make("A2.31", "A2.31 System/user split by core question", "§6.4.1 (L2848-2854)", "mixed", "Places role/instructions/constraints/static context/format in the system prompt, data in the user template", _a231_applies, _a231_apply),
    _make("A2.32", "A2.32 Static cache-friendly system prompt", "(L2440-2454)", "mechanical", "Moves every `{{variable}}` out of the system prompt", _a232_applies, _a232_apply),
    _make("A2.33", "A2.33 Single-responsibility system prompt", "§6.2 (L2460-2464, L2498-2504)", "mixed", "Warns above 500 tokens and on multiple duties in one system prompt", _a233_applies, _a233_apply),
    _make("A2.34", "A2.34 User prompt typing and variable delimiting", "§6.3.1 (L2630-2685)", "mixed", "Types the prompt (query-only, context-only, query + context) and shapes the user template; fences all variables", _a234_applies, _a234_apply),
    _make("A2.36", "A2.36 System/user anti-patterns", "§6.4.5 (L3105-3197)", "mechanical", "Strips instructions repeated in the user part; fences bare variables", _a236_applies, _a236_apply),
]

_RULES.update({r.advice_id: r for r in RULES})
