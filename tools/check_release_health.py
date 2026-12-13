"""Read-only release/health evidence for TraceAI; no tokens or test reset."""
import argparse
from datetime import datetime, timezone
from http.client import HTTPException
import json
import math
from pathlib import Path
import re
import sys
from time import perf_counter, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

EXPECTED_CONTRACT = "0.4.2"
REVISION = re.compile(r"[0-9a-fA-F]{40,64}")
TIMING = re.compile(r"traceai_app;dur=(\d+(?:\.\d+)?)")
HEALTHY = {"status": "healthy", "api": "available", "storage": "available"}
UNHEALTHY = {"status": "unhealthy", "api": "available", "storage": "unavailable"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def origin(value):
    parsed = urlsplit(value)
    if (parsed.scheme not in ("https", "http") or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or (parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"))):
        raise ValueError("Use an HTTPS origin or loopback HTTP origin, without credentials, path or query.")
    # Access port to validate it.
    parsed.port
    return f"{parsed.scheme}://{parsed.netloc}"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def probe(base_url, timeout, opener=None):
    started = perf_counter()
    result = {"observedAt": utc_now(), "httpStatus": None, "health": None,
              "contract": None, "revision": None, "clientMs": None,
              "applicationMs": None, "error": None}
    opener = opener or build_opener(NoRedirect())
    try:
        try:
            response = opener.open(Request(base_url + "/health", headers={"Accept": "application/json"}), timeout=timeout)
        except HTTPError as exc:
            response = exc
        with response:
            result["httpStatus"] = response.code
            contract = response.headers.get("X-TraceAI-Contract", "")
            if re.fullmatch(r"\d+\.\d+\.\d+", contract):
                result["contract"] = contract
            revision = response.headers.get("X-TraceAI-Revision", "")
            if REVISION.fullmatch(revision):
                result["revision"] = revision.lower()
            timing = TIMING.fullmatch(response.headers.get("Server-Timing", ""))
            if timing:
                duration = float(timing.group(1))
                if math.isfinite(duration):
                    result["applicationMs"] = duration
            # Never retain arbitrary response bodies or headers.
            raw = response.read(4097)
            if len(raw) > 4096:
                result["error"] = "oversized_health_response"
            elif response.headers.get_content_type() != "application/json":
                result["error"] = "unexpected_content_type"
            else:
                try:
                    data = json.loads(raw)
                    if data == HEALTHY or data == UNHEALTHY:
                        result["health"] = data
                    else:
                        result["error"] = "unexpected_health_shape"
                except (ValueError, UnicodeError):
                    result["error"] = "invalid_health_json"
    except (URLError, OSError, HTTPException):
        result["error"] = "network_or_timeout"
    finally:
        result["clientMs"] = round((perf_counter() - started) * 1000, 3)
    return result


def successful(sample, contract, revision=None):
    return (sample["error"] is None and sample["httpStatus"] == 200
            and sample["health"] == HEALTHY and sample["contract"] == contract
            and (revision is None or sample["revision"] == revision.lower()))


def p95(values):
    return sorted(values)[math.ceil(0.95 * len(values)) - 1] if values else None


def collect(base_url, count, interval, timeout, contract, revision=None):
    samples = []
    for index in range(count):
        if index:
            sleep(interval)
        samples.append(probe(base_url, timeout))
    passed = sum(successful(s, contract, revision) for s in samples)
    healthy = sum(s['error'] is None and s['httpStatus'] == 200 and s['health'] == HEALTHY for s in samples)
    revisions = sorted({s["revision"] for s in samples if s["revision"] is not None})
    app_times = [s["applicationMs"] for s in samples if s["applicationMs"] is not None]
    return {
        "schemaVersion": 1, "target": base_url, "expectedContract": contract,
        "expectedRevision": revision, "finishedAt": utc_now(), "samples": samples,
        "summary": {"sampleCount": count, "passed": passed, "failed": count - passed,
                    "healthyResponsePercent": round(100 * healthy / count, 2),
                    "clientP95Ms": p95([s["clientMs"] for s in samples]),
                    "applicationP95Ms": p95(app_times),
                    "applicationTimingSamples": len(app_times),
                    "observedRevisions": revisions,
                    "releaseIdentityVerified": revision is not None and passed == count,
                    "passedAll": passed == count and len(revisions) <= 1},
        "limitations": "Health probes only; not workload, uptime SLA, write ability, capacity or cross-team evidence."
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--expected-contract", default=EXPECTED_CONTRACT)
    parser.add_argument("--expected-revision")
    parser.add_argument("--samples", type=int, default=5)
    parser.add_argument("--interval", type=float, default=1)
    parser.add_argument("--timeout", type=float, default=10)
    parser.add_argument("--report", type=Path, default=Path("reports/release-health.json"))
    args = parser.parse_args(argv)
    try:
        target = origin(args.base_url)
        if not 1 <= args.samples <= 100 or not 0 <= args.interval <= 60 or not 0 < args.timeout <= 120:
            raise ValueError("Samples must be 1–100, interval 0–60 s, timeout >0–120 s.")
        if args.expected_revision and not REVISION.fullmatch(args.expected_revision):
            raise ValueError("Expected revision must be a full hexadecimal commit SHA.")
    except ValueError as exc:
        parser.error(str(exc))
    report = collect(target, args.samples, args.interval, args.timeout, args.expected_contract, args.expected_revision)
    try:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except OSError:
        print("Could not write health report.", file=sys.stderr)
        return 2
    print(json.dumps(report["summary"], indent=2))
    return 0 if report["summary"]["passedAll"] else 1


if __name__ == "__main__":
    sys.exit(main())
