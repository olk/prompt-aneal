"""Results tests: downloads and warnings on a canned result."""

from streamlit.testing.v1 import AppTest

from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult

_SCRIPT = """
from prompt_contracts.requests import EnhanceRequest
from prompt_service.core.pipeline import run_pipeline
from prompt_service.llm.port import InferenceResult
from web_service.results import render_results

req = EnhanceRequest(
    raw_prompt="Summarize this report.",
    task_type="summarization",
    assign_role=True,
    variables=[{"name": "report"}],
    dimensions=["Scope", "Risk"],
)
render_results(run_pipeline(req, InferenceResult()).model_dump(mode="json"))
"""

_EMPTY_SCRIPT = """
from web_service.results import render_results

render_results(None)
"""


def _canned() -> dict:
    req = EnhanceRequest(
        raw_prompt="Summarize this report.",
        task_type="summarization",
        assign_role=True,
        variables=[{"name": "report"}],
        dimensions=["Scope", "Risk"],
    )
    return run_pipeline(req, InferenceResult()).model_dump(mode="json")


def test_results_downloads_and_warnings() -> None:
    result = _canned()
    assert result["warnings"]
    app = AppTest.from_string(_SCRIPT)
    app.run()
    assert not app.exception
    assert len(app.download_button) == 3
    assert len(app.warning) == len(result["warnings"]) + 1


def test_results_empty_state() -> None:
    app = AppTest.from_string(_EMPTY_SCRIPT)
    app.run()
    assert not app.exception
    assert len(app.info) == 0
