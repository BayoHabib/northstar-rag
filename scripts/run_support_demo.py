"""
Run the support assistant demo.

Starts the FastAPI service and a static demo UI, waits for the API to become
healthy, then ingests the sample support knowledge base through the running API.

Usage:
    python scripts/run_support_demo.py
    python scripts/run_support_demo.py --api-port 8001 --ui-port 8081
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent.parent
KB_DIR = ROOT / "examples" / "support_assistant" / "knowledge_base"
DEMO_DIR = ROOT / "demo"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the local support assistant demo.")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--ui-port", type=int, default=8080)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--skip-seed", action="store_true")
    return parser.parse_args()


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("APP_ENV", "development")
    env.setdefault("ASSISTANT_PROFILE", "support_assistant")
    env.setdefault("RETRIEVAL_BACKEND", "memory")
    env.setdefault("LLM_PROVIDER", "openai")
    env.setdefault("OPENAI_MODEL", "gpt-4o")
    env.setdefault("LLM_TEMPERATURE", "0.0")
    env.setdefault("OTEL_CONSOLE_EXPORTER", "false")
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(ROOT / "src"),
            str(ROOT / "config"),
            env.get("PYTHONPATH", ""),
        ]
    )
    return env


def _require_api_key(env: dict[str, str]) -> None:
    provider = env.get("LLM_PROVIDER", "openai")
    if provider == "openai" and not env.get("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is required for the demo. "
            "Set it in the shell, or copy examples/support_assistant/.env.demo.example to .env."
        )
    if provider == "anthropic" and not env.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic.")


def _start_api(args: argparse.Namespace, env: dict[str, str]) -> subprocess.Popen:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api.main:create_app",
            "--factory",
            "--host",
            args.host,
            "--port",
            str(args.api_port),
        ],
        cwd=ROOT,
        env=env,
    )


def _start_ui(args: argparse.Namespace) -> subprocess.Popen:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "http.server",
            str(args.ui_port),
            "--bind",
            args.host,
            "--directory",
            str(DEMO_DIR),
        ],
        cwd=ROOT,
    )


def _request_json(method: str, url: str, payload: dict | None = None) -> tuple[int, dict]:
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")

    request = Request(url, data=data, method=method, headers=headers)
    with urlopen(request, timeout=20) as response:
        raw = response.read().decode("utf-8")
        return response.status, json.loads(raw) if raw else {}


def _wait_for_api(base_url: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            status, _ = _request_json("GET", f"{base_url}/health")
            if status == 200:
                return
        except (HTTPError, URLError, TimeoutError):
            time.sleep(1)
    raise RuntimeError(f"API did not become healthy: {base_url}")


def _seed_api(base_url: str) -> None:
    for path in sorted(KB_DIR.glob("*.md")):
        payload = {
            "content": path.read_text(encoding="utf-8"),
            "source_uri": f"demo://support/{path.stem}",
            "metadata": {"demo": "support_assistant", "file": path.name},
        }
        try:
            status, body = _request_json("POST", f"{base_url}/ingestion/documents", payload)
            print(f"seeded {path.name}: {status} chunks={body.get('chunk_count')}")
        except HTTPError as exc:
            if exc.code == 409:
                print(f"already seeded {path.name}")
                continue
            raise


def _stop(processes: list[subprocess.Popen]) -> None:
    for process in processes:
        if process.poll() is None:
            process.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGTERM)
    for process in processes:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def main() -> int:
    args = parse_args()
    env = _env()
    _require_api_key(env)

    base_url = f"http://{args.host}:{args.api_port}"
    ui_url = f"http://{args.host}:{args.ui_port}/support_assistant.html"
    processes: list[subprocess.Popen] = []

    try:
        processes.append(_start_api(args, env))
        processes.append(_start_ui(args))
        _wait_for_api(base_url)
        if not args.skip_seed:
            _seed_api(base_url)

        print("")
        print("Support assistant demo is running.")
        print(f"API:  {base_url}")
        print(f"Docs: {base_url}/docs")
        print(f"UI:   {ui_url}")
        print("")
        print("Press Ctrl+C to stop.")
        while all(process.poll() is None for process in processes):
            time.sleep(1)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        _stop(processes)


if __name__ == "__main__":
    raise SystemExit(main())
