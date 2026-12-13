"""Shared HTTP transport for configured local inference endpoints."""
from app.telemetry import model_call
import math
from urllib.parse import urlsplit

import httpx


class ModelError(Exception):
    def __init__(self, message="Model operation failed", *, code="unspecified", details=None):
        super().__init__(message)
        self.code = code
        # Only internally constructed scalar diagnostic metadata, never response bodies.
        self.details = dict(details or {})


class ModelUnavailable(ModelError):
    pass


class ModelResponseError(ModelError):
    pass


class ModelConfigurationError(ModelError):
    pass


class ModelTransport:
    def __init__(self, base_url, model, timeout=240, transport=None, *, api_key=None,
                 allow_remote=False, rerank_path="/rerank", telemetry_role="unknown"):
        try:
            url = urlsplit(base_url or "")
            port = url.port
            if (not isinstance(model, str) or not model.strip()
                or url.scheme not in ("http", "https") or not url.hostname
                or url.username is not None or url.password is not None
                or url.query or url.fragment or url.path.rstrip("/") not in ("", "/v1")
                or not math.isfinite(timeout) or timeout <= 0):
                raise ValueError()
        except (TypeError, ValueError):
            raise ModelConfigurationError("Invalid model endpoint configuration") from None
        local_hosts={"llm","embedding","reranker","localhost","127.0.0.1","::1"}
        if url.hostname not in local_hosts and not allow_remote:
            raise ModelConfigurationError("Remote inference requires explicit opt-in")
        if api_key and (url.scheme!="https" and url.hostname not in local_hosts):
            raise ModelConfigurationError("Remote API keys require HTTPS")
        if rerank_path not in ("/rerank","/v1/rerank"):
            raise ModelConfigurationError("Unsupported rerank route")
        self.base_url = base_url.rstrip("/")
        if self.base_url.endswith("/v1"):
            self.base_url=self.base_url[:-3]
        self._api_key=api_key
        self.rerank_path=rerank_path
        self._telemetry_role = telemetry_role
        self.model = model
        self.timeout = timeout
        self.transport = transport

    @model_call
    def request(self, method, path, payload=None):
        # Only fixed inference paths; never accept URLs supplied by model or user.
        if (method, path) not in {
            ("GET", "/v1/models"), ("POST", "/v1/chat/completions"),
            ("POST", "/v1/embeddings"), ("POST", "/rerank"), ("POST", "/v1/rerank"),
        }:
            raise ModelConfigurationError("Invalid inference operation")
        try:
            with httpx.Client(base_url=self.base_url,
                    timeout=httpx.Timeout(self.timeout, connect=5.0),
                    headers={"Authorization":"Bearer "+self._api_key} if self._api_key else {},
                    trust_env=False, follow_redirects=False,
                    transport=self.transport) as client:
                response = client.request(method, path, json=payload)
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            code = ("connect_timeout" if isinstance(exc,httpx.ConnectTimeout) else
                    "read_timeout" if isinstance(exc,httpx.ReadTimeout) else
                    "write_timeout" if isinstance(exc,httpx.WriteTimeout) else "pool_timeout")
            raise ModelUnavailable("Model request timed out",code=code) from None
        except httpx.HTTPStatusError as exc:
            raise ModelUnavailable("Model request failed",code="http_status",
                details={"status":exc.response.status_code}) from None
        except httpx.HTTPError:
            raise ModelUnavailable("Model request failed",code="transport_error") from None
        try:
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError()
            return result
        except ValueError:
            raise ModelResponseError("Invalid model response",code="invalid_response_json") from None

    def check_ready(self):
        result = self.request("GET", "/v1/models")
        try:
            rows = result["data"]
            if not isinstance(rows, list) or any(
                not isinstance(row, dict) or not isinstance(row.get("id"), str)
                for row in rows
            ):
                raise ValueError()
            return self.model in {row["id"] for row in rows}
        except (KeyError, TypeError, ValueError):
            raise ModelResponseError("Invalid model list") from None
