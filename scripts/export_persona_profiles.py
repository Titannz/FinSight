"""Export the 3 FinBot demo personas from the dataset, for the frontend mock and AI 2 tests.

Writes tests/fixtures/profiles/<user_id>.json (shape of GET /api/users/{user_id}) and
tests/fixtures/risk_<user_id>.json (assess_payment_risk with the profile balance as the
confirmed balance). Needs data/raw/ and the outputs of build_features.py and
train_cashflow_model.py. tests/test_persona_profiles.py checks that the files still match.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from predictive_ai.config import load_yaml_config  # noqa: E402
from predictive_ai.data.loader import load_transactions  # noqa: E402
from predictive_ai.data.profiles import SPEND_COLUMNS, build_user_profile, load_personas  # noqa: E402
from predictive_ai.forecasting.cashflow import (  # noqa: E402
    assess_payment_risk,
    load_risk_context,
)

PAYMENT_USD = 500.0


def _dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
    path.write_text(text + "\n", encoding="utf-8")


def main() -> None:
    """Build every persona profile and its risk result; fail if any is not `ok`."""
    paths = load_yaml_config("configs/project.yaml")["paths"]
    config = load_personas()
    accounts = {p["account_id"] for p in config["personas"].values()}
    tx = load_transactions(paths["primary_transactions"], list(SPEND_COLUMNS))
    tx = tx[tx["account_id"].isin(accounts)]
    ctx = load_risk_context()
    out = ROOT / "tests" / "fixtures"
    for user_id in config["personas"]:
        profile = build_user_profile(user_id, config, tx, ctx.balances)
        risk = assess_payment_risk(
            profile["account_id"], config["as_of_date"], PAYMENT_USD, profile["balance"],
            context=ctx,
        )
        if risk["status"] != "ok":
            raise SystemExit(f"{user_id}: expected status ok, got {risk['status']}")
        _dump(out / "profiles" / f"{user_id}.json", profile)
        _dump(out / f"risk_{user_id}.json", risk)
        change = risk["risk_change"]["prob_any_eod_negative_7d_increase_pp"]
        print(f"{user_id} {profile['account_id']}: balance {profile['balance']} USD, spent this "
              f"month {profile['total_spent_this_month']}, {len(profile['transactions'])} tx; "
              f"{PAYMENT_USD:.0f} USD -> +{change} pp, forecast total "
              f"{risk['forecast']['total_7d_net_cashflow_usd']}")


if __name__ == "__main__":
    main()
