"""Regex constants and text helpers for rule detection."""

import re
from collections.abc import Callable

HEADING_RE = re.compile(r"^#{1,2} (.+?)\s*$")
PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
SINGLE_BRACE_RE = re.compile(r"(?<!\{)\{([a-zA-Z_][\w ]*)\}(?!\})")
FENCE_LINE_RE = re.compile(r"^\s*```\w*\s*$")
VAGUE_CONSTRAINT_RE = re.compile(
    r"(?i)\b(be helpful|write well|be thorough|be concise|as best you can|make it good|be comprehensive)\b"
)
QUALITATIVE_RE = re.compile(
    r"(?i)\b(be helpful|use your judgment|be responsible|avoid harmful|decline inappropriate|as helpful as possible)\b"
)
HEDGE_RE = re.compile(
    r"(?i)^(i was wondering if you could|i was wondering|could you please|could you|can you please|can you|would you mind|hey,? |hi,? |please )\s*"
)
FILLER_RE = re.compile(
    r"(?i)\b(i would really appreciate if you could|i would appreciate it if you could|i would appreciate|please kindly|if you have time|it would be great if you could|take your time|as thoroughly as possible)\b"
    r"|\b(carefully|comprehensive(ly)?|thoroughly)\b"
)
QUESTION_FORMS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)^what do you think about (?P<x>.+)\??$"), "Assess {x}."),
    (re.compile(r"(?i)^what about (?P<x>.+)\??$"), "Consider {x}."),
    (re.compile(r"(?i)^why (does|do|did|is|are) (?P<x>.+)\??$"), "Explain why {x}."),
    (re.compile(r"(?i)^how (do i|to|can i) (?P<x>.+)\??$"), "Explain how to {x}."),
    (re.compile(r"(?i)^(could you|can you) (?P<x>.+)\??$"), "{x}."),
]
MAXIMIZER_RE = re.compile(
    r"(?i)\b(always be as helpful as possible|answer all questions|friendly answers to all questions|always do .{0,40})\b"
)
PROHIBITION_RE = re.compile(
    r"(?i)\b(do not|don't|never) (share|disclose|discuss|reveal)\b"
)
EMPHASIS_RE = re.compile(
    r"(?i)\b(this is (critical|urgent|high-risk)|urgent!|critical!)\b"
)
FINE_TUNING_RE = re.compile(r"(?i)\b(fine[- ]?tun\w*|retrain\w*|custom model)\b")
RETRIEVED_SOURCE_RE = re.compile(
    r"(?i)(retriev|document|api|database|\bdb\b|search|ticket|knowledge)"
)
GENERIC_NAME_RE = re.compile(r"(?i)^(input\d*|text|thing|data|var\d*|x)$")
EVIDENCE_SCOPE_RE = re.compile(
    r"(?i)\b(use only|base .{0,40}only on|only the (facts|information) provided|do not (infer|speculate))\b"
)
COT_RE = re.compile(r"(?i)think (it )?through .{0,40}step by step|step[- ]by[- ]step")
WORD_COUNT_RE = re.compile(
    r"(?i)\b(under |below |max(imum)? |)?(\d{2,5})[- ]?(to|–|-)?\s?words\b"
)

CASUAL_RE = re.compile(
    r"(?i)^\s*(summarize|analy[sz]e|review|explain|write|look at|tell me about|what do you think|thoughts on|can you|could you|i was wondering)\b"
)
COVER_RE = re.compile(r"(?i)\b(cover|focus on|identify|assess|evaluate)\b")
TONE_RE = re.compile(
    r"(?i)\b(tone|register|plain technical language|formal|neutral|conversational)\b"
)
DECISION_RE = re.compile(
    r"(?i)\b(decide|state (the |your )?decision|recommend(ation)?)\b"
)
LABEL_LINE_RE = re.compile(r"^[A-Z][\w /]{1,40}: ")
LABEL_LINE_LOWER_RE = re.compile(r"^([a-z][\w /]{1,40}): \[")
NUMBERED_LINE_RE = re.compile(r"^\d+\. ")
EXAMPLE_LABEL_RE = re.compile(r"^(\w[\w /]{0,40}):")
XML_DELIM_RE = re.compile(r"<\w+>.*?</\w+>", re.DOTALL)


def marker(label: str) -> str:
    return " ".join(label.upper().split())


def title_snake(label: str) -> str:
    return "_".join(label.strip().lower().split())


def sentence_case_profession(profession: str) -> str:
    """Lowercase Title Case words; acronyms and mixed-case names (C++, JavaScript, SRE) stay."""
    return " ".join(
        word.lower() if word[:1].isupper() and word[1:].islower() else word
        for word in profession.split()
    )


def indefinite_article(word: str) -> str:
    """'a' or 'an' for the word: vowel sound takes 'an'.

    Acronyms take the article of their first spoken letter ('an SRE',
    'a UX designer'); 'u' words take 'a' ('a user researcher').
    """
    if not word:
        return "a"
    first, second = word[0], word[1:2]
    if first.isupper() and second.isupper():
        return "an" if first in "AEFHILMNORSX" else "a"
    return "an" if first.lower() in "aeio" else "a"


def map_sentences(text: str, keep: Callable[[str], str | None]) -> str:
    """Rewrite or drop sentences line by line; line breaks are preserved.

    ``keep`` returns the replacement sentence, or ``None`` to drop it.
    """
    lines = []
    for line in text.splitlines():
        pieces = [
            piece
            for piece in (keep(s) for s in re.split(r"(?<=[.!?])\s+", line))
            if piece
        ]
        lines.append(" ".join(pieces))
    return "\n".join(lines)


def estimate_tokens(text: str) -> int:
    return len(text) // 4


def numbered(items: list[str]) -> str:
    return "\n".join(f"{i + 1}. {item}" for i, item in enumerate(items))


def find_word_counts(text: str) -> list[int]:
    return [int(m.group(3)) for m in WORD_COUNT_RE.finditer(text)]


def has_contradiction(text: str, max_words: int | None) -> bool:
    counts = find_word_counts(text)
    if len(set(counts)) > 1:
        return True
    return (
        max_words is not None and bool(counts) and any(c != max_words for c in counts)
    )


def normalize_ws(text: str) -> str:
    return " ".join(text.split())
