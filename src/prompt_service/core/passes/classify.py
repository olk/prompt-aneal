"""Stage classify: build_facts plus A3.6, A3.5, A3.1, A2.35, A2.34."""

from prompt_contracts.catalog import CATALOG
from prompt_contracts.enums import (
    PromptType,
    ReasoningMode,
    RiskLevel,
    ShotType,
    SplitMode,
    TaskType,
)
from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.detect import (
    CLOSING_STEP_RE,
    FENCE_LINE_RE,
    NAMES_VALIDATION_ROLLOUT_RE,
    normalize_ws,
    without_validation_rollout,
)
from prompt_service.core.facts import TASK_PROFILES, Facts, RegisteredVariable, pick
from prompt_service.core.rules import Context, Rule
from prompt_service.llm.port import InferenceResult, InstructionStep, OutputSection

DESIGN = "docs/09 Part 2 Prompt Design.md"
ADVANCED = "docs/10 Part 3 Advanced Prompting.md"

_TASK_FEW_SHOT = {info.value: info.few_shot for info in CATALOG["task_types"]}

# Task types whose output is sectioned prose. Authored steps, sections and
# evidence rules apply to them only; the other types keep fixed-line templates.
SECTIONED_TASKS: frozenset[TaskType] = frozenset(
    {
        TaskType.decision_analysis,
        TaskType.planning,
        TaskType.summarization,
        TaskType.question_answering,
        TaskType.open_generation,
    }
)


def missing_plan_components(facts: Facts) -> str:
    """Decomposition parts the contract requires for a sectioned task but the plan lacks.

    A supplied `output_format` (request or inference) replaces `output_sections`;
    `instruction_steps` has no substitute. Returns "" when the plan is complete.
    """
    if facts.task_type not in SECTIONED_TASKS:
        return ""
    missing: list[str] = []
    if not facts.instruction_steps:
        missing.append("instruction_steps")
    if not facts.output_sections and not facts.output_format:
        missing.append("output_sections")
    return ", ".join(missing)


def _heuristic_prompt_type(req: EnhanceRequest) -> PromptType:
    if req.variables or req.history or req.examples:
        return PromptType.query_context
    if "{{" in req.raw_prompt:
        return PromptType.query_context
    if FENCE_LINE_RE.search(req.raw_prompt):
        return PromptType.query_context
    if len(req.raw_prompt) > 600:
        return PromptType.query_context
    return PromptType.query_only


def _partition_valid(raw_prompt: str, inf: InferenceResult) -> bool:
    """The inferred slices are verbatim, non-overlapping and cover the prompt in any order."""
    raw = normalize_ws(raw_prompt)
    parts = [
        normalize_ws(part)
        for part in (inf.instruction_text, inf.context_text, inf.input_text)
        if part and part.strip()
    ]
    if not parts or any(part not in raw for part in parts):
        return False
    spans = sorted((raw.find(part), part) for part in parts)
    end = 0
    for start, part in spans:
        if start < end:
            return False
        end = start + len(part)
    return " ".join(part for _, part in spans) == raw


def _drop_validation_rollout(facts: Facts) -> None:
    """Take the closing validation and rollout out of the authored plan, noting it in ``left_out``.

    The inference is told to leave it out; this makes the opt-out hold when it does not.
    The step goes with its section: the step alone still asks for the switched-off part.
    """
    authored_sections = facts.output_sections or []
    authored_steps = facts.instruction_steps or []
    rest = without_validation_rollout(
        [section.name for section in authored_sections]
        + [step.output_section for step in authored_steps]
    )
    sections: list[OutputSection] = []
    for section in authored_sections:
        name = rest[section.name]
        if not name:
            facts.left_out.append(f"section '{section.name}'")
            continue
        if name != section.name:
            section = section.model_copy(update={"name": name})
        sections.append(section)
    facts.output_sections = sections or None
    steps: list[InstructionStep] = []
    for step in authored_steps:
        target = rest[step.output_section]
        if CLOSING_STEP_RE.match(step.step) or (step.output_section and not target):
            facts.left_out.append(f"step '{step.step}'")
            continue
        if target != step.output_section:
            step = step.model_copy(update={"output_section": target})
        steps.append(step)
    facts.instruction_steps = steps or None
    if facts.dimensions_source == "llm":
        dimensions = without_validation_rollout(facts.dimensions or [])
        facts.left_out += [
            f"dimension '{d}'" for d, name in dimensions.items() if not name
        ]
        facts.dimensions, facts.dimensions_source = pick(
            None, [name for name in dimensions.values() if name] or None
        )


