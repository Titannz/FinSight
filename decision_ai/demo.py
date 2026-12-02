"""Run a fixture-based J-5 orchestration demo from the repository root."""

import json
import sys
from dataclasses import asdict
from pathlib import Path

from .goals import UserGoals
from .orchestrator import run_decision


def main():
    """Print both J-5 decision logs using synthetic monotone fixture responses."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    fixture = json.loads((Path(__file__).resolve().parent.parent / "tests" / "fixtures" /
                          "ok.json").read_text(encoding="utf-8"))

    def assess(account_id, as_of, amount_usd, current_balance):
        # Synthetic step function, solely for demonstrating the integration.
        raw = json.loads(json.dumps(fixture))
        raw["payment"]["amount_usd"] = amount_usd
        if amount_usd < 500:
            raw["scenarios"]["with_payment"]["prob_any_eod_negative_7d"] = 0
            raw["risk_change"]["prob_any_eod_negative_7d_increase_pp"] = 0
        return raw

    print("FIXTURE: mô phỏng minh họa, không phải engine thực tế.")
    for goals in (None, UserGoals(min_buffer_usd=0, max_risk_pct=5, savings_target_usd=1000)):
        result = run_decision(assess=assess, account_id="A00000181", as_of="2026-11-29",
                              amount_usd=500, goals=goals)
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
