"""Facts unit tests: pick() source resolution."""

from prompt_service.core.facts import pick


def test_pick_prefers_request_llm_default_none() -> None:
    assert pick("a", "b", "c") == ("a", "request")
    assert pick(None, "b", "c") == ("b", "llm")
    assert pick(None, None, "c") == ("c", "default")
    assert pick(None, None) == (None, "none")