def build_facts(req: EnhanceRequest, inf: InferenceResult) -> Facts:
    facts = Facts()
    prompt_type, prompt_source = pick(req.prompt_type, inf.prompt_type)
    if prompt_type is None:
        prompt_type, prompt_source = _heuristic_prompt_type(req), "heuristic"
    facts.prompt_type = prompt_type
    facts.prompt_type_source = prompt_source
    facts.task_type, facts.task_type_source = pick(
        req.task_type, inf.task_type, default=TaskType.question_answering
    )
    facts.risk_level, facts.risk_level_source = pick(
        req.risk_level, inf.risk_level, default=RiskLevel.medium
    )
    facts.recurrence = "recurring" if (req.variables or req.history) else "one_off"
    if req.split_mode == SplitMode.auto:
        facts.split_mode = (
            "system_user" if facts.recurrence == "recurring" else "monolith"
        )
    else:
        facts.split_mode = (
            "system_user" if req.split_mode == SplitMode.system_user else "monolith"
        )
    facts.shot_type = req.shot_type
    facts.shot_type_source = "request"
    facts.audience, facts.audience_source = pick(req.audience, inf.audience)
    facts.tone, facts.tone_source = pick(req.tone, inf.tone)
    facts.max_words, facts.max_words_source = pick(
        req.max_words, getattr(inf, "max_words", None)
    )
    facts.allowed_values, facts.allowed_values_source = pick(
        req.allowed_values, getattr(inf, "allowed_values", None)
    )
    facts.output_format, facts.output_format_source = pick(
        req.output_format, inf.output_format
    )
    facts.dimensions, facts.dimensions_source = pick(req.dimensions, inf.dimensions)
    facts.sampling, facts.sampling_source = pick(req.sampling, inf.sampling)
    facts.scope_statement, facts.scope_statement_source = pick(
        None, inf.scope_statement
    )
    facts.fallback_response, facts.fallback_response_source = pick(
        None, inf.fallback_response
    )
    facts.description, facts.description_source = pick(None, inf.description)
    facts.label_definitions, facts.label_definitions_source = pick(
        None, inf.label_definitions
    )
    facts.alias_map, facts.alias_map_source = pick(req.aliases, inf.alias_map)
    facts.positive_rewrites, facts.positive_rewrites_source = pick(
        None, inf.positive_rewrites
    )
    facts.imperative_rewrite, facts.imperative_rewrite_source = pick(
        None, inf.imperative_rewrite
    )
    facts.primary_task, facts.primary_task_source = pick(None, inf.primary_task)
    facts.test_inputs, facts.test_inputs_source = pick(None, inf.test_inputs)
    facts.missing_context, facts.missing_context_source = pick(
        None, inf.missing_context
    )
    facts.variable_renames, facts.variable_renames_source = pick(
        None, inf.variable_renames
    )
    facts.handles_personal_data, facts.handles_personal_data_source = pick(
        None, inf.handles_personal_data
    )
    facts.stakeholders, facts.stakeholders_source = pick(None, inf.stakeholders)
    facts.output_fields, facts.output_fields_source = pick(None, inf.output_fields)
    facts.suggested_variables, facts.suggested_variables_source = pick(
        None, inf.suggested_variables
    )
    req_role = req.role
    inf_role = inf.role
    facts.role_profession, facts.role_profession_source = pick(
        req_role.profession if req_role else None,
        inf_role.profession if inf_role else None,
        default=TASK_PROFILES[facts.task_type].profession,
    )
    facts.role_domain, facts.role_domain_source = pick(
        req_role.domain if req_role else None,
        inf_role.domain if inf_role else None,
    )
    if req.reasoning_mode != ReasoningMode.auto:
        facts.reasoning_mode, facts.reasoning_mode_source = (
            req.reasoning_mode.value,
            "request",
        )
    elif inf.reasoning_mode is not None and inf.reasoning_mode != ReasoningMode.auto:
        facts.reasoning_mode, facts.reasoning_mode_source = (
            inf.reasoning_mode.value,
            "llm",
        )
    else:
        facts.reasoning_mode, facts.reasoning_mode_source = "direct", "default"
    facts.reasoning_model = req.reasoning_model
    facts.few_shot_eligible = _TASK_FEW_SHOT.get(facts.task_type.value) != "ineligible"
    label, label_source = pick(req.input_label, inf.input_label, default=None)
    if label is None:
        label, label_source = "Target Input", "default"
    facts.input_label, facts.input_label_source = label, label_source
    facts.instruction_text = inf.instruction_text
    facts.context_text = inf.context_text
    facts.context_rewrite = inf.context_rewrite
    facts.input_text = inf.input_text
    facts.partition_valid = _partition_valid(req.raw_prompt, inf)
    sectioned = facts.task_type in SECTIONED_TASKS
    facts.instruction_steps = (
        list(inf.instruction_steps) if sectioned and inf.instruction_steps else None
    )
    facts.output_sections = (
        list(inf.output_sections) if sectioned and inf.output_sections else None
    )
    # The opt-out covers what the service adds, never what the author asks for.
    author_text = [req.raw_prompt, req.output_format, *(req.dimensions or [])]
    facts.validation_rollout = req.include_validation_rollout or any(
        NAMES_VALIDATION_ROLLOUT_RE.search(text) for text in author_text if text
    )
    if not facts.validation_rollout:
        _drop_validation_rollout(facts)
    facts.evidence_contract = (
        list(inf.evidence_contract) if sectioned and inf.evidence_contract else None
    )
    facts.scope_boundary = (
        list(inf.scope_boundary) if sectioned and inf.scope_boundary else None
    )
    facts.input_materials = list(inf.input_materials) if inf.input_materials else None
    if facts.task_type is TaskType.decision_analysis:
        facts.decision_options = (
            list(inf.decision_options) if inf.decision_options else None
        )
        facts.confidence_criteria = (
            dict(inf.confidence_criteria) if inf.confidence_criteria else None
        )
    if facts.input_label_source == "default" and (
        facts.instruction_steps or facts.evidence_contract
    ):
        # Authored text refers to "# Input"; give an unlabelled inline block that heading.
        facts.input_label = "Input"
    facts.variables = [
        RegisteredVariable(
            name=v.name,
            example_value=v.example_value,
            type=v.type,
            source=v.source,
            on_absent=v.on_absent,
            allowed_fields=list(v.allowed_fields),
            max_length=v.max_length,
        )
        for v in req.variables
    ]
    return facts


