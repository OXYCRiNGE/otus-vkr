"""Synthetic OTLP transport smoke, no application data or performance claims."""
import json
import secrets
import time
from urllib.request import Request, urlopen
from urllib.parse import urlencode

def request(url, payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data=data, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=5) as response:
        return json.load(response)

def poll(fn, label):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        try:
            if fn():
                print("PASS:", label, flush=True)
                return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(2)
    raise RuntimeError("Timeout: " + label)

def main():
    now = time.time_ns()
    trace_id = secrets.token_hex(16)
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": "dk-telemetry-smoke"}}]}
    scope = {"name": "dk.smoke"}
    span = {"traceId": trace_id, "spanId": secrets.token_hex(8),
            "name": "telemetry.smoke", "kind": 1,
            "startTimeUnixNano": str(now), "endTimeUnixNano": str(now + 1_000_000)}
    request("http://otel-collector:4318/v1/traces",
            {"resourceSpans": [{"resource": resource, "scopeSpans": [{"scope": scope, "spans": [span]}]}]})
    metric = {"name": "dk_observability_smoke", "gauge": {"dataPoints": [
        {"timeUnixNano": str(now), "asInt": "1"}]}}
    request("http://otel-collector:4318/v1/metrics",
            {"resourceMetrics": [{"resource": resource, "scopeMetrics": [{"scope": scope, "metrics": [metric]}]}]})
    poll(lambda: bool(request("http://jaeger:16686/api/traces/" + trace_id).get("data")), "OTLP -> Jaeger")
    query = urlencode({"query": "dk_observability_smoke"})
    poll(lambda: bool(request("http://prometheus:9090/api/v1/query?" + query)["data"]["result"]),
         "OTLP -> Collector -> Prometheus")
    print("Observability transport smoke PASSED", flush=True)

if __name__ == "__main__":
    main()
