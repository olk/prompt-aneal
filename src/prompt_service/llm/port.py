"""LLM inference port: InferenceResult, SemanticInference, NoopInference."""

import re
from collections.abc import Callable
from typing import Annotated, Any, Final, Protocol

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    field_validator,
    model_validator,
)

from prompt_contracts.enums import PromptType, ReasoningMode, RiskLevel, TaskType
from prompt_contracts.requests import AliasMap, EnhanceRequest
from prompt_service.core.detect import PLACEHOLDER_RE, title_snake

#: Accepted reasoning_effort levels (OpenAI vocabulary); "" = omit the param.
REASONING_EFFORT_LEVELS: Final = frozenset(
    {"none", "minimal", "low", "medium", "high", "xhigh", "max"}
)

#: Accepted response_format values: "json_object" sends {"type": "json_object"}; "off" omits the param.
RESPONSE_FORMATS: Final = frozenset({"json_object", "off"})


def _drop_unknown_enum(valid: set[str]) -> Callable[[object], object]:
    def _coerce(v: object) -> object:
        return v if v in valid else None

    return _coerce


_SNAKE_NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
_INPUT_REF: Final = "`# Input`"
_SECTION_PLACEHOLDER: Final = "[AUTHOR: what this section contains]"
_LEVELS: Final = ("high", "medium", "low")


def _text(limit: int, rewrite_placeholders: bool) -> Callable[[object], str]:
    """A stripped string of at most `limit` characters."""

    def _coerce(value: object) -> str:
        text = (
            value if isinstance(value, str) else ("" if value is None else str(value))
        )
        if rewrite_placeholders:
            # A placeholder outside input_materials would be deleted by A2.21.
            text = PLACEHOLDER_RE.sub(_INPUT_REF, text)
        return text.strip()[:limit]

    return _coerce


def _prose(value: object) -> str | None:
    """A stripped, non-empty string; anything else is dropped instead of failing the inference."""
    return (value.strip() or None) if isinstance(value, str) else None


def _records(value: object) -> list[dict[str, Any]]:
    return (
        [item for item in value if isinstance(item, dict)]
        if isinstance(value, list)
        else []
    )


def _text_records(value: object) -> list[dict[str, str]]:
    """Records with their string values only: a null in one must not fail the whole inference."""
    return [
        {key: text for key, text in item.items() if isinstance(text, str)}
        for item in _records(value)
    ]


def _bullet_list(limit: int) -> Callable[[object], list[str] | None]:
    def _coerce(value: object) -> list[str] | None:
        if not isinstance(value, list):
            return None
        kept = [
            # A placeholder outside input_materials would be deleted by A2.21.
            PLACEHOLDER_RE.sub(_INPUT_REF, item).strip()[:limit]
            for item in value
            if isinstance(item, str) and item.strip()
        ]
        return kept or None

    return _coerce


def _criteria(value: object) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    kept = {
        key: PLACEHOLDER_RE.sub(_INPUT_REF, item).strip()
        for key, item in value.items()
        if key in _LEVELS and isinstance(item, str) and item.strip()
    }
    return kept or None


