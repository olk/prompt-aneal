"""Registry test: 99 unique advice ids, id set, source files exist."""

import os


def test_rules_catalogue_is_complete() -> None:
    from prompt_service.core.passes import RULES

    ids = [r.advice_id for r in RULES]
    assert len(set(ids)) == 99
    expected = (
        {f"A1.{i}" for i in range(1, 14)}
        | {f"A2.{i}" for i in range(1, 37)}
        | {f"A3.{i}" for i in range(1, 27)}
        | {f"A4.{i}" for i in range(1, 25)}
    )
    assert set(ids) == expected
    for rule in RULES:
        assert os.path.isfile(rule.source_file), rule.source_file
