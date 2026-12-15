"""Single-sourced enum catalog for API metadata and UI selects."""

from pydantic import BaseModel

FOUNDATIONS = "docs/08 Part 1 Foundations.md"
DESIGN = "docs/09 Part 2 Prompt Design.md"
ADVANCED = "docs/10 Part 3 Advanced Prompting.md"
PRACTICE = "docs/11 Part 4 Practice.md"


class EnumInfo(BaseModel):
    value: str
    label: str
    description: str
    advice_ids: list[str]
    source_file: str
    few_shot: str | None = None


CATALOG: dict[str, list[EnumInfo]] = {
    "prompt_types": [
        EnumInfo(
            value="query_only",
            label="Query Only",
            description="Type 1 query-based",
            advice_ids=["A2.34"],
            source_file=DESIGN,
        ),
        EnumInfo(
            value="context_only",
            label="Context Only",
            description="Type 2 context-based",
            advice_ids=["A2.34"],
            source_file=DESIGN,
        ),
        EnumInfo(
            value="query_context",
            label="Query + Context",
            description="Type 3 query + context",
            advice_ids=["A2.34"],
            source_file=DESIGN,
        ),
    ],
    "task_types": [
        EnumInfo(
            value="summarization",
            label="Summarization",
            description="Summary task with review dimensions (A1.3)",
            advice_ids=["A1.3", "A3.6"],
            source_file=FOUNDATIONS,
            few_shot="neutral",
        ),
        EnumInfo(
            value="classification",
            label="Classification",
            description="Well-understood task eligible for few-shot (A3.6)",
            advice_ids=["A3.6"],
            source_file=ADVANCED,
            few_shot="eligible",
        ),
        EnumInfo(
            value="structured_extraction",
            label="Structured Extraction",
            description="Well-understood task eligible for few-shot (A3.6)",
            advice_ids=["A3.6"],
            source_file=ADVANCED,
            few_shot="eligible",
        ),
        EnumInfo(
            value="format_conversion",
            label="Format Conversion",
            description="Well-understood task eligible for few-shot (A3.6)",
            advice_ids=["A3.6"],
            source_file=ADVANCED,
            few_shot="eligible",
        ),
        EnumInfo(
            value="domain_labeling",
            label="Domain Labeling",
            description="Well-understood task eligible for few-shot (A3.6)",
            advice_ids=["A3.6"],
            source_file=ADVANCED,
            few_shot="eligible",
        ),
        EnumInfo(
            value="question_answering",
            label="Question Answering",
            description="General knowledge question task (A3.1)",
            advice_ids=["A3.1"],
            source_file=ADVANCED,
            few_shot="neutral",
        ),
        EnumInfo(
            value="decision_analysis",
            label="Decision Analysis",
            description="Assessment task with review dimensions (A1.3)",
            advice_ids=["A1.3"],
            source_file=FOUNDATIONS,
            few_shot="neutral",
        ),
        EnumInfo(
            value="planning",
            label="Planning",
            description="Ordered plan deliverable with phases and next steps (A2.3, A2.30)",
            advice_ids=["A2.3", "A2.30"],
            source_file=DESIGN,
            few_shot="neutral",
        ),
        EnumInfo(
            value="open_generation",
            label="Open Generation",
            description="Open-ended generation, few-shot ineligible (A3.6)",
            advice_ids=["A3.6"],
            source_file=ADVANCED,
            few_shot="ineligible",
        ),
    ],
    "shot_types": [
        EnumInfo(
            value="zero_shot",
            label="Zero-shot",
            description="Zero-shot baseline (A3.1)",
            advice_ids=["A3.1"],
            source_file=ADVANCED,
        ),
        EnumInfo(
            value="one_shot",
            label="One-shot",
            description="One-shot: exactly 1 example (A3.5)",
            advice_ids=["A3.5"],
            source_file=ADVANCED,
        ),
        EnumInfo(
            value="few_shot",
            label="Few-shot",
            description="Few-shot: exactly 2 examples (A3.5)",
            advice_ids=["A3.5"],
            source_file=ADVANCED,
        ),
    ],
    "risk_levels": [
        EnumInfo(
            value="low",
            label="Low",
            description="Low risk (A3.24 example)",
            advice_ids=["A3.24", "A4.14", "A4.20"],
            source_file=PRACTICE,
        ),
        EnumInfo(
            value="medium",
            label="Medium",
            description="Medium risk (A3.24 example)",
            advice_ids=["A3.24", "A4.14", "A4.20"],
            source_file=PRACTICE,
        ),
        EnumInfo(
            value="high",
            label="High",
            description="High risk (A3.24 example)",
            advice_ids=["A3.24", "A4.14", "A4.20"],
            source_file=PRACTICE,
        ),
    ],
    "split_modes": [
        EnumInfo(
            value="auto",
            label="Auto",
            description="Auto: system/user for recurring use, monolith for one-offs (A2.35)",
            advice_ids=["A2.35"],
            source_file=DESIGN,
        ),
        EnumInfo(
            value="monolith",
            label="Monolith",
            description="Single prompt (A2.35)",
            advice_ids=["A2.35"],
            source_file=DESIGN,
        ),
        EnumInfo(
            value="system_user",
            label="System/User",
            description="System/user separation (A2.35)",
            advice_ids=["A2.35"],
            source_file=DESIGN,
        ),
    ],
    "reasoning_modes": [
        EnumInfo(
            value="auto",
            label="Auto",
            description="Auto route by information availability (A3.26)",
            advice_ids=["A3.26"],
            source_file=ADVANCED,
        ),
        EnumInfo(
            value="direct",
            label="Direct",
            description="Direct, no chain-of-thought (A3.22)",
            advice_ids=["A3.22"],
            source_file=ADVANCED,
        ),
        EnumInfo(
            value="cot",
            label="CoT",
            description="Chain-of-thought (A3.21)",
            advice_ids=["A3.21", "A3.23"],
            source_file=ADVANCED,
        ),
        EnumInfo(
            value="react",
            label="ReAct",
            description="ReAct loop (A3.25)",
            advice_ids=["A3.25"],
            source_file=ADVANCED,
        ),
    ],
}
