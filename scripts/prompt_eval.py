"""Pairwise prompt-quality gate: the service against the pinned baseline template, judged by an LLM.

Usage:
    uv run python scripts/prompt_eval.py [--dataset eval/raw_requests.jsonl]
        [--out eval/runs/after.json] [--concurrency 4] [--judge-model MODEL] [--limit N] [--ids d01,d02]

Exit codes: 0 gate passed, 1 gate failed, 2 invalid run (no model configured, or more than
MAX_INFERENCE_FAILURES service inferences fell back to the rule-only pipeline).
"""

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.evaluation import (
    ARMS,
    extract_last_fence,
    judge_user,
    pair_outcome,
    parse_scores,
    summarise,
    weighted_total,
)
from prompt_service.llm.litellm_inference import LiteLLMInference
from prompt_service.settings import Settings

CALL_TIMEOUT = 180
MAX_INFERENCE_FAILURES = 3
ROOT = Path(__file__).resolve().parent.parent
BASELINE_SYSTEM = (ROOT / "eval/baseline/prompt-design.system.md").read_text(
    encoding="utf-8"
)
JUDGE_SYSTEM = (ROOT / "eval/judge.system.md").read_text(encoding="utf-8")


async def _score(
    item: dict[str, Any],
    service_llm: LiteLLMInference,
    baseline_llm: LiteLLMInference,
    judge_llm: LiteLLMInference,
) -> dict[str, Any]:
    raw = item["raw_prompt"]
    fields: dict[str, Any] = {
        "assign_role": True,
        "input_untrusted": False,
        **item.get("request", {}),
        "raw_prompt": raw,
    }
    request = EnhanceRequest(**fields)
    inference = await service_llm.infer(request)
    status = service_llm.status()
    result: dict[str, Any] = {
        "id": item["id"],
        "task_type": item["task_type"],
        "inference_status": status,
        "request_overrides": item.get("request", {}),
    }
    if status != "ok":
        # Rule-only fallback: the pair says nothing about the authored path.
        result["outcome"] = "void"
        return result
    response = run_pipeline(request, inference, status)
    baseline = extract_last_fence(
        await baseline_llm.complete(
            BASELINE_SYSTEM, f"<raw_request>\n{raw.strip()}\n</raw_request>"
        )
    )
    scores: dict[str, list[dict[str, Any]]] = {arm: [] for arm in ARMS}
    for service_first in (True, False):
        first, second = (
            (response.enhanced_prompt, baseline)
            if service_first
            else (baseline, response.enhanced_prompt)
        )
        service_key, baseline_key = (
            ("prompt_1", "prompt_2") if service_first else ("prompt_2", "prompt_1")
        )
        judged = parse_scores(
            await judge_llm.complete(JUDGE_SYSTEM, judge_user(raw, first, second))
        )
        scores["service"].append(judged[service_key])
        scores["baseline"].append(judged[baseline_key])
    totals = {arm: [weighted_total(card) for card in scores[arm]] for arm in ARMS}
    result.update(
        warnings=response.warnings,
        service_scores=scores["service"],
        baseline_scores=scores["baseline"],
        outcome=pair_outcome(totals["service"], totals["baseline"]),
        service_prompt=response.enhanced_prompt,
        baseline_prompt=baseline,
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dataset", default="eval/raw_requests.jsonl")
    parser.add_argument("--out", default="eval/runs/after.json")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--judge-model", default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--ids", default="")
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    if not settings.llm_model:
        print(
            "prompt_eval: PROMPT_SERVICE_LLM_MODEL is empty; configure LLM inference first",
            file=sys.stderr,
        )
        return 2
    lines = [
        line
        for line in Path(args.dataset).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    wanted = {name.strip() for name in args.ids.split(",") if name.strip()}
    items = [json.loads(line) for line in lines]
    items = [item for item in items if not wanted or item["id"] in wanted][
        : args.limit or None
    ]
    shared: dict[str, Any] = {
        "base_url": settings.llm_base_url,
        "api_key": settings.llm_api_key,
        "timeout": CALL_TIMEOUT,
        "max_concurrency": args.concurrency,
        "provider": settings.llm_provider,
        "session_id": settings.llm_session_id,
    }
    service_llm = LiteLLMInference(
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        top_p=settings.llm_top_p,
        reasoning_effort=settings.llm_reasoning_effort,
        response_format=settings.llm_response_format,
        **shared,
    )
    baseline_llm = LiteLLMInference(model=settings.llm_model, temperature=0.2, **shared)
    judge_model = args.judge_model or settings.llm_model
    judge_llm = LiteLLMInference(model=judge_model, temperature=0.0, **shared)

    async def run_all() -> list[dict[str, Any]]:
        return list(
            await asyncio.gather(
                *(_score(item, service_llm, baseline_llm, judge_llm) for item in items)
            )
        )

    results = asyncio.run(run_all())
    summary = summarise(results)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(UTC).isoformat(),
                "model": settings.llm_model,
                "judge_model": judge_model,
                "dataset": args.dataset,
                "summary": summary,
                "items": results,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    prompts = out.with_suffix(".prompts")
    prompts.mkdir(exist_ok=True)
    for item in results:
        for arm in ARMS:
            if f"{arm}_prompt" in item:
                (prompts / f"{item['id']}.{arm}.md").write_text(
                    item[f"{arm}_prompt"], encoding="utf-8"
                )
    print(json.dumps(summary, indent=2))
    if summary["voids"] > MAX_INFERENCE_FAILURES:
        print(
            f"prompt_eval: {summary['voids']} service inferences did not return; run is invalid",
            file=sys.stderr,
        )
        return 2
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
