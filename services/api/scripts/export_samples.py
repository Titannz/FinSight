"""Write sample API responses, one per status plus a deferred payment, for the UI and AI 2.

Runs the API in-process with the real engine (default seed) and writes request/response pairs
to services/api/samples/ and frontend/src/__tests__/fixtures/. Each case must return its
expected status; otherwise nothing is written (the engine or artifacts are out of date).

    python services/api/scripts/export_samples.py           # write the files
    python services/api/scripts/export_samples.py --check   # exit 1 if a file is stale
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SERVICE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVICE_DIR.parents[1]
sys.path[:0] = [str(REPO_ROOT), str(SERVICE_DIR)]

from fastapi.testclient import TestClient  # noqa: E402

from finsight_api.app import create_app  # noqa: E402

TARGET_DIRS = (SERVICE_DIR / "samples", REPO_ROOT / "frontend" / "src" / "__tests__" / "fixtures")
DEMO_DAY = "2026-11-29"  # J-5 in docs/team-tasks.md and the last observed day
CASES: dict[str, tuple[dict[str, Any], str]] = {
    "ok": (
        {"account_id": "A00000181", "as_of_date": DEMO_DAY, "payment_amount": 500.0},
        "ok",
    ),
    # Same payment debited on D+4, as AI 1's tests/fixtures/ok_full_payment_date.json (A1-2).
    "ok_payment_date": (
        {
            "account_id": "A00000181",
            "as_of_date": DEMO_DAY,
            "payment_amount": 500.0,
            "payment_date": "2026-12-03",
        },
        "ok",
    ),
    "ok_caller_balance": (
        {
            "account_id": "A00000001",
            "as_of_date": "2026-11-22",
            "payment_amount": 300.0,
            "current_balance": 1000.0,
        },
        "ok",
    ),
    "insufficient_history": (
        {"account_id": "A00001058", "as_of_date": DEMO_DAY, "payment_amount": 500.0},
        "insufficient_history",
    ),
    "balance_unavailable": (
        {"account_id": "A00000001", "as_of_date": DEMO_DAY, "payment_amount": 500.0},
        "balance_unavailable",
    ),
    "artifact_unavailable": (
        {"account_id": "A00000181", "as_of_date": "2026-10-11", "payment_amount": 500.0},
        "artifact_unavailable",
    ),
}


def render(case: str, client: TestClient) -> str:
    """JSON text of one request/response pair; raises if the status is not the expected one."""
    request, expected_status = CASES[case]
    response = client.post("/v1/payment-risk", json=request)
    response.raise_for_status()
    body = response.json()
    if body["status"] != expected_status:
        raise SystemExit(f"{case}: expected status {expected_status}, got {body['status']}")
    pair = {"request": request, "response": body}
    return json.dumps(pair, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def main() -> None:
    """Generate every case, then write or check the files."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare instead of writing")
    args = parser.parse_args()
    with TestClient(create_app()) as client:
        texts = {case: render(case, client) for case in CASES}
    stale = []
    for directory in TARGET_DIRS:
        for case, text in texts.items():
            path = directory / f"payment_risk_{case}.json"
            if args.check:
                if not path.is_file() or path.read_text(encoding="utf-8") != text:
                    stale.append(str(path.relative_to(REPO_ROOT)))
                continue
            directory.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path.relative_to(REPO_ROOT)}")
    if stale:
        raise SystemExit("stale samples (run without --check): " + ", ".join(stale))
    if args.check:
        print(f"{len(texts) * len(TARGET_DIRS)} sample files are up to date")


if __name__ == "__main__":
    main()