def _a36_applies(ctx: Context) -> bool:
    return ctx.facts.shot_type != ShotType.zero_shot and not ctx.facts.few_shot_eligible


def _a36_apply(ctx: Context) -> None:
    from prompt_service.core.passes.classify import RULE_A3_6

    ctx.facts.shot_type = ShotType.zero_shot
    detail = "few-shot skipped for open-ended generation; zero-shot kept (A3.6)"
    ctx.record(RULE_A3_6, "downgraded", detail)
    ctx.warn(detail)


def _a35_applies(ctx: Context) -> bool:
    return ctx.facts.shot_type != ShotType.zero_shot


def _a35_apply(ctx: Context) -> None:
    from prompt_service.core.passes.classify import RULE_A3_5

    n = len(ctx.req.examples)
    ctx.record(RULE_A3_5, "validation", f"{n} example(s), within the 1–2 budget (A3.5)")


def _a31_applies(ctx: Context) -> bool:
    return ctx.facts.shot_type == ShotType.zero_shot


def _a31_apply(ctx: Context) -> None:
    from prompt_service.core.passes.classify import RULE_A3_1

    ctx.record(
        RULE_A3_1,
        "advisory",
        "zero-shot baseline (A3.1): no Reference Examples; add 1–2 examples only on measured failure",
    )


