"""prompt-service REST routes."""

from collections.abc import Iterator
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from prompt_contracts.catalog import CATALOG
from prompt_contracts.requests import EnhanceRequest
from prompt_contracts.responses import (
    EnhanceResponse,
    HealthResponse,
    MetaResponse,
    RuleInfo,
)
from prompt_service.core.passes import RULES
from prompt_service.core.pipeline import run_pipeline
from prompt_service.core.rules import RuleError
from prompt_service.llm.port import SemanticInference


def acquire_slot() -> Iterator[None]:
    yield


def get_inference(request: Request) -> SemanticInference:
    return cast(SemanticInference, request.app.state.inference)


async def enhance(
    request: EnhanceRequest,
    inference: Annotated[SemanticInference, Depends(get_inference)],
) -> EnhanceResponse:
    inf = await inference.infer(request)
    try:
        return await run_in_threadpool(run_pipeline, request, inf, inference.status())
    except RuleError as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "rule_failed",
                "advice_id": exc.advice_id,
                "message": str(exc),
            },
        ) from exc


async def meta() -> MetaResponse:
    return MetaResponse(
        prompt_types=CATALOG["prompt_types"],
        task_types=CATALOG["task_types"],
        shot_types=CATALOG["shot_types"],
        risk_levels=CATALOG["risk_levels"],
        split_modes=CATALOG["split_modes"],
        reasoning_modes=CATALOG["reasoning_modes"],
    )


async def rules() -> list[RuleInfo]:
    seen: set[str] = set()
    infos: list[RuleInfo] = []
    for rule in RULES:
        if rule.advice_id in seen:
            continue
        seen.add(rule.advice_id)
        infos.append(
            RuleInfo(
                advice_id=rule.advice_id,
                title=rule.title,
                stage=rule.stage,
                source_file=rule.source_file,
                source_ref=rule.source_ref,
                detect_kind=rule.detect_kind,
                summary=rule.summary,
            )
        )
    return infos


async def health(request: Request) -> HealthResponse:
    inference: SemanticInference = request.app.state.inference
    return HealthResponse(status="ok", inference=inference.status())


def build_router(max_inflight: int) -> APIRouter:
    """The /api/v1 routes; at most ``max_inflight`` /enhance requests run per worker."""
    router = APIRouter()
    router.post(
        "/enhance",
        dependencies=[Depends(acquire_slot, max_concurrency=max_inflight)],
    )(enhance)
    router.get("/meta")(meta)
    router.get("/rules")(rules)
    router.get("/health")(health)
    return router
