"""Prompt-quality evaluation: rubric arithmetic, fence extraction and the sign test.

Pure functions only; the LLM calls live in scripts/prompt_eval.py.
"""

import json
import re
from collections.abc import Mapping
from math import comb
from statistics import mean
from typing import Any

ScoreCard = dict[str, float | str]

#: Rubric of judgment-test-vs-test-2.md (dimension -> weight).
RUBRIC: dict[str, float] = {
    "task_fidelity": 0.15,
    "factual_correctness": 0.25,
    "evidence_discipline": 0.15,
    "decision_quality": 0.20,
    "actionability": 0.15,
    "executability": 0.10,
}
#: A mean-total difference below this band is a tie.
TIE_BAND = 0.05
#: A valid run has at least MIN_DECISIVE win/loss pairs of 30 and this win share.
MIN_DECISIVE = 24
MIN_WIN_SHARE = 0.60
ALPHA = 0.05

ARMS = ("service", "baseline")

_QUAD_FENCE_RE = re.compile(r"````markdown\n(.*?)\n````", re.DOTALL)
_TRIPLE_FENCE_RE = re.compile(r"```markdown\n(.*?)\n```", re.DOTALL)


def extract_last_fence(text: str) -> str:
    """Content of the last ````markdown fence (llm's extract_last), else the text itself."""
    for pattern in (_QUAD_FENCE_RE, _TRIPLE_FENCE_RE):
        found: list[str] = pattern.findall(text)
        if found:
            return found[-1]
    return text.strip()


def weighted_total(scores: Mapping[str, float | str]) -> float:
    return round(sum(RUBRIC[name] * float(scores[name]) for name in RUBRIC), 4)


def pair_outcome(service_totals: list[float], baseline_totals: list[float]) -> str:
    """win, loss or tie of one raw request from the judge totals in both prompt orders."""
    diff = sum(service_totals) / len(service_totals) - sum(baseline_totals) / len(
        baseline_totals
    )
    if abs(diff) < TIE_BAND:
        return "tie"
    return "win" if diff > 0 else "loss"


def sign_test_p(wins: int, losses: int) -> float:
    """One-sided binomial P(X >= wins | n = wins + losses, p = 0.5)."""
    n = wins + losses
    total: float = sum(comb(n, k) for k in range(wins, n + 1)) / 2**n
    return total


def gate_verdict(wins: int, losses: int, ties: int) -> tuple[bool, str]:
    """The win gate: enough decisive pairs, sign-test p <= ALPHA, win share >= MIN_WIN_SHARE."""
    decisive = wins + losses
    p = sign_test_p(wins, losses)
    share = wins / decisive if decisive else 0.0
    reasons = []
    if decisive < MIN_DECISIVE:
        reasons.append(f"only {decisive} decisive pairs, need {MIN_DECISIVE}")
    if p > ALPHA:
        reasons.append(f"sign-test p={p:.4f} > {ALPHA}")
    if share < MIN_WIN_SHARE:
        reasons.append(f"win share {share:.3f} < {MIN_WIN_SHARE}")
    if reasons:
        return False, "; ".join(reasons)
    return (
        True,
        f"{wins} wins, {losses} losses, {ties} ties, p={p:.4f}, win share {share:.3f}",
    )


def judge_user(raw_request: str, first: str, second: str) -> str:
    return (
        f"<raw_request>\n{raw_request.strip()}\n</raw_request>\n\n"
        f"<prompt_1>\n{first.strip()}\n</prompt_1>\n\n"
        f"<prompt_2>\n{second.strip()}\n</prompt_2>"
    )


def parse_scores(content: str) -> dict[str, ScoreCard]:
    """The judge's JSON; raises ValueError or KeyError when a score is missing or out of range."""
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    data = json.loads(text)
    scores: dict[str, ScoreCard] = {}
    for prompt in ("prompt_1", "prompt_2"):
        card: ScoreCard = {}
        for name in RUBRIC:
            value = float(data[prompt][name])
            if not 1.0 <= value <= 5.0:
                raise ValueError(f"{prompt}.{name}={value} outside 1..5")
            card[name] = value
        card["rationale"] = str(data[prompt].get("rationale", ""))
        scores[prompt] = card
    return scores


def summarise(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Gate verdict, counts and per-dimension means over all judged pairs."""
    judged = [item for item in results if item["outcome"] != "void"]
    wins = sum(item["outcome"] == "win" for item in judged)
    losses = sum(item["outcome"] == "loss" for item in judged)
    ties = sum(item["outcome"] == "tie" for item in judged)
    passed, reason = gate_verdict(wins, losses, ties)
    dimensions: dict[str, dict[str, float]] = {arm: {} for arm in ARMS}
    for arm in ARMS:
        if judged:
            dimensions[arm] = {
                name: round(
                    mean(
                        float(card[name])
                        for item in judged
                        for card in item[f"{arm}_scores"]
                    ),
                    3,
                )
                for name in RUBRIC
            }
    if (
        judged
        and dimensions["service"]["decision_quality"]
        < dimensions["baseline"]["decision_quality"]
    ):
        passed, reason = False, reason + "; decision_quality regressed"
    return {
        "wins": wins,
        "losses": losses,
        "ties": ties,
        "voids": len(results) - len(judged),
        "passed": passed,
        "reason": reason,
        "dimensions": dimensions,
    }
