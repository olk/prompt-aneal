"""Rule registry assembled in STAGES order."""

from prompt_service.core.passes.classify import RULES as _CLASSIFY
from prompt_service.core.passes.contextual import RULES as _CONTEXTUAL
from prompt_service.core.passes.linguistic import RULES as _LINGUISTIC
from prompt_service.core.passes.management import RULES as _MANAGEMENT
from prompt_service.core.passes.pattern import RULES as _PATTERN
from prompt_service.core.passes.reliability import RULES as _RELIABILITY
from prompt_service.core.passes.security import RULES as _SECURITY
from prompt_service.core.passes.structure import RULES as _STRUCTURE
from prompt_service.core.passes.type_split import RULES as _TYPE_SPLIT

RULES = [
    *_CLASSIFY,
    *_STRUCTURE,
    *_LINGUISTIC,
    *_PATTERN,
    *_TYPE_SPLIT,
    *_CONTEXTUAL,
    *_RELIABILITY,
    *_SECURITY,
    *_MANAGEMENT,
]
