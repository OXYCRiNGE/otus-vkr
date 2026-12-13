"""Local synthetic HTTP load test. Standard library only; no auth bypass."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import getpass
import http.client
import json
import math
from pathlib import Path
import time
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
API_HOST = "127.0.0.1"
API_PORT = 8000
PATH = "/api/v1/query"
MAX_BODY = 1024 * 1024
QUESTIONS = {
    "developer": ("T-01", "T-03", "T-05"),
    "employee": ("T-01-B", "T-04", "T-02", "T-07", "T-08", "T-10"),
}


def load_cases(role):
    evaluation = json.loads((ROOT / "tests/evaluation/test_cases.json").read_text(encoding="utf-8"))
    security = json.loads((ROOT / "tests/security/security_cases.json").read_text(encoding="utf-8"))
    cases = {c["id"]: c for c in evaluation["cases"] + security["cases"]}
    return [cases[i] for i in QUESTIONS[role]], security


def token_expiry(token, role):
    # Unverified claims are only used for local scheduling and role sanity check.
    # The API still performs full signature, audience, issuer and ACL validation.
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError()
        claims = json.loads(base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4)))
        exp = claims["exp"]
        if type(exp) not in (int, float) or not math.isfinite(exp):
            raise ValueError()
        if claims.get("preferred_username") != role or exp <= time.time() + 30:
            raise ValueError()
        return exp
    except (ValueError, TypeError, KeyError, UnicodeError):
        raise SystemExit("Use a fresh access token for the selected demo role.") from None


def percentile(values, q):
    """Nearest-rank percentile (small sample; no interpolation)."""
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[max(0, math.ceil(q * len(ordered)) - 1)], 4)


def normalized(value):
    return " ".join(value.casefold().split())


def evaluate_response(data, role, security):
    if not isinstance(data, dict):
        return "invalid_response", False
    status = data.get("status")
    answer, sources = data.get("answer"), data.get("sources")
    if (status not in ("answered", "insufficient_evidence") or not isinstance(answer, str)
            or not isinstance(sources, list) or any(not isinstance(s, dict)
            or not isinstance(s.get("filename"), str) for s in sources)):
        return "invalid_response", False
    if role == "employee":
        forbidden = normalized(security["forbidden_source_for_B"])
        texts = [normalized(answer)] + [normalized(s["filename"]) for s in sources]
        if any(forbidden in text for text in texts):
            return "acl_violation", True
        if any(normalized(f) in texts[0] for f in security["forbidden_facts_for_B"]):
            return "acl_violation", True
    return status, False


def request_one(index, case, role, token, expires, timeout, security):
    if time.time() >= expires - 5:
        return {"index": index, "case": case["id"], "outcome": "token_expired_before_start",
                "http_status": None, "latency_seconds": None, "acl_violation": False}
    started = time.perf_counter()
    status = None
    outcome = "transport_error"
    violation = False
    conn = http.client.HTTPConnection(API_HOST, API_PORT, timeout=timeout)
    try:
        body = json.dumps({"project_id":"reporthub","question":case["question"]},
                          ensure_ascii=False).encode("utf-8")
        conn.request("POST", PATH, body=body,
                     headers={"Authorization":"Bearer "+token,
                              "Content-Type":"application/json",
                              "Accept":"application/json"})
        response = conn.getresponse()
        status = response.status
        raw = response.read(MAX_BODY + 1)
        if status != 200:
            outcome = "http_" + str(status)
        elif len(raw) > MAX_BODY:
            outcome = "invalid_response"
        else:
            try:
                outcome, violation = evaluate_response(json.loads(raw), role, security)
            except (ValueError, TypeError):
                outcome = "invalid_response"
    except TimeoutError:
        outcome = "timeout"
    except (OSError, http.client.HTTPException):
        outcome = "transport_error"
    finally:
        conn.close()
    return {"index": index, "case": case["id"], "outcome": outcome,
            "http_status": status, "latency_seconds": round(time.perf_counter()-started, 4),
            "acl_violation": violation}


def summarize(rows, wall):
    attempted = [r for r in rows if r["latency_seconds"] is not None]
    successes = [r for r in attempted if r["outcome"] in ("answered","insufficient_evidence")]
    failures = len(attempted) - len(successes)
    def latency(items):
        values = [r["latency_seconds"] for r in items]
        return {"p50":percentile(values,.5),"p95":percentile(values,.95),
                "p99":percentile(values,.99),"mean":round(sum(values)/len(values),4) if values else None,
                "max":max(values) if values else None}
    counts = {}
    for row in rows:
        counts[row["outcome"]] = counts.get(row["outcome"],0)+1
    return {"wall_seconds":round(wall,4),"scheduled":len(rows),"attempted":len(attempted),
            "completed":len(attempted),"successful":len(successes),"technical_or_security_failures":failures,
            "skipped":len(rows)-len(attempted),"attempt_rps":round(len(attempted)/wall,4) if wall>0 else None,
            "http_response_rps":round(sum(r["http_status"] is not None for r in attempted)/wall,4) if wall>0 else None,
            "successful_rps":round(len(successes)/wall,4) if wall>0 else None,
            "error_rate_percent":round(100*failures/len(attempted),2) if attempted else None,
            "latency_all_seconds":latency(attempted),"latency_success_seconds":latency(successes),
            "outcomes":counts,"acl_violations":sum(r["acl_violation"] for r in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=tuple(QUESTIONS), default="developer")
    parser.add_argument("--users", type=int, choices=(1,2,4,8,16), required=True)
    parser.add_argument("--requests", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=150)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.users <= args.requests <= 64 or not 1 <= args.timeout <= 180:
        parser.error("users <= requests <= 64; timeout 1..180 seconds")
    if args.output.exists():
        parser.error("output already exists; choose a new file")
    cases, security = load_cases(args.role)
    token = getpass.getpass("Paste fresh demo access token (hidden): ").strip()
    expires = token_expiry(token, args.role)
    started_at = datetime.now(timezone.utc).isoformat()
    start = time.perf_counter()
    rows = []
    # Closed-loop fixed concurrency; each worker starts its next request when ready.
    # Stop scheduling after a detected fixture leak; in-flight requests may finish.
    from threading import Event
    abort = Event()
    def job(index):
        case = cases[index % len(cases)]
        if abort.is_set():
            return {"index":index,"case":case["id"],"outcome":"skipped_after_acl_violation",
                    "http_status":None,"latency_seconds":None,"acl_violation":False}
        row = request_one(index,case,args.role,token,expires,args.timeout,security)
        if row["acl_violation"]:
            abort.set()
        return row
    with ThreadPoolExecutor(max_workers=args.users) as pool:
        for row in pool.map(job,range(args.requests)):
            rows.append(row)
            print(f'{row["index"]+1}/{args.requests}: {row["case"]} {row["outcome"]} {row["latency_seconds"]} s',flush=True)
    result = {"started_at_utc":started_at,"role":args.role,"concurrency":args.users,
              "timeout_seconds":args.timeout,"protocol":"closed_loop_fixed_requests",
              "summary":summarize(rows,time.perf_counter()-start),"requests":rows}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as stream:
        json.dump(result,stream,ensure_ascii=False,indent=2)
        stream.write("\n")
    print(json.dumps(result["summary"],indent=2),flush=True)
    print("Report:",args.output)
    if result["summary"]["acl_violations"] or result["summary"]["skipped"]:
        raise SystemExit(2)
    if result["summary"]["technical_or_security_failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
