"""Streamlit entry script (run via st.App)."""

from typing import Any

import streamlit as st

from prompt_contracts.responses import MetaResponse
from web_service.form import render_form
from web_service.gateway import GatewayError
from web_service.meta import get_gateway, load_meta
from web_service.results import render_results

st.set_page_config(page_title="Prompt Enhancer", layout="wide")


def submit(payload: dict[str, Any]) -> dict[str, Any]:
    return get_gateway().enhance(payload).model_dump()


def main() -> None:
    try:
        meta = MetaResponse.model_validate(load_meta())
    except GatewayError as exc:
        st.error(str(exc))
        st.stop()
    payload, submitted = render_form(meta)
    if submitted and payload is not None:
        try:
            with st.spinner("Enhancing prompt…"):
                st.session_state["result"] = submit(payload)
        except GatewayError as exc:
            st.session_state.pop("result", None)
            st.error(str(exc))
    result = st.session_state.get("result")
    if result is not None:
        st.divider()
        render_results(result)


main()
