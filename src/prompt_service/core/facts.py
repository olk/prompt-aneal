"""Resolved facts, task profiles and output templates."""

from dataclasses import dataclass, field
from typing import Any, Literal, overload

from prompt_contracts.enums import (
    PromptType,
    ReasoningMode,
    RiskLevel,
    ShotType,
    TaskType,
)
from prompt_service.llm.port import InputMaterial, InstructionStep, OutputSection


@overload
def pick[T](
    request_value: T | None, inference_value: T | None, default: T
) -> tuple[T, str]: ...
@overload
def pick[T](
    request_value: T | None, inference_value: T | None, default: None = ...
) -> tuple[T | None, str]: ...
def pick[T](
    request_value: T | None, inference_value: T | None, default: T | None = None
) -> tuple[T | None, str]:
    if request_value is not None:
        return request_value, "request"
    if inference_value is not None:
        return inference_value, "llm"
    if default is not None:
        return default, "default"
    return default, "none"


type Recurrence = Literal["one_off", "recurring"]
type ResolvedSplit = Literal["monolith", "system_user"]
type SamplingStatus = Literal["justified", "skipped"]
type SamplingTechnique = Literal[
    "mean", "mode", "self_consistency", "best_of_n", "single_generation"
]
type ApprovalPattern = Literal["minimal", "standard", "structured"]


@dataclass(frozen=True)
class TaskProfile:
    profession: str
    expertise: str
    scope_verb: str
    fallback: str
    temperature: float | None


TASK_PROFILES: dict[TaskType, TaskProfile] = {
    TaskType.summarization: TaskProfile(
        profession="senior technical writer",
        expertise="summarizing engineering artifacts",
        scope_verb="to summarize the content in the {input} block",
        fallback="I can only summarize the provided content. Please provide valid input.",
        temperature=None,
    ),
    TaskType.classification: TaskProfile(
        profession="data analyst",
        expertise="categorizing records against defined taxonomies",
        scope_verb="to classify the content in the {input} block using exactly one of the allowed labels",
        fallback="I can only classify the provided content. Please provide valid input.",
        temperature=0.2,
    ),
    TaskType.structured_extraction: TaskProfile(
        profession="data engineer",
        expertise="extracting structured fields from unstructured text",
        scope_verb="to extract the requested fields from the content in the {input} block",
        fallback="I can only extract the requested fields from the provided content. Please provide valid input.",
        temperature=0.2,
    ),
    TaskType.format_conversion: TaskProfile(
        profession="software engineer",
        expertise="converting content between formats",
        scope_verb="to convert the content in the {input} block to the requested format",
        fallback="I can only convert the provided content to the requested format. Please provide valid input.",
        temperature=0.2,
    ),
    TaskType.domain_labeling: TaskProfile(
        profession="domain specialist",
        expertise="labeling inputs with domain-specific categories",
        scope_verb="to label the content in the {input} block using exactly one of the allowed labels",
        fallback="I can only label the provided content. Please provide valid input.",
        temperature=0.2,
    ),
    TaskType.question_answering: TaskProfile(
        profession="knowledge engineer",
        expertise="answering questions from provided material",
        scope_verb="to answer questions about the content in the {input} block",
        fallback="I can only answer questions about the provided content. Please provide valid input.",
        temperature=None,
    ),
    TaskType.decision_analysis: TaskProfile(
        profession="senior technical lead",
        expertise="assessing proposals and producing decisions",
        scope_verb="to assess the content in the {input} block and state a recommendation",
        fallback="I can only assess the provided content. Please provide valid input.",
        temperature=None,
    ),
    TaskType.planning: TaskProfile(
        profession="senior technical lead",
        expertise="turning requirements into executable plans",
        scope_verb="to turn the content in the {input} block into an executable plan",
        fallback="I can only plan from the provided content. Please provide valid input.",
        temperature=None,
    ),
    TaskType.open_generation: TaskProfile(
        profession="professional writer",
        expertise="drafting open-ended content",
        scope_verb="to help with the content in the {input} block",
        fallback="I can only help with the provided content. Please provide valid input.",
        temperature=None,
    ),
}

OUTPUT_TEMPLATES: dict[TaskType, str] = {
    TaskType.summarization: "Write {n} short labeled sections:\n{dims}\nOne paragraph per section.",
    TaskType.classification: "Respond with exactly one line containing only the label:\n<one of: {allowed}>",
    TaskType.domain_labeling: "Respond with exactly one line containing only the label:\n<one of: {allowed}>",
    TaskType.structured_extraction: "Respond with exactly these labeled lines, in this order, one value per line:\n[AUTHOR: field names]",
    TaskType.format_conversion: "Return only the converted content in [AUTHOR: target format]. No commentary.",
    TaskType.question_answering: "Answer in plain prose.{words}",
    TaskType.decision_analysis: 'Write a structured assessment with these sections in order:\n{dims}\nEnd with "Recommendation:" and "Confidence: high, medium, or low".',
    TaskType.planning: 'Write the plan with these sections in order:\n{dims}\nEnd with "Next steps:" listing the immediate actions.',
    TaskType.open_generation: "[AUTHOR: output form — sections, length, or free form]",
}


