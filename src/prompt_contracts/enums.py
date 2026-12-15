"""Wire enums for the prompt-enhancement contract.

The enum member value is the wire value (str, Enum).
"""

from enum import Enum


class PromptType(str, Enum):
    query_only = "query_only"
    context_only = "context_only"
    query_context = "query_context"


class TaskType(str, Enum):
    summarization = "summarization"
    classification = "classification"
    structured_extraction = "structured_extraction"
    format_conversion = "format_conversion"
    domain_labeling = "domain_labeling"
    question_answering = "question_answering"
    decision_analysis = "decision_analysis"
    planning = "planning"
    open_generation = "open_generation"


class ShotType(str, Enum):
    zero_shot = "zero_shot"
    one_shot = "one_shot"
    few_shot = "few_shot"


class RiskLevel(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class SplitMode(str, Enum):
    auto = "auto"
    monolith = "monolith"
    system_user = "system_user"


class ReasoningMode(str, Enum):
    auto = "auto"
    direct = "direct"
    cot = "cot"
    react = "react"