def _a235_applies(ctx: Context) -> bool:
    return True


def _a235_apply(ctx: Context) -> None:
    from prompt_service.core.passes.classify import RULE_A2_35

    if ctx.req.split_mode == SplitMode.auto:
        reason = (
            "recurring use → system/user separation"
            if ctx.facts.split_mode == "system_user"
            else "one-off → single prompt"
        )
    else:
        reason = "explicit request"
    ctx.record(RULE_A2_35, "metadata", f"{ctx.facts.split_mode}: {reason}")


def _a234_applies(ctx: Context) -> bool:
    return True


def _a234_apply(ctx: Context) -> None:
    from prompt_service.core.passes.classify import RULE_A2_34_CLASSIFY

    if ctx.facts.prompt_type == PromptType.query_only and not ctx.facts.variables:
        ctx.facts.user_shape = "plain"
    elif ctx.facts.prompt_type == PromptType.context_only:
        ctx.facts.user_shape = "data_only"
    else:
        ctx.facts.user_shape = "question_plus_data"
    ctx.record(
        RULE_A2_34_CLASSIFY,
        "metadata",
        f"user prompt typed: {ctx.facts.prompt_type.value} → {ctx.facts.user_shape}",
    )


RULE_A3_6 = Rule(
    advice_id="A3.6",
    title="A3.6 Gate few-shot by task type",
    stage="classify",
    source_file=ADVANCED,
    source_ref="(L84-92)",
    detect_kind="semantic",
    summary="Downgrades few-shot to zero-shot for open-ended generation",
    applies=_a36_applies,
    apply=_a36_apply,
)
RULE_A3_5 = Rule(
    advice_id="A3.5",
    title="A3.5 Enforce 1–2 example budget; swap pairs, don't stuff lists",
    stage="classify",
    source_file=ADVANCED,
    source_ref="(L82, L390-392)",
    detect_kind="mechanical",
    summary="Enforces one or two examples (422 otherwise)",
    applies=_a35_applies,
    apply=_a35_apply,
)
RULE_A3_1 = Rule(
    advice_id="A3.1",
    title="A3.1 Zero-shot baseline first",
    stage="classify",
    source_file=ADVANCED,
    source_ref="§7.2 (L46-74)",
    detect_kind="semantic",
    summary="Default: no Reference Examples; advisory to add examples only on measured failure",
    applies=_a31_applies,
    apply=_a31_apply,
)
RULE_A2_35 = Rule(
    advice_id="A2.35",
    title="A2.35 Separation-vs-monolith decision",
    stage="classify",
    source_file=DESIGN,
    source_ref="§6.4.4 (L3018-3035)",
    detect_kind="mixed",
    summary="Chooses system/user separation for recurring use, a single prompt for one-offs",
    applies=_a235_applies,
    apply=_a235_apply,
)
RULE_A2_34_CLASSIFY = Rule(
    advice_id="A2.34",
    title="A2.34 User prompt typing and variable delimiting",
    stage="classify",
    source_file=DESIGN,
    source_ref="§6.3.1 (L2630-2685)",
    detect_kind="mixed",
    summary="Types the prompt (query-only, context-only, query + context) and shapes the user template; fences all variables",
    applies=_a234_applies,
    apply=_a234_apply,
)

RULES = [RULE_A3_6, RULE_A3_5, RULE_A3_1, RULE_A2_35, RULE_A2_34_CLASSIFY]
