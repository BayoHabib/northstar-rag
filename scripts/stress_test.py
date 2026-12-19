"""
Stress test — concurrent load against the RAG API.

Sends N parallel workers for D seconds and reports:
  - total requests / errors
  - throughput (req/s)
  - latency percentiles (P50 / P95 / P99)
  - HTTP status distribution
  - replica distribution (inferred from trace_id entropy)
  - rate-limit (429) hit rate

Usage:
    python scripts/stress_test.py [--host http://localhost:8010] \\
                                  [--key <api-key>] \\
                                  [--workers 5] \\
                                  [--duration 30] \\
                                  [--ramp 5]

Options:
    --host      Base URL of the API              (default: http://localhost:8010)
    --key       x-api-key value (defaults to API_KEY)
    --workers   Concurrent threads               (default: 5)
    --duration  Test duration in seconds         (default: 30)
    --ramp      Ramp-up time in seconds          (default: 5)
    --question  Question sent in every request   (default: "What is your return policy?")
    --profile   Assistant profile                (default: knowledge_assistant)
"""

from __future__ import annotations

import argparse
import os
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class Result:
    duration_s: float
    status: int
    trace_id: str = ""
    error: str = ""


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def _post(host: str, api_key: str, question: str, profile: str) -> Result:
    url = f"{host.rstrip('/')}/qa/answer"
    body = json.dumps({"question": question, "profile": profile}).encode()
    headers = {
        "x-api-key": api_key,
        "Content-Type": "application/json",
    }
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            elapsed = time.perf_counter() - t0
            payload = json.loads(resp.read())
            return Result(
                duration_s=elapsed,
                status=resp.status,
                trace_id=payload.get("trace_id", ""),
            )
    except urllib.error.HTTPError as exc:
        elapsed = time.perf_counter() - t0
        return Result(duration_s=elapsed, status=exc.code, error=str(exc))
    except Exception as exc:
        elapsed = time.perf_counter() - t0
        return Result(duration_s=elapsed, status=0, error=str(exc))


def _wait_ready(host: str, api_key: str, max_wait: int = 30) -> bool:
    deadline = time.time() + max_wait
    while time.time() < deadline:
        try:
            req = urllib.request.Request(
                f"{host.rstrip('/')}/health/ready",
                headers={"x-api-key": api_key},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read())
                if data.get("status") == "ready":
                    return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------

def _worker(
    host: str,
    api_key: str,
    question: str,
    profile: str,
    results: list[Result],
    stop_event: threading.Event,
    start_barrier: threading.Barrier,
    ramp_delay: float,
) -> None:
    time.sleep(ramp_delay)
    start_barrier.wait()
    while not stop_event.is_set():
        r = _post(host, api_key, question, profile)
        results.append(r)


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def _percentile(data: list[float], p: float) -> float:
    if not data:
        return 0.0
    sorted_data = sorted(data)
    idx = (p / 100) * (len(sorted_data) - 1)
    lo, hi = int(idx), min(int(idx) + 1, len(sorted_data) - 1)
    return sorted_data[lo] + (idx - lo) * (sorted_data[hi] - sorted_data[lo])


def _print_separator(char: str = "─", width: int = 62) -> None:
    print(char * width)


