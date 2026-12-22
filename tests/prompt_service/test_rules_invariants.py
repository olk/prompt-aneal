"""Rule-engine invariants: stage order, producer→consumer edges, applies() purity.

The pipeline is a single-pass sequential evaluator (pipeline.run_pipeline):
each rule fires at most once, in RULES order. Correctness therefore rests on
two static contracts:

1. Order: a rule that writes ``ctx.facts.<field>`` must precede every rule
   whose ``applies()``/``apply()`` reads that field. Cross-stage edges ride
   on STAGES grouping; intra-stage edges are pinned explicitly in _EDGES.
2. Purity: ``applies()`` is a predicate — it must not mutate the Context
   (facts/doc/req/inf) and must return a real bool.

_ENFORCEMENT: the AST check is the tripwire (fails on direct writes inside
``applies``); the runtime check is ground truth (catches mutation via
helpers/aliases that the AST walk cannot see). When adding a rule that
writes a Facts field read downstream, extend _EDGES with the new pair.
"""

import ast
import copy
import inspect
import json
from pathlib import Path
from typing import Any

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.document import parse
from prompt_service.core.passes import RULES
from prompt_service.core.passes.classify import build_facts
from prompt_service.core.rules import STAGES, Context
from prompt_service.llm.port import InferenceResult

_RuleKey = tuple[str, str]  # (stage, advice_id); A2.34 exists twice by design.


def _positions() -> dict[_RuleKey, int]:
    return {(r.stage, r.advice_id): i for i, r in enumerate(RULES)}


def test_rules_follow_stage_order() -> None:
    assert {r.stage for r in RULES} == set(STAGES)
    order = [STAGES.index(r.stage) for r in RULES]
    assert order == sorted(order), "RULES must stay grouped in STAGES order"


def test_a234_split_identity() -> None:
    keys = [(r.stage, r.advice_id) for r in RULES]
    assert keys.count(("classify", "A2.34")) == 1
    assert keys.count(("type_split", "A2.34")) == 1


# (producer, consumer, Facts field flowing between them). Derived from an AST
# pass over ctx.facts reads in applies()/apply() vs writes in apply().
_EDGES: tuple[tuple[_RuleKey, _RuleKey, str], ...] = (
    # Reliability sampling chain: route → gate → technique → n/temperature → aggregation.
    (("reliability", "A3.26"), ("reliability", "A3.20"), "output_kind"),
    (("reliability", "A3.26"), ("reliability", "A3.13"), "output_kind"),
    (("reliability", "A3.26"), ("reliability", "A3.25"), "reasoning"),
    # The Observation opt-out downgrades react before any later reader of the mode.
    (("reliability", "A3.26"), ("reliability", "A3.21"), "reasoning_mode"),
    (("reliability", "A3.26"), ("reliability", "A3.22"), "reasoning_mode"),
    (("reliability", "A3.26"), ("reliability", "A3.25"), "reasoning_mode"),
    (("reliability", "A3.26"), ("security", "A4.7"), "reasoning_mode"),
    (("reliability", "A3.20"), ("reliability", "A3.13"), "sampling_on"),
    (("reliability", "A3.20"), ("reliability", "A3.15"), "sampling_on"),
    (("reliability", "A3.20"), ("reliability", "A3.14"), "sampling_on"),
    (("reliability", "A3.20"), ("reliability", "A3.16"), "sampling_on"),
    (("reliability", "A3.20"), ("reliability", "A3.17"), "sampling_on"),
    (("reliability", "A3.20"), ("reliability", "A3.18"), "sampling_on"),
    (("reliability", "A3.20"), ("reliability", "A3.19"), "sampling_on"),
    (("reliability", "A3.13"), ("reliability", "A3.15"), "sampling_technique"),
    (("reliability", "A3.13"), ("reliability", "A3.16"), "sampling_technique"),
    (("reliability", "A3.13"), ("reliability", "A3.17"), "sampling_technique"),
    (("reliability", "A3.13"), ("reliability", "A3.18"), "sampling_technique"),
    (("reliability", "A3.13"), ("reliability", "A3.19"), "sampling_technique"),
    # Classify: few-shot downgrade must precede every shot_type reader.
    (("classify", "A3.6"), ("classify", "A3.5"), "shot_type"),
    (("classify", "A3.6"), ("classify", "A3.1"), "shot_type"),
    (("classify", "A3.6"), ("contextual", "A3.2"), "shot_type"),
    (("classify", "A3.6"), ("pattern", "A2.23"), "shot_type"),
    # Structure: casual flag and variable appends precede their readers.
    (("structure", "A1.2"), ("structure", "A1.3"), "casual"),
    (("structure", "A2.7"), ("structure", "A2.21"), "variables"),
    (("structure", "A1.4"), ("structure", "A2.21"), "variables"),
    (("structure", "A1.12"), ("structure", "A2.21"), "variables"),
    # Cross-stage: user typing and label coverage flow into later stages.
    (("classify", "A2.34"), ("type_split", "A2.34"), "user_shape"),
    (("contextual", "A3.11"), ("management", "A4.19"), "omitted_labels"),
    (("structure", "A2.3"), ("structure", "A1.5"), "output_sections"),
    # Security: the A1.8 citation resolver may register an input variable.
    (("security", "A1.8"), ("security", "A4.12"), "variables"),
    (("security", "A1.8"), ("security", "A4.6"), "variables"),
    (("security", "A1.8"), ("security", "A4.14"), "variables"),
    (("security", "A1.8"), ("security", "A4.13"), "variables"),
)


