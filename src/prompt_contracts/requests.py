"""Request DTOs for POST /api/v1/enhance."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from prompt_contracts.enums import (
    PromptType,
    ReasoningMode,
    RiskLevel,
    ShotType,
    SplitMode,
    TaskType,
)

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant", "system"]
    content: str


class Variable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    example_value: str | None = None
    type: str | None = None
    source: str | None = None
    on_absent: str | None = None
    allowed_fields: list[str] = []
    max_length: int | None = None

    @field_validator("name")
    @classmethod
    def _check_name(cls, v: str) -> str:
        if not _NAME_RE.match(v):
            raise ValueError("name must match ^[a-z][a-z0-9_]{0,63}$")
        return v


class Example(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: str = Field(min_length=1)
    output: str = Field(min_length=1)


class RoleSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profession: str | None = None
    domain: str | None = None


class AliasMap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    canonical: str
    descriptions: list[str]


class EnhanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    raw_prompt: str = Field(min_length=1, max_length=20000)
    assign_role: bool = False
    prompt_type: PromptType | None = None
    shot_type: ShotType = ShotType.zero_shot
    examples: list[Example] = []
    task_type: TaskType | None = None
    audience: str | None = None
    variables: list[Variable] = []
    history: list[Message] = []
    risk_level: RiskLevel | None = None
    dimensions: list[str] | None = Field(default=None, max_length=4)
    allowed_values: list[str] | None = None
    tone: str | None = None
    max_words: int | None = Field(default=None, ge=1)
    output_format: str | None = None
    input_label: str | None = None
    input_untrusted: bool = True
    #: Some LLMs (Anthropic's among them) take these two parts for a terms-of-service
    #: violation and stop working; False keeps the part out of the generated prompts.
    include_validation_rollout: bool = True
    include_observation: bool = True
    split_mode: SplitMode = SplitMode.auto
    role: RoleSpec | None = None
    aliases: list[AliasMap] | None = None
    reasoning_mode: ReasoningMode = ReasoningMode.auto
    reasoning_model: bool = False
    sampling: bool | None = None
    name: str | None = None
    owner: str | None = None

    @field_validator("dimensions")
    @classmethod
    def _check_dimensions(cls, v: list[str] | None) -> list[str] | None:
        if v is not None:
            for item in v:
                if len(item) < 1:
                    raise ValueError("dimensions entries must be non-empty")
        return v

    @field_validator("name")
    @classmethod
    def _check_name(cls, v: str | None) -> str | None:
        if v is not None and not _SLUG_RE.match(v):
            raise ValueError("name must match ^[a-z0-9][a-z0-9-]{0,63}$")
        return v

    @model_validator(mode="after")
    def _check_shot_budget_and_names(self) -> "EnhanceRequest":
        n = len(self.examples)
        if self.shot_type == ShotType.one_shot and n != 1:
            raise ValueError("one_shot requires exactly 1 example")
        if self.shot_type == ShotType.few_shot and n != 2:
            raise ValueError("few_shot requires exactly 2 examples")
        names = [v.name for v in self.variables]
        if len(names) != len(set(names)):
            raise ValueError("variable names must be unique")
        return self