def _max_words(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value > 0 else None
    if isinstance(value, str):
        try:
            number = int(value.strip())
        except ValueError:
            return None
        return number if number > 0 else None
    return None


SafeTaskType = Annotated[
    TaskType | None, BeforeValidator(_drop_unknown_enum({t.value for t in TaskType}))
]
SafePromptType = Annotated[
    PromptType | None,
    BeforeValidator(_drop_unknown_enum({t.value for t in PromptType})),
]
SafeRiskLevel = Annotated[
    RiskLevel | None, BeforeValidator(_drop_unknown_enum({t.value for t in RiskLevel}))
]
SafeReasoningMode = Annotated[
    ReasoningMode | None,
    BeforeValidator(_drop_unknown_enum({t.value for t in ReasoningMode})),
]


class InstructionStep(BaseModel):
    """One imperative step of the authored plan and the output section that presents its result."""

    model_config = ConfigDict(extra="ignore")

    step: Annotated[str, BeforeValidator(_text(500, True))] = ""
    output_section: Annotated[str, BeforeValidator(_text(80, True))] = ""


class OutputSection(BaseModel):
    """A `##` section of the authored output schema and the slot describing its content."""

    model_config = ConfigDict(extra="ignore")

    name: Annotated[str, BeforeValidator(_text(80, True))] = ""
    content: Annotated[str, BeforeValidator(_text(500, True))] = ""


class InputMaterial(BaseModel):
    """Material the request operates on but does not supply."""

    model_config = ConfigDict(extra="ignore")

    name: Annotated[str, BeforeValidator(_text(64, False))] = ""
    description: Annotated[str, BeforeValidator(_text(300, False))] = ""


class InferredRole(BaseModel):
    model_config = ConfigDict(extra="ignore")

    profession: str | None = None
    domain: str | None = None


class InferenceResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    task_type: SafeTaskType = None
    prompt_type: SafePromptType = None
    risk_level: SafeRiskLevel = None
    instruction_text: str | None = None
    context_text: str | None = None
    #: Never truncated: a cut rewrite would silently lose the end of the author's text.
    context_rewrite: Annotated[str | None, BeforeValidator(_prose)] = None
    input_text: str | None = None
    input_label: str | None = None
    audience: str | None = None
    dimensions: list[str] | None = None
    tone: str | None = None
    role: InferredRole | None = None
    scope_statement: str | None = None
    fallback_response: str | None = None
    description: str | None = None
    output_format: str | None = None
    output_fields: list[dict[str, str]] | None = None
    label_definitions: list[dict[str, str]] | None = None
    alias_map: list[AliasMap] | None = None
    positive_rewrites: list[dict[str, str]] | None = None
    imperative_rewrite: str | None = None
    primary_task: str | None = None
    suggested_variables: Annotated[
        list[dict[str, str]] | None, BeforeValidator(_text_records)
    ] = None
    variable_renames: dict[str, str] | None = None
    missing_context: list[str] | None = None
    handles_personal_data: bool | None = None
    stakeholders: list[str] | None = None
    reasoning_mode: SafeReasoningMode = None
    sampling: bool | None = None
    test_inputs: list[dict[str, str]] | None = None
    instruction_steps: Annotated[
        list[InstructionStep] | None, BeforeValidator(_records)
    ] = None
    output_sections: Annotated[
        list[OutputSection] | None, BeforeValidator(_records)
    ] = None
    input_materials: Annotated[
        list[InputMaterial] | None, BeforeValidator(_records)
    ] = None
    evidence_contract: Annotated[
        list[str] | None, BeforeValidator(_bullet_list(300))
    ] = None
    scope_boundary: Annotated[list[str] | None, BeforeValidator(_bullet_list(300))] = (
        None
    )
    decision_options: Annotated[list[str] | None, BeforeValidator(_bullet_list(80))] = (
        None
    )
    confidence_criteria: Annotated[
        dict[str, str] | None, BeforeValidator(_criteria)
    ] = None
    allowed_values: Annotated[list[str] | None, BeforeValidator(_bullet_list(80))] = (
        None
    )
    max_words: Annotated[int | None, BeforeValidator(_max_words)] = None

    @field_validator(
        "instruction_text",
        "context_text",
        "input_text",
        "input_label",
        "audience",
        "tone",
        "scope_statement",
        "fallback_response",
        "description",
        "output_format",
        "imperative_rewrite",
        "primary_task",
    )
    @classmethod
    def _truncate_strings(cls, v: str | None) -> str | None:
        if v is not None and len(v) > 2000:
            return v[:2000]
        return v

    @field_validator("dimensions")
    @classmethod
    def _cut_dimensions(cls, v: list[str] | None) -> list[str] | None:
        if v is not None and len(v) > 4:
            return v[:4]
        return v

    @model_validator(mode="after")
    def _normalise_plan(self) -> "InferenceResult":
        """Clean the authored plan: snake_case material names, caps, no dangling step mapping."""
        materials: list[InputMaterial] = []
        for material in self.input_materials or []:
            name = title_snake(material.name.strip("{}"))
            if _SNAKE_NAME_RE.fullmatch(name) and all(
                m.name != name for m in materials
            ):
                materials.append(
                    InputMaterial(name=name, description=material.description)
                )
        self.input_materials = materials[:6] or None
        sections = [s for s in (self.output_sections or []) if s.name][:6]
        self.output_sections = [
            s if s.content else OutputSection(name=s.name, content=_SECTION_PLACEHOLDER)
            for s in sections
        ] or None
        steps = [s for s in (self.instruction_steps or []) if s.step][:6]
        if not sections:
            steps = [s.model_copy(update={"output_section": ""}) for s in steps]
        self.instruction_steps = steps or None
        self.evidence_contract = (self.evidence_contract or [])[:2] or None
        self.scope_boundary = (self.scope_boundary or [])[:1] or None
        options = (self.decision_options or [])[:4]
        self.decision_options = options if len(options) >= 2 else None
        self.allowed_values = (self.allowed_values or [])[:8] or None
        return self


class SemanticInference(Protocol):
    async def infer(self, request: EnhanceRequest) -> InferenceResult: ...

    def status(self) -> str: ...

    async def aclose(self) -> None: ...


class NoopInference:
    async def infer(self, request: object) -> InferenceResult:
        return InferenceResult()

    def status(self) -> str:
        return "disabled"

    async def aclose(self) -> None:
        return None
