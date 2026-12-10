"""Cached gateway and metadata (no user data — safe to cache)."""

from typing import Any

import streamlit as st

from web_service.gateway import PromptServiceGateway
from web_service.settings import prompt_service_url, request_timeout


@st.cache_resource(show_spinner=False)
def get_gateway() -> PromptServiceGateway:
    return PromptServiceGateway(prompt_service_url(), request_timeout())


@st.cache_data(ttl=300, show_spinner=False)
def load_meta() -> dict[str, Any]:
    return get_gateway().meta().model_dump()
