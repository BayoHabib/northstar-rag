"""
KPI Dashboard — non-technical snapshot of system health.

Usage:
    python scripts/kpi_dashboard.py [--host http://localhost:8010] [--key <api-key>]

Reads /metrics once, formats results against alert thresholds, and prints a
plain-language report that can be shared with a non-technical stakeholder.
"""

from __future__ import annotations

import argparse
import os
import sys
import urllib.request
import urllib.error
import json
from datetime import datetime, timezone


# ── Alert thresholds (mirror DEPLOYMENT_READY.md) ─────────────────────────────
THRESHOLDS = {
    "latency_p95_ms":      {"warning": 800,   "critical": 2000},
    "error_rate":          {"warning": 0.05,  "critical": 0.15},
    "cost_per_request_usd":{"warning": 0.004, "critical": 0.010},
    "grounded_context_rate":{"warning": 0.70, "critical": 0.50},   # lower is worse
    "avg_sources_per_answer":{"warning": 2,   "critical": 1},      # lower is worse
}


def _status(metric: str, value: float) -> str:
    """Return GOOD / WARNING / CRITICAL label based on thresholds."""
    t = THRESHOLDS.get(metric)
    if t is None:
        return "—"

    is_lower_worse = metric in ("grounded_context_rate", "avg_sources_per_answer")
    if is_lower_worse:
        if value >= t["warning"]:
            return "✅  GOOD"
        if value >= t["critical"]:
            return "⚠️  WARNING"
        return "🔴  CRITICAL"
    else:
        if value <= t["warning"]:
            return "✅  GOOD"
        if value <= t["critical"]:
            return "⚠️  WARNING"
        return "🔴  CRITICAL"


def _bar(value: float, max_value: float, width: int = 20) -> str:
    """Simple ASCII progress bar."""
    filled = min(int(value / max_value * width), width)
    return "[" + "█" * filled + "░" * (width - filled) + "]"


def fetch_metrics(host: str, api_key: str) -> dict:
    url = f"{host.rstrip('/')}/metrics"
    req = urllib.request.Request(url, headers={"x-api-key": api_key})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code} from /metrics — check your API key and host.", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as exc:
        print(f"Cannot reach {host} — is the API running? ({exc.reason})", file=sys.stderr)
        sys.exit(1)


def print_dashboard(data: dict, host: str) -> None:
    ts = datetime.now(tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    qr = data.get("quality_rag", {})
    latency   = data.get("latency_p95_ms", 0.0)
    error_rate = data.get("error_rate", 0.0)
    cost      = data.get("cost_per_request_usd", 0.0)
    grounded  = qr.get("grounded_context_rate", 0.0)
    avg_src   = qr.get("avg_sources_per_answer", 0.0)
    req_count = data.get("request_count", 0)

    bar_latency = _bar(min(latency, 2000), 2000)
    bar_error   = _bar(min(error_rate, 0.15), 0.15)
    bar_cost    = _bar(min(cost, 0.010), 0.010)
    bar_grounded= _bar(grounded, 1.0)

    print()
    print("═" * 60)
    print("  📊  RAG System — KPI Dashboard")
    print(f"  Host : {host}")
    print(f"  Time : {ts}")
    print(f"  Window: last {req_count} requests tracked")
    print("═" * 60)
    print()

    print("  PERFORMANCE")
    print(f"  P95 Response Time  {latency:>8.1f} ms  {bar_latency}  {_status('latency_p95_ms', latency)}")
    print()

    print("  RELIABILITY")
    print(f"  Error Rate         {error_rate * 100:>7.2f} %   {bar_error}  {_status('error_rate', error_rate)}")
    print()

    print("  COST")
    print(f"  Cost / Request     ${cost:>9.6f}   {bar_cost}  {_status('cost_per_request_usd', cost)}")
    print()

    print("  RAG QUALITY")
    print(f"  Grounded Answers   {grounded * 100:>7.1f} %   {bar_grounded}  {_status('grounded_context_rate', grounded)}")
    print(f"  Avg Sources / Q    {avg_src:>8.2f}        {_status('avg_sources_per_answer', avg_src)}")
    print()

    print("─" * 60)
    print("  ALERT THRESHOLDS (reference)")
    print()
    print(f"  {'Metric':<30} {'Warning':>10} {'Critical':>10}")
    print(f"  {'─'*30} {'─'*10} {'─'*10}")
    print(f"  {'P95 Latency (ms)':<30} {'>800':>10} {'>2000':>10}")
    print(f"  {'Error Rate':<30} {'>5 %':>10} {'>15 %':>10}")
    print(f"  {'Cost / Request (USD)':<30} {'> 0.004':>10} {'> 0.010':>10}")
    print(f"  {'Grounded Context Rate':<30} {'< 70 %':>10} {'< 50 %':>10}")
    print(f"  {'Avg Sources / Answer':<30} {'< 2':>10} {'< 1':>10}")
    print("═" * 60)
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Print KPI dashboard from /metrics endpoint")
    parser.add_argument("--host", default="http://localhost:8010", help="API base URL")
    parser.add_argument("--key", default=os.getenv("API_KEY"), help="Backend API key")
    args = parser.parse_args()
    if not args.key:
        parser.error("Set API_KEY or pass --key.")

    data = fetch_metrics(args.host, args.key)
    print_dashboard(data, args.host)


if __name__ == "__main__":
    main()