def test_producer_runs_before_consumer() -> None:
    pos = _positions()
    for producer, consumer, field in _EDGES:
        assert pos[producer] < pos[consumer], (
            f"{producer[1]} [{producer[0]}] writes facts.{field} but runs "
            f"at #{pos[producer]}, after its consumer {consumer[1]} "
            f"[{consumer[0]}] at #{pos[consumer]}"
        )


# Trace/doc calls: no predicate may invoke these on any receiver (covers
# ctx.record/warn/need plus ctx.doc/alias-doc mutators).
_FORBIDDEN_CALLS = frozenset(
    {"record", "warn", "need", "add_block", "add_input", "ensure", "remove_section"}
)
# Collection mutators: forbidden on attribute receivers (x.items.append);
# Name receivers (local_vars.append) are allowed for predicate-local lists.
_MUTATING_METHODS = frozenset(
    {
        "append",
        "extend",
        "insert",
        "remove",
        "pop",
        "clear",
        "update",
        "add",
        "discard",
        "setdefault",
        "popitem",
    }
)


def _static_violations(source: str) -> list[str]:
    violations: list[str] = []
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            if attr in _FORBIDDEN_CALLS:
                violations.append(f"forbidden call {attr}()")
            elif attr in _MUTATING_METHODS and not isinstance(
                node.func.value, ast.Name
            ):
                violations.append(
                    f"mutating call {attr}() on {ast.unparse(node.func.value)}"
                )
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ("setattr", "delattr"):
                violations.append(f"forbidden call {node.func.id}()")
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, (ast.Attribute, ast.Subscript)):
                    violations.append(f"writes to {ast.unparse(target)}")
        elif isinstance(node, ast.Delete):
            for target in node.targets:
                if isinstance(target, (ast.Attribute, ast.Subscript)):
                    violations.append(f"deletes {ast.unparse(target)}")
    return violations


def test_applies_is_statically_pure() -> None:
    failures = []
    for rule in RULES:
        violations = _static_violations(inspect.getsource(rule.applies))
        if violations:
            failures.append(f"{rule.stage}:{rule.advice_id}: {'; '.join(violations)}")
    assert not failures, (
        "applies() must stay a pure predicate; move writes to apply():\n"
        + "\n".join(failures)
    )


# (request kwargs, inference kwargs) covering distinct applies() branches:
# minimal, casual, recurring, high-risk sampling, cot/react, history,
# few-shot downgrade, and an inference-seeded verified partition.
_FIXTURES: tuple[tuple[dict[str, Any], dict[str, Any]], ...] = (
    ({"raw_prompt": "Do it."}, {}),
    ({"raw_prompt": "summarize this"}, {}),
    ({"raw_prompt": "Do it.", "variables": [{"name": "thing"}]}, {}),
    (
        {
            "raw_prompt": "Classify it.",
            "task_type": "classification",
            "risk_level": "high",
            "sampling": True,
            "allowed_values": ["a", "b"],
            "examples": [{"input": "x", "output": "a"}],
        },
        {},
    ),
    ({"raw_prompt": "Decide it.", "reasoning_mode": "cot"}, {}),
    ({"raw_prompt": "Diagnose it.", "reasoning_mode": "react"}, {}),
    (
        {"raw_prompt": "Continue.", "history": [{"role": "user", "content": "hi"}]},
        {},
    ),
    (
        {
            "raw_prompt": "Write a story.",
            "task_type": "open_generation",
            "shot_type": "few_shot",
            "examples": [{"input": "a", "output": "b"}, {"input": "c", "output": "d"}],
        },
        {},
    ),
    (
        {"raw_prompt": "Do it."},
        {
            "instruction_text": "Do it.",
            "context_text": "",
            "input_text": "",
            "primary_task": "Do it.",
            "missing_context": ["we deploy on Fridays"],
        },
    ),
    (
        {
            "raw_prompt": "This project implements a library.\nAnalyze this project.",
            "assign_role": True,
        },
        json.loads(
            (
                Path(__file__).parent
                / "fixtures"
                / "inference_decision_inline_asm.json"
            ).read_text(encoding="utf-8")
        ),
    ),
)


def _make_ctx(req_kwargs: dict[str, Any], inf_kwargs: dict[str, Any]) -> Context:
    req = EnhanceRequest(**req_kwargs)
    inf = InferenceResult(**inf_kwargs)
    return Context(
        req=req, inf=inf, doc=parse(req.raw_prompt), facts=build_facts(req, inf)
    )


def test_applies_does_not_mutate_context() -> None:
    for rule in RULES:
        for i, (req_kwargs, inf_kwargs) in enumerate(_FIXTURES):
            ctx = _make_ctx(req_kwargs, inf_kwargs)
            facts_snapshot = copy.deepcopy(ctx.facts)
            doc_snapshot = copy.deepcopy(ctx.doc)
            req_snapshot = copy.deepcopy(ctx.req)
            inf_snapshot = copy.deepcopy(ctx.inf)
            result = rule.applies(ctx)
            key = f"{rule.stage}:{rule.advice_id} fixture#{i}"
            assert isinstance(result, bool), (
                f"{key}: applies() returned {type(result).__name__}"
            )
            assert ctx.facts == facts_snapshot, f"{key}: applies() mutated facts"
            assert ctx.doc == doc_snapshot, f"{key}: applies() mutated doc"
            assert ctx.req == req_snapshot, f"{key}: applies() mutated req"
            assert ctx.inf == inf_snapshot, f"{key}: applies() mutated inf"
