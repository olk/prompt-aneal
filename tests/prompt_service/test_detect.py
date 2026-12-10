"""Direct unit tests for detect.py text helpers (also pins mutmut's factory-misattribution class)."""

from prompt_service.core.detect import indefinite_article, sentence_case_profession


def test_sentence_case_profession() -> None:
    assert (
        sentence_case_profession("Senior Platform Engineer")
        == "senior platform engineer"
    )
    assert sentence_case_profession("SRE") == "SRE"
    assert sentence_case_profession("C++ Engineer") == "C++ engineer"
    assert sentence_case_profession("JavaScript developer") == "JavaScript developer"
    # Mixed-case stays: kills the word[1:] -> word[2:] mutant.
    assert sentence_case_profession("ABc engineer") == "ABc engineer"


def test_indefinite_article() -> None:
    assert indefinite_article("") == "a"
    assert indefinite_article("engineering manager") == "an"
    assert indefinite_article("incident manager") == "an"
    assert indefinite_article("senior platform engineer") == "a"
    assert indefinite_article("user researcher") == "a"
    assert indefinite_article("SRE consultant") == "an"
    assert indefinite_article("UX designer") == "a"
    assert indefinite_article("xenon specialist") == "a"
    assert indefinite_article("SReporter") == "an"
    assert indefinite_article("eNg") == "an"
