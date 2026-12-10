"""web-service click entry point."""

import os
from pathlib import Path

import click


def run(host: str, port: int, prompt_service_url: str, request_timeout: int) -> None:
    os.environ["PROMPT_SERVICE_URL"] = prompt_service_url
    os.environ["WEB_SERVICE_REQUEST_TIMEOUT"] = str(request_timeout)
    import streamlit as st

    script = str(Path(__file__).with_name("app.py"))
    st.App(script).run(
        config={"server.port": port, "server.address": host, "server.headless": True}
    )


@click.command()
@click.option(
    "--host",
    default="0.0.0.0",
    envvar="WEB_SERVICE_HOST",
    show_default=True,
    help="Bind address of the Streamlit server",
)
@click.option(
    "--port",
    default=8501,
    type=int,
    envvar="WEB_SERVICE_PORT",
    show_default=True,
    help="Port of the Streamlit server",
)
@click.option(
    "--prompt-service-url",
    default="http://localhost:8000",
    envvar="PROMPT_SERVICE_URL",
    show_default=True,
    help="Base URL of the prompt-service REST API",
)
@click.option(
    "--request-timeout",
    default=300,
    type=int,
    envvar="WEB_SERVICE_REQUEST_TIMEOUT",
    show_default=True,
    help="HTTP timeout of one enhance call",
)
def main(host: str, port: int, prompt_service_url: str, request_timeout: int) -> None:
    run(host, port, prompt_service_url, request_timeout)
