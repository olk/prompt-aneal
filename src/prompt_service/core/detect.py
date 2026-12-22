"""Regex constants and text helpers for rule detection."""

import re
from collections.abc import Callable, Iterable
from itertools import batched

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

# What a rewrite must copy character for character.
_LITERAL_RE = re.compile(
    r"""
      ```.*?```                                             # fenced block
    | ^\#{1,6}[ ][^\n]+                                     # heading
    | \{\{[^{}]+\}\} | \{[a-zA-Z_][\w ]*\}                  # placeholder
    | \b\w+://[^\s`'"<>(),;]+                               # URL
    | @[^\s`'"<>(),;]+                                      # @reference
    | (?<![\w./-])(?:~|\.{1,2})/[^\s`'"<>(),;]+             # ~/path, ./path, ../path
    | (?<![\w./-])/?(?:[\w.-]+/)+[\w-]+\.[a-z0-9]{1,5}\b    # dir/file.ext
    | \b_*[^\W_]+(?:(?:_+|::)[^\W_]+)+                      # snake_case, scoped::name
    | \d+(?:[.,:]\d+)*                                      # number
    """,
    re.VERBOSE | re.DOTALL | re.MULTILINE,
)
_LIST_NUMBER_RE = re.compile(r"(?m)^[ \t]*\d+[.)][ \t]+|(?<=\s)\d+\)[ \t]+")
_ALNUM_RE = re.compile(r"[^\W_]+")

# Captured, so that the kept parts of a name rejoin exactly as written. "+" separates only
# between spaces: "C++ Validation" is one part.
_NAME_SEPARATOR_RE = re.compile(
    r"(?i)(\s*(?:,(?:\s*and\b)?|[&/]|\band\b|(?<=\s)\+(?=\s))\s*)"
)
_PHASE_QUALIFIER = (
    r"(?:(?:per[- ]phase|phased|staged|gradual|incremental|final|next|overall)\s+)*"
)
# One part of a section name that stands for the closing phase itself: "Per-Phase Validation",
# "Rollout Plan". "Input Validation Rules" names a subject and does not match.
_CLOSING_PHASE_RE = re.compile(
    rf"(?i){_PHASE_QUALIFIER}(?:(?P<validation>validation)|roll[- ]?out)"
    r"(?:\s+(?:plan|strategy|approach|sequence|order|activities|criteria|steps?|phases?|stages?|checks?))*"
)
#: The closing step of a plan: "Define per-phase validation and rollout, including ...". A step
#: about the rollout alone does not match: it may be what the author asked for in other words.
CLOSING_STEP_RE = re.compile(
    rf"(?i)\w+\s+(?:(?:with|the|an?)\s+)*{_PHASE_QUALIFIER}"
    r"validation\b[\w\s,&/-]{0,40}?\broll-?out\b"
)
#: The author's own text names validation or a rollout.
NAMES_VALIDATION_ROLLOUT_RE = re.compile(
    r"(?i)\bvalidat|\broll(?:s|ed|ing)?[- ]?outs?\b"
)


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


def _literals(text: str) -> set[str]:
    return {
        match.group(0).rstrip(".,:;!?")
        for match in _LITERAL_RE.finditer(_LIST_NUMBER_RE.sub("", text))
    }


def rewrite_defect(
    original: str, rewrite: str, source: str, values: Iterable[str] = ()
) -> str:
    """Why ``rewrite`` must not replace ``original``, or "" when it is faithful.

    ``source`` is everything the author wrote; a literal the rewrite adds must come from it.
    ``values`` are further texts the rewrite must copy where ``original`` has them.
    """
    if len(rewrite) * 2 < len(original):
        return "drops more than half of the text"
    kept = _literals(rewrite)
    lost = sorted(
        {
            literal
            for literal in _literals(original) - kept
            if not literal.startswith("#")
        }
        | {value for value in values if value in original and value not in rewrite}
    )
    if lost:
        return f"loses {', '.join(lost)}"
    known = source.casefold()
    added = sorted(
        literal
        for literal in kept - _literals(source)
        # A heading or placeholder changes the prompt's structure even with known words.
        if literal.startswith(("#", "{"))
        or any(part not in known for part in _ALNUM_RE.findall(literal.casefold()))
    )
    return f"adds {', '.join(added)}" if added else ""


def without_validation_rollout(names: Iterable[str]) -> dict[str, str]:
    """Each section name mapped to what is left of it without the closing validation and rollout.

    Only the two together are that closing part, in one name or spread over several. A plan with
    a rollout but no validation, or the reverse, may be about exactly that and stays as it is.
    """
    tokens = {name: _NAME_SEPARATOR_RE.split(name) for name in names}
    phases = {
        part: match
        for split in tokens.values()
        for part in split[::2]
        if (match := _CLOSING_PHASE_RE.fullmatch(part))
    }
    if len({bool(match["validation"]) for match in phases.values()}) < 2:
        return {name: name for name in tokens}
    rest: dict[str, str] = {}
    for name, split in tokens.items():
        kept: list[str] = []
        separator: list[str] = []
        for part, *following in batched(split, 2):
            if part not in phases:
                kept += [*separator, part]
                separator = following
        rest[name] = "".join(kept)
    return rest
