"""Write real-engine `assess_payment_risk` outputs to tests/fixtures/ for AI 2 and backend.

Cases: the J-5 demo (A00000181, D = 2026-11-29, 500 USD) and the same payment deferred to
2026-12-03 (A1-2). Needs the outputs of scripts/build_features.py and
scripts/train_cashflow_model.py. tests/test_payment_risk.py checks that the files still
match the engine.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from predictive_ai.forecasting.cashflow import (  # noqa: E402
    assess_payment_risk,
    load_risk_context,
)

J5 = {"account_id": "A00000181", "as_of_date": "2026-11-29", "payment_amount": 500.0}
CASES = {
    "ok_full": J5,
    "ok_full_payment_date": {**J5, "payment_date": "2026-12-03"},
}


def main() -> None:
    """Run each case on the configured data and model and write strict JSON files."""
    ctx = load_risk_context()
    out_dir = ROOT / "tests" / "fixtures"
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, case in CASES.items():
        result = assess_payment_risk(**case, context=ctx)
        if result["status"] != "ok":
            raise SystemExit(f"{name}: expected status ok, got {result['status']}")
        path = out_dir / f"{name}.json"
        text = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False)
        path.write_text(text + "\n", encoding="utf-8")
        risk = result["risk_change"]["prob_any_eod_negative_7d_increase_pp"]
        print(f"{path.relative_to(ROOT)}: payment {result['payment']['date']}, +{risk} pp")


if __name__ == "__main__":
    main()