def _report(results: list[Result], elapsed_s: float, workers: int) -> None:
    total = len(results)
    if total == 0:
        print("No results collected.")
        return

    durations_ms = [r.duration_s * 1000 for r in results if r.status in (200, 422)]
    status_counts = Counter(r.status for r in results)
    errors = [r for r in results if r.status == 0]

    ok = status_counts.get(200, 0)
    rate_limited = status_counts.get(429, 0)
    client_err = status_counts.get(422, 0)
    server_err = sum(v for k, v in status_counts.items() if k >= 500)
    network_err = len(errors)

    throughput = total / elapsed_s if elapsed_s > 0 else 0

    print()
    _print_separator("═")
    print(f"  STRESS TEST RESULTS  ({workers} workers, {elapsed_s:.1f}s)")
    _print_separator("═")

    print(f"\n  {'Total requests':<30} {total}")
    print(f"  {'Duration':<30} {elapsed_s:.1f} s")
    print(f"  {'Throughput':<30} {throughput:.1f} req/s")

    print(f"\n  {'HTTP 200 (success)':<30} {ok}")
    print(f"  {'HTTP 422 (validation)':<30} {client_err}")
    print(f"  {'HTTP 429 (rate limited)':<30} {rate_limited}")
    if server_err:
        print(f"  {'HTTP 5xx (server error)':<30} {server_err}")
    if network_err:
        print(f"  {'Network / timeout errors':<30} {network_err}")

    if durations_ms:
        print(f"\n  {'Latency (successful calls)':<30}")
        print(f"    {'min':<26} {min(durations_ms):.0f} ms")
        print(f"    {'mean':<26} {statistics.mean(durations_ms):.0f} ms")
        print(f"    {'P50':<26} {_percentile(durations_ms, 50):.0f} ms")
        print(f"    {'P95':<26} {_percentile(durations_ms, 95):.0f} ms")
        print(f"    {'P99':<26} {_percentile(durations_ms, 99):.0f} ms")
        print(f"    {'max':<26} {max(durations_ms):.0f} ms")

    # Trace-id based replica distribution heuristic:
    # Under Nginx round-robin the trace IDs come from different in-process
    # counters, so distinct prefixes suggest spread across replicas.
    trace_ids = [r.trace_id for r in results if r.trace_id]
    if trace_ids:
        # Use first 8 chars of UUID as a rough replica fingerprint
        prefixes = Counter(tid[:8] for tid in trace_ids)
        print(f"\n  {'Unique trace-id prefixes':<30} {len(prefixes)}")
        print(f"  (higher = requests spread across more replicas)")

    if rate_limited > 0:
        rl_pct = rate_limited / total * 100
        print(f"\n  ⚠  Rate-limit hit rate: {rl_pct:.1f}%  ({rate_limited}/{total})")
        if rl_pct > 50:
            print("     Consider reducing workers or increasing rate limit.")

    error_rate = (total - ok) / total * 100 if total > 0 else 0
    print(f"\n  {'Error rate (non-200)':<30} {error_rate:.1f}%")

    _print_separator("═")

    verdict = "✓ PASS" if (ok > 0 and server_err == 0 and network_err == 0) else "✗ CHECK RESULTS"
    print(f"\n  Verdict: {verdict}")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="RAG API stress test")
    parser.add_argument("--host", default="http://localhost:8010")
    parser.add_argument("--key", default=os.getenv("API_KEY"), help="Backend API key")
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--duration", type=int, default=30)
    parser.add_argument("--ramp", type=int, default=5)
    parser.add_argument("--question", default="What is your return policy?")
    parser.add_argument("--profile", default="knowledge_assistant")
    args = parser.parse_args()
    if not args.key:
        parser.error("Set API_KEY or pass --key.")

    print(f"\nTarget  : {args.host}")
    print(f"Workers : {args.workers}  |  Duration: {args.duration}s  |  Ramp: {args.ramp}s")
    print(f"Question: {args.question[:60]}")

    print("\nWaiting for API readiness...", end=" ", flush=True)
    if not _wait_ready(args.host, args.key):
        print("NOT READY — aborting.")
        sys.exit(1)
    print("ready.")

    results: list[Result] = []
    lock = threading.Lock()
    stop_event = threading.Event()
    barrier = threading.Barrier(args.workers)

    # Each worker gets a staggered start within the ramp window
    threads = []
    for i in range(args.workers):
        ramp_delay = (args.ramp / args.workers) * i
        safe_results: list[Result] = []
        t = threading.Thread(
            target=_worker,
            args=(args.host, args.key, args.question, args.profile,
                  safe_results, stop_event, barrier, ramp_delay),
            daemon=True,
        )
        threads.append((t, safe_results))
        t.start()

    print(f"Ramping up {args.workers} workers over {args.ramp}s...")
    t_start = time.perf_counter()
    time.sleep(args.duration)
    stop_event.set()

    for t, _ in threads:
        t.join(timeout=35)

    elapsed = time.perf_counter() - t_start

    for _, worker_results in threads:
        results.extend(worker_results)

    _report(results, elapsed, args.workers)


if __name__ == "__main__":
    main()