DEFAULT_DECISION_OPTIONS: tuple[str, ...] = ("Adopt", "Reject", "Hybrid")
DEFAULT_CONFIDENCE_CRITERIA: dict[str, str] = {
    "high": "every deciding claim is supported by supplied evidence",
    "medium": "the deciding claim rests on documented facts or a stated assumption",
    "low": "the deciding evidence is missing or conflicting",
}


@dataclass
class RegisteredVariable:
    name: str
    example_value: str | None = None
    type: str | None = None
    source: str | None = None
    on_absent: str | None = None
    allowed_fields: list[str] = field(default_factory=list)
    max_length: int | None = None


@dataclass
class Facts:
    prompt_type: PromptType = PromptType.query_only
    prompt_type_source: str = "none"
    task_type: TaskType = TaskType.question_answering
    task_type_source: str = "none"
    risk_level: RiskLevel = RiskLevel.medium
    risk_level_source: str = "none"
    recurrence: Recurrence = "one_off"
    split_mode: ResolvedSplit = "monolith"
    shot_type: ShotType = ShotType.zero_shot
    shot_type_source: str = "request"
    audience: str | None = None
    audience_source: str = "none"
    tone: str | None = None
    tone_source: str = "none"
    max_words: int | None = None
    max_words_source: str = "none"
    allowed_values: list[str] | None = None
    allowed_values_source: str = "none"
    output_format: str | None = None
    output_format_source: str = "none"
    dimensions: list[str] | None = None
    dimensions_source: str = "none"
    scope_statement: str | None = None
    scope_statement_source: str = "none"
    fallback_response: str | None = None
    fallback_response_source: str = "none"
    description: str | None = None
    description_source: str = "none"
    sampling: bool | None = None
    sampling_source: str = "none"
    label_definitions: list[dict[str, str]] | None = None
    label_definitions_source: str = "none"
    alias_map: list[Any] | None = None
    alias_map_source: str = "none"
    positive_rewrites: list[dict[str, str]] | None = None
    positive_rewrites_source: str = "none"
    imperative_rewrite: str | None = None
    imperative_rewrite_source: str = "none"
    primary_task: str | None = None
    primary_task_source: str = "none"
    test_inputs: list[dict[str, str]] | None = None
    test_inputs_source: str = "none"
    missing_context: list[str] | None = None
    missing_context_source: str = "none"
    variable_renames: dict[str, str] | None = None
    variable_renames_source: str = "none"
    handles_personal_data: bool | None = None
    handles_personal_data_source: str = "none"
    stakeholders: list[str] | None = None
    stakeholders_source: str = "none"
    output_fields: list[dict[str, str]] | None = None
    output_fields_source: str = "none"
    suggested_variables: list[dict[str, str]] | None = None
    suggested_variables_source: str = "none"
    instruction_text: str | None = None
    context_text: str | None = None
    context_rewrite: str | None = None
    input_text: str | None = None
    partition_valid: bool = False
    input_label: str = "Target Input"
    input_label_source: str = "none"
    role_profession: str = "knowledge engineer"
    role_profession_source: str = "none"
    role_domain: str | None = None
    role_domain_source: str = "none"
    reasoning_mode: str = "direct"
    reasoning_mode_source: str = "none"
    reasoning_model: bool = False
    few_shot_eligible: bool = True
    user_shape: str = "plain"
    casual: bool = False
    user_question_block: bool = False
    order_swapped_variant: bool = False
    omitted_labels: list[str] = field(default_factory=list)
    reasoning: dict[str, str] = field(default_factory=dict)
    sampling_on: bool = False
    sampling_status: SamplingStatus = "skipped"
    sampling_reason: str = ""
    sampling_technique: SamplingTechnique = "single_generation"
    sampling_n: int = 1
    sampling_temperature: float | None = None
    aggregation: str | None = None
    rubric: list[str] = field(default_factory=list)
    output_kind: str = "prose"
    conflict_resolved: list[str] = field(default_factory=list)
    context_fields_allowed: dict[str, list[str]] = field(default_factory=dict)
    context_fields_stripped: list[str] = field(default_factory=list)
    requires_system_controls: list[str] = field(default_factory=list)
    sensitive_in_context: list[str] = field(default_factory=list)
    revalidate_on_model_change: bool = False
    variables: list[RegisteredVariable] = field(default_factory=list)
    instruction_steps: list[InstructionStep] | None = None
    output_sections: list[OutputSection] | None = None
    input_materials: list[InputMaterial] | None = None
    evidence_contract: list[str] | None = None
    scope_boundary: list[str] | None = None
    decision_options: list[str] | None = None
    confidence_criteria: dict[str, str] | None = None
    inference_status: str = "disabled"
    plan_incomplete: str = ""
    #: False: the caller opted out and the author's own text names neither.
    validation_rollout: bool = True
    #: Authored parts the opt-out removed, for the A2.13 warning.
    left_out: list[str] = field(default_factory=list)


__all__ = [
    "DEFAULT_CONFIDENCE_CRITERIA",
    "DEFAULT_DECISION_OPTIONS",
    "OUTPUT_TEMPLATES",
    "TASK_PROFILES",
    "Facts",
    "ReasoningMode",
    "RegisteredVariable",
    "TaskProfile",
    "pick",
]
