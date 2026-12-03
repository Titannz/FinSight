"""Measure payment-risk latency: direct engine call, API in-process and API over HTTP (SE-5).

Same setting as the numbers in docs/team-tasks.md section 1 (CPU, 50 accounts): accounts with
at least 28 days of history at the last observed day, a 500 USD payment and a caller balance
of 1,000 USD, so every call runs the full 1,000-path simulation.

- `engine_cold`: first call per account on a freshly loaded context (includes the one-off
  extraction of the account's rows from the panel, cached afterwards).
- `engine_warm`, `api_in_process`, `api_http`: repeated calls after one untimed pass over
  all accounts. `api_http` runs `python -m finsight_api` in a separate process, GPUs hidden.

Like the server, the script uses OMP_NUM_THREADS=1 unless it is set; run it with
`OMP_NUM_THREADS=<cores>` to see the effect of a full OpenMP team.
Writes artifacts/metrics/api_latency_report.json.

    python services/api/scripts/benchmark_latency.py [--accounts 50] [--repeats 3]
"""

import argparse
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

SERVICE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVICE_DIR.parents[1]
sys.path[:0] = [str(REPO_ROOT), str(SERVICE_DIR)]

REPORT = REPO_ROOT / "artifacts" / "metrics" / "api_latency_report.json"
PAYMENT_USD = 500.0
BALANCE_USD = 1000.0
REFERENCE = "docs/team-tasks.md section 1: median 8-16 ms, p95 32-45 ms per call (CPU)"

Call = Callable[[dict[str, Any]], dict[str, Any]]


def summarize(seconds: list[float]) -> dict[str, float]:
    """Count, median, p95, mean and max in milliseconds."""
    ms = sorted(s * 1000 for s in seconds)
    p95 = ms[min(len(ms) - 1, round(0.95 * (len(ms) - 1)))]
    return {"n": len(ms), "median_ms": round(statistics.median(ms), 2), "p95_ms": round(p95, 2),
            "mean_ms": round(statistics.fmean(ms), 2), "max_ms": round(ms[-1], 2)}


def measure(call: Call, bodies: list[dict[str, Any]], repeats: int, warm: bool) -> list[float]:
    """Time `call` on every body `repeats` times; with `warm`, one untimed pass first."""
    if warm:
        for body in bodies:
            call(body)
    out = []
    for _ in range(repeats):
        for body in bodies:
            start = time.perf_counter()
            result = call(body)
            out.append(time.perf_counter() - start)
            if result["status"] != "ok":
                raise SystemExit(f"status {result['status']} for {body['account_id']}")
    return out


def cpu_model() -> str:
    """CPU model name from /proc/cpuinfo (Linux), else what `platform` reports."""
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def free_port() -> int:
    """A TCP port that is free on 127.0.0.1 right now."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def http_mode(bodies: list[dict[str, Any]], repeats: int) -> tuple[list[float], float]:
    """Warm latencies against a separate server process, and its time until /healthz."""
    import httpx2

    port = free_port()
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": "",
           "PYTHONPATH": os.pathsep.join([str(REPO_ROOT), str(SERVICE_DIR)])}
    started = time.perf_counter()
    server = subprocess.Popen(
        [sys.executable, "-m", "finsight_api", "--port", str(port)], cwd=REPO_ROOT, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        with httpx2.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as http:
            while True:
                if server.poll() is not None:
                    raise SystemExit("API server exited during startup")
                try:
                    if http.get("/healthz").status_code == 200:
                        break
                except httpx2.TransportError:
                    pass
                if time.perf_counter() - started > 60:
                    raise SystemExit("API server not ready after 60 s")
                time.sleep(0.05)
            ready = time.perf_counter() - started

            def post(body: dict[str, Any]) -> dict[str, Any]:
                return http.post("/v1/payment-risk", json=body).raise_for_status().json()

            return measure(post, bodies, repeats, warm=True), ready
    finally:
        server.terminate()
        server.wait(timeout=30)


def main() -> None:
    """Measure every mode and write the report."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--accounts", type=int, default=50)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
    os.environ.setdefault("OMP_NUM_THREADS", "1")  # same default as `python -m finsight_api`

    start = time.perf_counter()
    from predictive_ai.forecasting.cashflow import assess_payment_risk, load_risk_context

    import_s = time.perf_counter() - start
    start = time.perf_counter()
    ctx = load_risk_context()
    load_s = time.perf_counter() - start

    import numpy as np
    import xgboost as xgb
    from fastapi.testclient import TestClient

    from finsight_api.app import create_app
    from finsight_api.engine import PredictiveAiEngine

    as_of = ctx.panel["date"].max()
    first_day = ctx.panel.groupby("account_id")["date"].min()
    eligible = sorted(first_day[(as_of - first_day).dt.days + 1 >= ctx.min_history_days].index)
    picked = np.random.default_rng(42).choice(
        eligible, size=min(args.accounts, len(eligible)), replace=False)
    accounts = sorted(str(a) for a in picked)
    day = as_of.date().isoformat()
    bodies = [{"account_id": a, "as_of_date": day, "payment_amount": PAYMENT_USD,
               "current_balance": BALANCE_USD} for a in accounts]

    def direct(body: dict[str, Any]) -> dict[str, Any]:
        return assess_payment_risk(body["account_id"], day, PAYMENT_USD, BALANCE_USD,
                                   context=ctx)

    results = {"engine_cold": summarize(measure(direct, bodies, 1, warm=False))}
    results["engine_warm"] = summarize(measure(direct, bodies, args.repeats, warm=True))
    app = create_app(engine_factory=lambda: PredictiveAiEngine(ctx))
    with TestClient(app) as client:

        def in_process(body: dict[str, Any]) -> dict[str, Any]:
            return client.post("/v1/payment-risk", json=body).raise_for_status().json()

        results["api_in_process"] = summarize(measure(in_process, bodies, args.repeats, True))
    http_latencies, ready_s = http_mode(bodies, args.repeats)
    results["api_http"] = summarize(http_latencies)

    report = {
        "measured_on": time.strftime("%Y-%m-%d"),
        "setting": {"as_of_date": day, "accounts": len(accounts), "repeats": args.repeats,
                    "payment_usd": PAYMENT_USD, "current_balance_usd": BALANCE_USD,
                    "n_simulations": ctx.n_simulations, "seed": ctx.seed,
                    "cuda_visible_devices": os.environ["CUDA_VISIBLE_DEVICES"],
                    "omp_num_threads": os.environ["OMP_NUM_THREADS"]},
        "startup_s": {"import_engine": round(import_s, 2), "load_risk_context": round(load_s, 2),
                      "http_server_ready": round(ready_s, 2)},
        "latency": results,
        "reference": REFERENCE,
        "machine": {"python": platform.python_version(), "xgboost": xgb.__version__,
                    "cpu": cpu_model(), "logical_cpus": os.cpu_count()},
        "accounts": accounts,
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{'mode':<16}{'n':>5}{'median ms':>11}{'p95 ms':>9}{'max ms':>9}")
    for mode, row in results.items():
        print(f"{mode:<16}{row['n']:>5}{row['median_ms']:>11}{row['p95_ms']:>9}"
              f"{row['max_ms']:>9}")
    print(f"startup s: {report['startup_s']}")
    print(f"reference: {REFERENCE}")
    print(f"wrote {REPORT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
