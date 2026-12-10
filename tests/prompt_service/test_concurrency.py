"""Concurrency test: 32 requests on one shared TestClient."""

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from prompt_service.app import create_app


def test_concurrent_requests_do_not_cross_talk() -> None:
    with TestClient(create_app()) as client:
        payloads = [
            {
                "raw_prompt": f"Summarize report number {n} for engineers",
                "task_type": "summarization",
            }
            for n in range(32)
        ]

        def _post(payload):  # type: ignore[no-untyped-def]
            resp = client.post("/api/v1/enhance", json=payload)
            assert resp.status_code == 200
            return resp.json()

        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(_post, payloads))
    assert len(results) == 32
    for n, body in enumerate(results):
        assert f"report number {n}" in body["enhanced_prompt"].lower()
