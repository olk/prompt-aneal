"""Gateway to the prompt-service REST API (the only module knowing the contract)."""

from typing import Any

import httpx

from prompt_contracts.responses import EnhanceResponse, MetaResponse, RuleInfo


class GatewayError(Exception):
    def __init__(self, status: int | None, message: str) -> None:
        self.status = status
        super().__init__(message)


class PromptServiceGateway:
    def __init__(
        self, base_url: str, timeout: int, transport: httpx.BaseTransport | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._client = httpx.Client(
            timeout=timeout,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
            transport=transport,
        )

    def meta(self) -> MetaResponse:
        return MetaResponse.model_validate(self._call("GET", "/api/v1/meta"))

    def rules(self) -> list[RuleInfo]:
        return [RuleInfo.model_validate(item) for item in self._call("GET", "/api/v1/rules")]

    def enhance(self, payload: dict[str, Any]) -> EnhanceResponse:
        return EnhanceResponse.model_validate(self._call("POST", "/api/v1/enhance", json=payload))

    def close(self) -> None:
        self._client.close()

    def _call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, self.base_url + path, **kwargs)
        except httpx.TimeoutException:
            raise GatewayError(
                None, f"prompt-service did not answer within {self._timeout} s at {self.base_url}"
            ) from None
        except httpx.ConnectError:
            raise GatewayError(
                None, f"cannot reach prompt-service at {self.base_url} — is it running? (make docker-up)"
            ) from None
        if response.status_code == 422:
            try:
                detail = response.json().get("detail", [])
            except ValueError:
                detail = []
            items = "; ".join(
                ".".join(str(p) for p in item.get("loc", [])) + ": " + item.get("msg", "")
                for item in detail
                if isinstance(item, dict)
            )
            raise GatewayError(422, f"Invalid request: {items}")
        if response.status_code >= 400:
            raise GatewayError(
                response.status_code,
                f"prompt-service error {response.status_code}: {response.text[:300]}",
            )
        return response.json()
