"""Prompt document model and mechanical parser."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

from prompt_contracts.responses import (
    AppliedRule,
    AuthorInput,
    ChainTemplates,
    TestCase,
    Variant,
)
from prompt_service.core.detect import HEADING_RE


class SectionKey(str, Enum):
    ROLE = "role"
    CONTEXT = "context"
    INSTRUCTIONS = "instructions"
    CONSTRAINTS = "constraints"
    OUTPUT_FORMAT = "output_format"
    EXAMPLES = "examples"
    FOLLOWUP = "followup"
    INPUT = "input"


HEADINGS: dict[SectionKey, str | None] = {
    SectionKey.ROLE: "# Role Assignment",
    SectionKey.CONTEXT: "# Additional Context",
    SectionKey.INSTRUCTIONS: "# Instructions",
    SectionKey.CONSTRAINTS: "# Constraints",
    SectionKey.OUTPUT_FORMAT: "# Output Format",
    SectionKey.EXAMPLES: "# Reference Examples",
    SectionKey.FOLLOWUP: "# Follow-up",
    SectionKey.INPUT: None,
}

CANONICAL_ORDER: list[SectionKey] = [
    SectionKey.ROLE,
    SectionKey.CONTEXT,
    SectionKey.INSTRUCTIONS,
    SectionKey.CONSTRAINTS,
    SectionKey.OUTPUT_FORMAT,
    SectionKey.EXAMPLES,
    SectionKey.FOLLOWUP,
    SectionKey.INPUT,
]

_KNOWN_HEADINGS: dict[str, SectionKey] = {
    heading.lower(): key for key, heading in HEADINGS.items() if heading is not None
}


@dataclass
class Block:
    kind: Literal["text", "fenced", "slot"]
    text: str
    label: str | None = None
    fence: str = "text"
    untrusted: bool = False
    framing: str | None = None
    description: str | None = None


@dataclass
class Section:
    key: SectionKey
    heading: str | None
    blocks: list[Block] = field(default_factory=list)
    justification: str | None = None
    label: str | None = None
    #: Filled per turn by the caller's agent loop (the ReAct `# Observation`), not task material:
    #: hardening (A4.4/A4.5/A4.8) and input citations (A1.8) ignore it.
    runtime: bool = False


@dataclass
class PromptDocument:
    raw_prompt: str
    sections: dict[SectionKey, Section] = field(default_factory=dict)
    inputs: list[Section] = field(default_factory=list)
    history_block: Block | None = None
    applied: list[AppliedRule] = field(default_factory=list)
    author_inputs: list[AuthorInput] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    tests: list[TestCase] = field(default_factory=list)
    variants: list[Variant] = field(default_factory=list)
    chain_templates: ChainTemplates | None = None
    enhanced_prompt: str | None = None
    system_prompt: str | None = None
    user_template: str | None = None

    def ensure(self, key: SectionKey) -> Section:
        section = self.sections.get(key)
        if section is None:
            section = Section(key=key, heading=HEADINGS[key], blocks=[])
            self.sections[key] = section
        return section

    def add_block(
        self, key: SectionKey, block: Block, justification: str | None = None
    ) -> Section:
        section = self.ensure(key)
        section.blocks.append(block)
        if justification is not None and section.justification is None:
            section.justification = justification
        return section

    def remove_section(self, key: SectionKey) -> None:
        self.sections.pop(key, None)

    def add_input(self, label: str, block: Block) -> Section:
        if block.label is None:
            block.label = label
        section = Section(
            key=SectionKey.INPUT,
            heading=f"# {label}",
            blocks=[block],
            label=label,
        )
        self.inputs.append(section)
        return section


def parse(raw_prompt: str) -> PromptDocument:
    doc = PromptDocument(raw_prompt=raw_prompt)
    current_key: SectionKey | None = None
    current_label: str | None = None
    buffer: list[str] = []

    def flush() -> None:
        text = "\n".join(buffer).strip()
        buffer.clear()
        if not text:
            return
        if current_key is None:
            doc.add_block(SectionKey.INSTRUCTIONS, Block(kind="text", text=text))
        elif current_key is SectionKey.INPUT:
            label = current_label or "Input"
            doc.add_input(label, Block(kind="text", text=text, label=label))
        else:
            doc.add_block(current_key, Block(kind="text", text=text))

    for line in raw_prompt.splitlines():
        match = HEADING_RE.match(line)
        if match:
            flush()
            heading_text = match.group(1).strip()
            full = f"# {heading_text}"
            key = _KNOWN_HEADINGS.get(full.lower())
            if key is not None:
                current_key = key
                current_label = None
            else:
                current_key = SectionKey.INPUT
                current_label = heading_text
        else:
            buffer.append(line)
    flush()
    return doc
