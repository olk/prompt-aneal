"""Pipeline logging: one INFO record per stage in STAGES order, plus a summary."""

import logging

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.core.rules import STAGES
from prompt_service.llm.port import InferenceResult


def test_pipeline_logs_each_stage_in_order(caplog):
    with caplog.at_level(logging.INFO, logger="prompt_service.core.pipeline"):
        resp = run_pipeline(
            EnhanceRequest(raw_prompt="What is this?"), InferenceResult()
        )
    messages = [
        r.getMessage()
        for r in caplog.records
        if r.name == "prompt_service.core.pipeline"
    ]
    assert len(messages) == len(STAGES) + 1
    for message, stage in zip(messages, STAGES):
        assert message == f"pipeline: processing stage '{stage}'"
    assert messages[-1] == f"pipeline: done, {len(resp.applied_rules)} rules applied"


def test_pipeline_logs_each_applied_modification(caplog):
    with caplog.at_level(logging.INFO, logger="prompt_service.core.rules"):
        resp = run_pipeline(
            EnhanceRequest(raw_prompt="What is this?"), InferenceResult()
        )
    messages = [
        r.getMessage() for r in caplog.records if r.name == "prompt_service.core.rules"
    ]
    assert messages == [
        f"pipeline: applied {a.advice_id} [{a.stage}] {a.action}: {a.detail}"
        for a in resp.applied_rules
    ]
    assert messages
