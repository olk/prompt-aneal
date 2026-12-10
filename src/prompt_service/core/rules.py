"""Rule registry types: Rule, Context, RuleError, STAGES."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from prompt_contracts.requests import EnhanceRequest
from prompt_contracts.responses import AppliedRule, AuthorInput
from prompt_service.core.document import PromptDocument

if TYPE_CHECKING:
    from prompt_service.core.facts import Facts

logger = logging.getLogger(__name__)


STAGES: tuple[str, ...] = (
    "classify",
    "structure",
    "linguistic",
    "pattern",
    "type_split",
    "contextual",
    "reliability",
    "security",
    "management",
)


class RuleError(Exception):
    def __init__(self, advice_id: str, cause: BaseException) -> None:
        self.advice_id = advice_id
        self.cause = cause
        super().__init__(f"rule {advice_id} failed: {cause}")


@dataclass
class Context:
    req: EnhanceRequest
    inf: Any
    doc: PromptDocument
    facts: "Facts"

    def record(self, rule: "Rule", action: str, detail: str) -> None:
        self.doc.applied.append(
            AppliedRule(
                advice_id=rule.advice_id, stage=rule.stage, action=action, detail=detail
            )
        )
        logger.info(
            "pipeline: applied %s [%s] %s: %s",
            rule.advice_id,
            rule.stage,
            action,
            detail,
        )

    def warn(self, message: str) -> None:
        self.doc.warnings.append(message)

    def need(self, rule: "Rule", field: str, placeholder: str, reason: str) -> str:
        self.doc.author_inputs.append(
            AuthorInput(
                advice_id=rule.advice_id,
                field=field,
                placeholder=placeholder,
                reason=reason,
            )
        )
        return placeholder


@dataclass(frozen=True)
class Rule:
    advice_id: str
    title: str
    stage: str
    source_file: str
    source_ref: str
    detect_kind: str
    summary: str
    applies: Callable[[Context], bool]
    apply: Callable[[Context], None]
