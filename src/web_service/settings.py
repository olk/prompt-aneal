"""web-service settings read at call time."""

import os


def prompt_service_url() -> str:
    return os.environ.get("PROMPT_SERVICE_URL", "http://localhost:8000").rstrip("/")


def request_timeout() -> int:
    # Must outlast prompt-service's 45 s LLM timeout plus queueing and rule time.
    return int(os.environ.get("WEB_SERVICE_REQUEST_TIMEOUT", "300"))
