"""Response DTOs for the prompt-service REST API."""

from typing import Literal

from pydantic import BaseModel

from prompt_contracts.catalog import EnumInfo
from prompt_contracts.enums import PromptType, RiskLevel, TaskType


class AppliedRule(BaseModel):
    advice_id: str
    stage: str
    action: str
    detail: str


class AuthorInput(BaseModel):
    advice_id: str
    field: str
    placeholder: str
    reason: str


class VariableContract(BaseModel):
    name: str
    type: str
    source: str | None
    constraints: str | None
    on_absent: str
    allowed_fields: list[str]


class GenerationParameters(BaseModel):
    temperature: float | None
    max_tokens: None = None
    stop_sequences: list[str]
    output_words: int | None
    rationale: str


class SamplingPlan(BaseModel):
    technique: Literal["mean", "mode", "self_consistency", "best_of_n", "single_generation"]
    n: int
    status: Literal["justified", "skipped"]
    reason: str
    rubric: list[str]


class Classification(BaseModel):
    prompt_type: PromptType
    prompt_type_source: str
    task_type: TaskType
    task_type_source: str
    risk_level: RiskLevel
    risk_level_source: str
    recurrence: Literal["one_off", "recurring"]
    split_mode: Literal["monolith", "system_user"]
    few_shot_eligible: bool


class ApprovalPlan(BaseModel):
    pattern: Literal["minimal", "standard", "structured"]
    reviewers: list[str]
    checks: list[str]


class ChangelogStub(BaseModel):
    version: int
    drafted_by: str | None
    reviewed_by: None = None
    review_note: str
    approved_at: None = None
    promoted_at: None = None
    promoted_by: None = None
    change_summary: str
    rollback: str
    rollback_to: None = None


class TestCase(BaseModel):
    input_type: str
    input: str
    expected_behavior: str
    must_contain: list[str] = []
    must_not_contain: list[str] = []
    fails_if: str | None = None


class SecurityInfo(BaseModel):
    conflict_resolved: list[str]
    context_fields_allowed: dict[str, list[str]]
    context_fields_stripped: list[str]


class HealthSignals(BaseModel):
    edit_frequency_90d: int
    editor_count: int
    change_note_quality: str
    test_coverage: str
    test_set_last_updated: str
    marginal_cases: list[str]
    comment_volume: int
    second_reviewer: bool
    call_count: int
    last_used: None = None
    last_reviewed: None = None
    retirement_candidate: bool
    suggested_action: str


class PromptMetadata(BaseModel):
    name: str
    description: str
    use_case: str
    owner: str | None
    status: Literal["draft"]
    version: int
    canonical_for: list[str]
    supersedes: list[str]
    classification: Classification
    variables: list[VariableContract]
    parameters: GenerationParameters
    sampling: SamplingPlan
    reasoning: dict[str, str]
    lifecycle: Literal["draft"]
    deploy_alias: None = None
    promotion: str
    approval: ApprovalPlan
    requires_system_controls: list[str]
    sensitive_in_context: list[str]
    revalidate_on_model_change: bool
    omitted_labels_need_separate_test: list[str]
    security: SecurityInfo
    health: HealthSignals
    retire_policy: dict[str, str]
    guards: dict[str, str]
    inference: dict[str, str]


class ChainTemplates(BaseModel):
    step1_assessment: str
    step2_plan: str


class Variant(BaseModel):
    name: str
    prompt: str


class EnhanceResponse(BaseModel):
    enhanced_prompt: str
    system_prompt: str | None
    user_template: str | None
    metadata: PromptMetadata
    tests: list[TestCase]
    changelog_stub: ChangelogStub
    applied_rules: list[AppliedRule]
    author_inputs: list[AuthorInput]
    warnings: list[str]
    chain_templates: ChainTemplates | None
    variants: list[Variant]


class RuleInfo(BaseModel):
    advice_id: str
    title: str
    stage: str
    source_file: str
    source_ref: str
    detect_kind: str
    summary: str


class MetaResponse(BaseModel):
    prompt_types: list[EnumInfo]
    task_types: list[EnumInfo]
    shot_types: list[EnumInfo]
    risk_levels: list[EnumInfo]
    split_modes: list[EnumInfo]
    reasoning_modes: list[EnumInfo]


class HealthResponse(BaseModel):
    status: str
    inference: str
