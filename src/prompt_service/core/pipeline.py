"""Pipeline driver: parse, classify, run rules, render, respond."""

import logging

from prompt_contracts.requests import EnhanceRequest
from prompt_contracts.responses import EnhanceResponse
from prompt_service.core.document import Block, PromptDocument, SectionKey, parse
from prompt_service.core.facts import Facts
from prompt_service.core.rules import RuleError
from prompt_service.llm.port import InferenceResult

logger = logging.getLogger(__name__)


def run_pipeline(
    req: EnhanceRequest, inf: InferenceResult, inference_status: str = "disabled"
) -> EnhanceResponse:
    from prompt_service.core.passes import RULES
    from prompt_service.core.passes.classify import build_facts, missing_plan_components
    from prompt_service.core.passes.management import build_response
    from prompt_service.core.render import render_all
    from prompt_service.core.rules import Context

    doc = parse(req.raw_prompt)
    facts = build_facts(req, inf)
    facts.inference_status = inference_status
    if inference_status == "ok":
        facts.plan_incomplete = missing_plan_components(facts)
    if facts.partition_valid:
        _apply_partition(doc, facts)
    if (
        facts.input_label_source == "default"
        and len(doc.inputs) == 1
        and doc.inputs[0].label
    ):
        facts.input_label = doc.inputs[0].label
        facts.input_label_source = "document"
    ctx = Context(req=req, inf=inf, doc=doc, facts=facts)
    stage = ""
    for rule in RULES:
        if rule.stage != stage:
            stage = rule.stage
            logger.info("pipeline: processing stage '%s'", stage)
        try:
            fires = rule.applies(ctx)
        except Exception as exc:
            raise RuleError(rule.advice_id, exc) from exc
        if not fires:
            continue
        try:
            rule.apply(ctx)
        except RuleError:
            raise
        except Exception as exc:
            raise RuleError(rule.advice_id, exc) from exc
    render_all(doc, facts)
    logger.info("pipeline: done, %d rules applied", len(doc.applied))
    return build_response(req, doc, facts, inference_status)


def _apply_partition(doc: PromptDocument, facts: Facts) -> None:
    doc.sections.clear()
    doc.inputs.clear()
    if facts.context_text:
        doc.add_block(
            SectionKey.CONTEXT,
            Block(kind="text", text=facts.context_text.strip()),
            "verified inference partition",
        )
    if facts.instruction_text:
        doc.add_block(
            SectionKey.INSTRUCTIONS,
            Block(kind="text", text=facts.instruction_text.strip()),
            "verified inference partition",
        )
    if facts.input_text:
        label = facts.input_label
        text = facts.input_text.strip()
        heading = f"# {label}"
        if text.casefold().startswith(f"{heading}\n".casefold()):
            text = text[len(heading) :].strip()
            facts.input_text = text
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
            # Quotes delimit the pasted span in the request; they are not data.
            text = text[1:-1].strip()
            facts.input_text = text
        doc.add_input(label, Block(kind="text", text=text, label=label))
