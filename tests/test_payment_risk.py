"""Tests for balances, XGBoost artifacts, Monte Carlo risk and `assess_payment_risk`."""
import json

import numpy as np
import pandas as pd
import pytest

from predictive_ai.config import PROJECT_ROOT
from predictive_ai.data.loader import load_reference_table
from predictive_ai.data.preprocessing import (
    TARGET_COL,
    build_daily_balances,
    preprocess_transactions,
)
from predictive_ai.features.engineering import FEATURE_COLUMNS, build_features
from predictive_ai.forecasting.cashflow import (
    BALANCE_SOURCE_CALLER,
    BALANCE_SOURCE_DATASET,
    FORECAST_METHODS,
    PAYMENT_TIMING,
    PAYMENT_TIMING_DEFERRED,
    RESIDUAL_COLUMNS,
    RISK_CONTRACT_VERSION,
    STATUS_BALANCE_UNAVAILABLE,
    RiskContext,
    assess_payment_risk,
    default_risk_context,
    load_forecaster_for_cpu,
)
from predictive_ai.models.baseline import (
    METHOD_MEAN_4W,
    STATUS_INSUFFICIENT_HISTORY,
    STATUS_OK,
    fit_baseline_forecaster,
    predict_baseline,
)
from predictive_ai.models.evaluation import brier_score, summarize_weekly_errors
from predictive_ai.models.training import (
    METADATA_FILE,
    booster_device,
    cuda_device_available,
    save_model_artifact,
    train_xgboost_model,
)
from predictive_ai.simulation.monte_carlo import (
    assign_scale_bins,
    scale_bin_edges,
    simulate_cashflow_paths,
)

FEATS = FEATURE_COLUMNS + ["horizon"]
AS_OF = pd.Timestamp("2026-03-01")  # Sunday
CPU = {"device": "cpu", "max_depth": 3, "learning_rate": 0.3, "seed": 7}


def _ts(day: pd.Timestamp, hour: int) -> str:
    return (day + pd.Timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M:%S")


def _account_rows(acct: str, start: str, days: int, initial: float,
                  unapplied_fee_day: int | None = None) -> list[dict]:
    """Salary every 14 days, daily spending; balances chained in row order."""
    rows, bal = [], initial
    for d in range(days):
        day = pd.Timestamp(start) + pd.Timedelta(days=d)
        items = [("card_payment", -15.0 - (d % 5))]
        if d % 14 == 0:
            items.append(("ach_credit", 400.0))
        if d == unapplied_fee_day:
            items.append(("fee", -25.0))
        for k, (kind, amt) in enumerate(items):
            if not (kind == "fee" and d == unapplied_fee_day):
                bal = round(bal + amt, 2)
            rows.append({"account_id": acct, "timestamp": _ts(day, 8 + k), "amount": amt,
                         "transaction_type": kind, "balance_after_transaction": bal})
    return rows


def _transactions() -> tuple[pd.DataFrame, pd.Series]:
    rows = (
        _account_rows("A", "2026-01-01", 75, 300.0)
        + _account_rows("U", "2026-01-01", 75, 300.0, unapplied_fee_day=20)
        + _account_rows("S", "2026-02-20", 24, 50.0)
    )
    tx = pd.DataFrame(rows)
    tx["currency"] = "USD"
    tx["transaction_id"] = [f"t{i}" for i in range(len(tx))]
    initial = pd.Series({"A": 300.0, "U": 300.0, "S": 50.0}, name="initial_balance")
    return tx, initial


def _context(tx: pd.DataFrame, initial: pd.Series, n_sims: int = 400) -> RiskContext:
    panel = preprocess_transactions(tx)
    balances = build_daily_balances(tx, initial)
    feats = build_features(panel, pd.date_range("2026-02-01", "2026-02-22", freq="7D"))
    model = train_xgboost_model(feats, FEATS, TARGET_COL, CPU, num_boost_round=20)
    rng = np.random.default_rng(0)
    pool = pd.DataFrame(rng.normal(0, 30, (60, 7)), columns=RESIDUAL_COLUMNS)
    pool["scale"] = np.tile([1.0, 5.0, 50.0], 20)
    pool = pd.concat([pool.assign(method=m) for m in FORECAST_METHODS], ignore_index=True)
    serving = {
        "default_method": "xgboost",
        "train_target_end": "2026-02-28",
        "residual_pool_start": "2026-02-01",
        "residual_pool_end": "2026-02-28",
        "residual_source": "synthetic test pool",
        "scale_bin_edges": {m: [2.0, 10.0] for m in FORECAST_METHODS},
    }
    return RiskContext(panel, balances, model, pool, serving, n_simulations=n_sims, seed=3)


@pytest.fixture(scope="module")
def ctx() -> RiskContext:
    tx, initial = _transactions()
    return _context(tx, initial)


# ---------------------------------------------------------------- balances


def test_balances_follow_file_order_and_flag_unapplied_fees() -> None:
    """Recorded EOD comes from row order; a fee that leaves the balance unchanged is flagged."""
    tx, initial = _transactions()
    # Day 1 of A: file order is card (-15) then salary (+400), but the salary gets the earlier
    # timestamp. Taking the timestamp-last row would give 285; the file-order close is 685.
    first_two = tx.index[tx["account_id"] == "A"][:2]
    tx.loc[first_two, "timestamp"] = ["2026-01-01T21:00:00", "2026-01-01T07:00:00"]
    bal = build_daily_balances(tx, initial)
    a = bal[bal["account_id"] == "A"]
    assert a["balance_reconciled"].all()
    assert a["recorded_eod_balance"].iloc[0] == pytest.approx(300 + 400 - 15)
    assert np.allclose(a["recorded_eod_balance"], a["ledger_eod_balance"], atol=0.01)
    u = bal[bal["account_id"] == "U"].reset_index(drop=True)
    assert u.loc[:19, "balance_reconciled"].all() and not u.loc[20:, "balance_reconciled"].any()
    gap = (u["recorded_eod_balance"] - u["ledger_eod_balance"]).loc[20:]
    assert np.allclose(gap, 25.0)
    s = bal[bal["account_id"] == "S"]
    assert s["date"].min() == pd.Timestamp("2026-02-20")  # nothing before the first row


def test_balance_days_without_rows_carry_forward_and_are_point_in_time() -> None:
    """Empty days repeat the last balance; changing later rows leaves earlier days unchanged."""
    tx, initial = _transactions()
    tx = tx[~tx["timestamp"].str.startswith("2026-01-05")]  # remove one whole day
    bal = build_daily_balances(tx, initial).set_index(["account_id", "date"])
    assert bal.loc[("A", pd.Timestamp("2026-01-05")), "recorded_eod_balance"] == pytest.approx(
        bal.loc[("A", pd.Timestamp("2026-01-04")), "recorded_eod_balance"]
    )
    future = tx.copy()
    later = future["timestamp"] >= "2026-02-10"
    future.loc[later, ["amount", "balance_after_transaction"]] = -9e5
    changed = build_daily_balances(future, initial).set_index(["account_id", "date"])
    early = bal.index.get_level_values("date") < pd.Timestamp("2026-02-10")
    pd.testing.assert_frame_equal(bal[early], changed[early])


def test_balance_inputs_are_validated() -> None:
    """Missing initial balances and non-finite values are rejected."""
    tx, initial = _transactions()
    with pytest.raises(ValueError, match="initial balance"):
        build_daily_balances(tx, initial.drop("S"))
    bad = tx.copy()
    bad.loc[0, "balance_after_transaction"] = np.nan
    with pytest.raises(ValueError, match="finite"):
        build_daily_balances(bad, initial)


def test_load_reference_table(tmp_path) -> None:
    """CSV/Parquet reference tables load with column checks."""
    path = tmp_path / "accounts.csv"
    pd.DataFrame({"account_id": ["A"], "initial_balance": [1.5]}).to_csv(path, index=False)
    assert load_reference_table(path, ["initial_balance"])["initial_balance"].tolist() == [1.5]
    with pytest.raises(ValueError, match="current_balance"):
        load_reference_table(path, ["current_balance"])
    with pytest.raises(FileNotFoundError):
        load_reference_table(tmp_path / "missing.csv")


# ---------------------------------------------------------------- XGBoost artifact


def test_model_save_reload_on_cpu_matches(tmp_path, ctx: RiskContext) -> None:
    """Reloaded CPU model predicts the same values; column order in the input is irrelevant."""
    feats = build_features(ctx.panel, [pd.Timestamp("2026-03-02")])
    before = ctx.model.predict(feats)
    path = save_model_artifact(ctx.model, tmp_path / "m")
    loaded = load_forecaster_for_cpu(path)
    assert booster_device(loaded.booster) == "cpu"
    assert loaded.feature_cols == FEATS
    assert np.array_equal(loaded.predict(feats[FEATS[::-1] + ["account_id"]]), before)
    with pytest.raises(ValueError, match="missing model features"):
        loaded.predict(feats.drop(columns="lag_7"))
    meta = json.loads((path / METADATA_FILE).read_text())
    meta["feature_cols"] = meta["feature_cols"][::-1]
    (path / METADATA_FILE).write_text(json.dumps(meta))
    with pytest.raises(ValueError, match="feature names"):
        load_forecaster_for_cpu(path)


def test_training_rejects_bad_targets_and_records_device() -> None:
    """Non-finite targets fail; metadata records the device actually used."""
    feats = build_features(_context(*_transactions(), n_sims=10).panel)
    with pytest.raises(ValueError, match="finite"):
        train_xgboost_model(feats.assign(**{TARGET_COL: np.nan}), FEATS, TARGET_COL, CPU)
    model = train_xgboost_model(feats, FEATS, TARGET_COL, CPU, num_boost_round=3)
    assert model.metadata["training_device"] == "cpu"
    assert model.metadata["n_boosted_rounds"] == 3


@pytest.mark.skipif(not cuda_device_available(), reason="no CUDA device visible to the driver")
def test_training_uses_cuda_when_available() -> None:
    """With a visible GPU the booster trains on CUDA (no silent CPU fallback)."""
    feats = build_features(_context(*_transactions(), n_sims=10).panel)
    model = train_xgboost_model(feats, FEATS, TARGET_COL, {"device": "cuda"}, num_boost_round=3)
    assert model.metadata["training_device"].startswith("cuda")
    assert not model.metadata["cuda_fallback_to_cpu"]


def test_fixed_model_forecast_ignores_data_after_as_of(ctx: RiskContext) -> None:
    """Perturbing every day after D changes neither features nor the fixed model's forecast."""
    origin = AS_OF + pd.Timedelta(days=1)
    perturbed = ctx.panel.copy()
    perturbed.loc[perturbed["date"] > AS_OF, TARGET_COL] = 1e6
    a = build_features(ctx.panel, [origin])
    b = build_features(perturbed, [origin])
    pd.testing.assert_frame_equal(a[FEATS], b[FEATS])
    assert np.array_equal(ctx.model.predict(a), ctx.model.predict(b))


# ---------------------------------------------------------------- Monte Carlo


def test_simulation_hand_computed_paths() -> None:
    """Zero residuals: paths are deterministic and match a hand calculation."""
    sim = simulate_cashflow_paths([10, -20, 5], 1.0, 15.0, 10.0, 50, 1, np.zeros((1, 3)))
    assert sim["no_payment"]["point_eod_balance"].tolist() == [25, 5, 10]
    assert sim["with_payment"]["point_eod_balance"].tolist() == [15, -5, 0]
    assert sim["no_payment"]["prob_any_eod_negative"] == 0.0
    assert sim["with_payment"]["prob_any_eod_negative"] == 1.0
    assert sim["with_payment"]["balance_after_decision"] == 5.0
    assert sim["prob_any_eod_negative_increase"] == 1.0


def test_simulation_resamples_whole_vectors_with_seed() -> None:
    """P(no payment) equals the share of draws of the only negative vector, for that seed."""
    vectors = np.array([[0.0, 0.0, 0.0], [-30.0, 0.0, 0.0]])
    sim = simulate_cashflow_paths([10, -20, 5], 1.0, 15.0, 0.0, 2000, 11, vectors)
    draws = np.random.default_rng(11).integers(0, 2, size=2000)
    assert sim["no_payment"]["prob_any_eod_negative"] == pytest.approx(draws.mean())
    again = simulate_cashflow_paths([10, -20, 5], 1.0, 15.0, 0.0, 2000, 11, vectors)
    assert again["no_payment"]["prob_any_eod_negative"] == sim["no_payment"][
        "prob_any_eod_negative"
    ]


def test_simulation_properties() -> None:
    """Zero payment = identical scenarios; risk never falls with a larger payment; p in [0,1]."""
    rng = np.random.default_rng(5)
    vectors = rng.normal(0, 80, (300, 7))
    expected = rng.normal(-10, 20, 7)
    zero = simulate_cashflow_paths(expected, 1.0, 120.0, 0.0, 1000, 9, vectors)
    assert zero["no_payment"]["prob_any_eod_negative"] == zero["with_payment"][
        "prob_any_eod_negative"
    ]
    for q, v in zero["no_payment"]["eod_balance_quantiles"].items():
        assert np.array_equal(v, zero["with_payment"]["eod_balance_quantiles"][q])
    probs = [
        simulate_cashflow_paths(expected, 1.0, 120.0, p, 1000, 9, vectors)["with_payment"][
            "prob_any_eod_negative"
        ]
        for p in (0, 25, 50, 100, 500)
    ]
    assert probs == sorted(probs) and all(0 <= p <= 1 for p in probs)
    gauss = simulate_cashflow_paths(expected, np.full(7, 30.0), 120.0, 50.0, 500, 9)
    assert gauss["sampling"] == "iid_standard_normal"
    neg = simulate_cashflow_paths(expected, 1.0, -5.0, 0.0, 10, 9, vectors)
    assert neg["opening_balance_negative"] and neg["no_payment"][
        "negative_immediately_after_decision"
    ]


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"payment_amount": -1.0}, "payment_amount"),
        ({"current_balance": np.inf}, "current_balance"),
        ({"expected_cashflow": [1.0, np.nan]}, "expected_cashflow"),
        ({"volatility": -1.0}, "volatility"),
        ({"residual_vectors": np.zeros((2, 3))}, "residual_vectors"),
    ],
)
def test_simulation_rejects_invalid_inputs(kwargs: dict, match: str) -> None:
    """Bad inputs raise ValueError instead of producing NaN probabilities."""
    args = {"expected_cashflow": [1.0, 2.0], "volatility": 1.0, "current_balance": 10.0,
            "payment_amount": 1.0}
    args.update(kwargs)
    with pytest.raises(ValueError, match=match):
        simulate_cashflow_paths(**args)


def test_scale_bins() -> None:
    """Decile edges drop duplicates; values map to strata 0..len(edges)."""
    edges = scale_bin_edges(np.r_[np.zeros(50), np.arange(1, 51)], 10)
    assert edges == sorted(set(edges)) and edges[0] == 0.0
    assert assign_scale_bins([0.0, 1e9], edges).tolist() == [1, len(edges)]


# ---------------------------------------------------------------- metrics


def test_weekly_mae_sums_before_abs_and_brier() -> None:
    """Errors +10/-10 cancel within a week (7-day MAE 0) but not per day (MAE 10)."""
    preds = pd.DataFrame({
        "account_id": ["A", "A", "B", "B"],
        "origin": pd.Timestamp("2026-01-05"),
        "actual": [10.0, -10.0, 0.0, 0.0],
        "forecast": [0.0, 0.0, 3.0, 1.0],
    })
    s = summarize_weekly_errors(preds).set_index("origin").loc["all"]
    assert s["mae_daily_usd"] == pytest.approx(6.0)
    assert s["mae_7d_total_usd"] == pytest.approx((0 + 4) / 2)
    assert s["n_account_weeks"] == 2
    assert brier_score(np.array([0.0, 1.0, 0.5]), np.array([0, 1, 1])) == pytest.approx(1 / 12)
    with pytest.raises(ValueError):
        brier_score(np.array([1.5]), np.array([1]))


# ---------------------------------------------------------------- public function


def test_assess_ok_with_dataset_balance(ctx: RiskContext) -> None:
    """Reconciled dataset balance is used; payment is applied once; strict JSON output."""
    out = assess_payment_risk("A", AS_OF, 100.0, context=ctx)
    assert out["status"] == STATUS_OK and out["reasons"] == []
    json.dumps(out, allow_nan=False)
    f = out["forecast"]
    assert len(f["daily_net_cashflow_usd"]) == 7
    assert f["total_7d_net_cashflow_usd"] == pytest.approx(sum(f["daily_net_cashflow_usd"]))
    assert out["forecast_dates"][0] == "2026-03-02" and out["forecast_dates"][-1] == "2026-03-08"
    bal = ctx.balances.set_index(["account_id", "date"]).loc[("A", AS_OF)]
    assert out["opening_balance"] == {
        "value_usd": round(bal["recorded_eod_balance"], 2),
        "source": BALANCE_SOURCE_DATASET,
        "negative": False,
    }
    no, yes = out["scenarios"]["no_payment"], out["scenarios"]["with_payment"]
    assert yes["balance_after_decision_usd"] == pytest.approx(
        no["balance_after_decision_usd"] - 100
    )
    diff = np.subtract(no["projected_eod_balance_usd"], yes["projected_eod_balance_usd"])
    assert np.allclose(diff, 100.0)
    expected = out["opening_balance"]["value_usd"] + np.cumsum(f["daily_net_cashflow_usd"])
    assert np.allclose(no["projected_eod_balance_usd"], expected, atol=0.006)
    assert 0 <= no["prob_any_eod_negative_7d"] <= yes["prob_any_eod_negative_7d"] <= 1
    assert out["risk_change"]["prob_any_eod_negative_7d_increase_pp"] == pytest.approx(
        100 * (yes["prob_any_eod_negative_7d"] - no["prob_any_eod_negative_7d"]), abs=0.01
    )
    assert out == assess_payment_risk("A", AS_OF, 100.0, context=ctx)  # same seed


def test_assess_zero_payment_and_caller_balance(ctx: RiskContext) -> None:
    """Zero payment gives identical scenarios; a caller balance overrides the dataset."""
    out = assess_payment_risk("A", AS_OF, 0.0, current_balance=-40.0, context=ctx)
    assert out["opening_balance"] == {"value_usd": -40.0, "source": BALANCE_SOURCE_CALLER,
                                      "negative": True}
    assert out["scenarios"]["no_payment"] == out["scenarios"]["with_payment"]
    assert out["scenarios"]["no_payment"]["negative_immediately_after_decision"] is True
    assert out["risk_change"]["prob_any_eod_negative_7d_increase_pp"] == 0.0


def test_assess_unreconciled_balance_still_forecasts(ctx: RiskContext) -> None:
    """Without a reliable balance: forecast returned, no balances or risk, explicit reason."""
    out = assess_payment_risk("U", AS_OF, 50.0, context=ctx)
    assert out["status"] == STATUS_BALANCE_UNAVAILABLE
    assert [r["code"] for r in out["reasons"]] == ["balance_not_reconciled"]
    assert len(out["forecast"]["daily_net_cashflow_usd"]) == 7
    assert out["scenarios"] is None and out["opening_balance"]["value_usd"] is None
    with_caller = assess_payment_risk("U", AS_OF, 50.0, current_balance=500.0, context=ctx)
    assert with_caller["status"] == STATUS_OK


@pytest.mark.parametrize(("account", "code", "days"),
                         [("S", "insufficient_history", 10), ("NEW", "no_transaction_history", 0)])
def test_assess_insufficient_history(ctx: RiskContext, account: str, code: str,
                                     days: int) -> None:
    """Short or missing history: status and reason, no forecast values, valid JSON."""
    out = assess_payment_risk(account, AS_OF, 10.0, current_balance=100.0, context=ctx)
    assert out["status"] == STATUS_INSUFFICIENT_HISTORY
    assert out["reasons"][0]["code"] == code
    assert out["forecast"]["observed_history_days"] == days
    assert "daily_net_cashflow_usd" not in out["forecast"] and out["scenarios"] is None
    json.dumps(out, allow_nan=False)


def test_assess_ignores_data_after_as_of(ctx: RiskContext) -> None:
    """Changing transactions and balances after D leaves the whole result unchanged."""
    tx, initial = _transactions()
    later = tx["timestamp"] > "2026-03-01T23:59:59"
    tx.loc[later, "amount"] = 5e4
    tx.loc[later, "balance_after_transaction"] = -5e4
    other = _context(tx, initial)
    other.model, other.residual_pool = ctx.model, ctx.residual_pool
    assert assess_payment_risk("A", AS_OF, 100.0, context=other) == assess_payment_risk(
        "A", AS_OF, 100.0, context=ctx
    )


def test_assess_baseline_method_matches_baseline(ctx: RiskContext) -> None:
    """Baseline methods reuse the existing forecaster exactly (rounded to cents)."""
    out = assess_payment_risk("A", AS_OF, 10.0, context=ctx, method=METHOD_MEAN_4W)
    origin = AS_OF + pd.Timedelta(days=1)
    daily = ctx.panel.rename(columns={TARGET_COL: "net_cashflow"})
    model = fit_baseline_forecaster(daily[daily["account_id"] == "A"], "net_cashflow",
                                    METHOD_MEAN_4W, origin)
    grid = pd.DataFrame({"account_id": "A", "date": pd.date_range(origin, periods=7)})
    assert out["forecast"]["daily_net_cashflow_usd"] == [
        round(v, 2) for v in predict_baseline(model, grid)
    ]


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"n_simulations": 0}, "n_simulations"),
        ({"payment_amount": -5.0}, "payment_amount"),
        ({"payment_amount": float("nan")}, "payment_amount"),
        ({"current_balance": float("nan")}, "current_balance"),
        ({"as_of_date": "2026-12-31"}, "after the last observed day"),
        ({"as_of_date": "2026-03-01 10:00"}, "calendar day"),
        ({"method": "prophet"}, "Unknown method"),
    ],
)
def test_assess_rejects_invalid_requests(ctx: RiskContext, kwargs: dict, match: str) -> None:
    """Invalid requests raise ValueError."""
    args = {"account_id": "A", "as_of_date": AS_OF, "payment_amount": 10.0}
    args.update(kwargs)
    with pytest.raises(ValueError, match=match):
        assess_payment_risk(**args, context=ctx)


# ---------------------------------------------------------------- real feature table


FEATURES_FILE = PROJECT_ROOT / "data" / "features" / "cashflow_features.parquet"


@pytest.mark.skipif(not FEATURES_FILE.is_file(), reason="run scripts/build_features.py first")
def test_real_split_windows_do_not_cross() -> None:
    """Every origin's 7 labels sit in one split; train < validation < holdout in time."""
    f = pd.read_parquet(FEATURES_FILE, columns=["origin", "horizon", "target_date", "split"])
    per = f.groupby("origin").agg(n=("split", "nunique"), split=("split", "first"),
                                  h=("horizon", "nunique"), end=("target_date", "max"))
    assert (per["n"] == 1).all() and (per["h"] == 7).all()
    blocks = per.reset_index().groupby("split").agg(start=("origin", "min"), end=("end", "max"))
    assert blocks.loc["train", "end"] < blocks.loc["validation", "start"]
    assert blocks.loc["validation", "end"] < blocks.loc["holdout", "start"]


def test_simulation_zero_cents_is_not_a_shortfall() -> None:
    for payment, probability in [(0, 0.0), (0.01, 1.0)]:
        sim = simulate_cashflow_paths([-0.10, -0.20], 0, 0.30, payment)
        scenario = sim["with_payment"]
        assert scenario["point_eod_balance"][-1] == -payment
        assert scenario["point_any_eod_negative"] == bool(payment)
        assert scenario["prob_any_eod_negative"] == probability


def test_historical_forecast_checks_selection_and_calibration(ctx, monkeypatch) -> None:
    monkeypatch.setitem(ctx.serving, "train_target_end", "2026-02-01")
    day = "2026-02-27"
    for method in [None, "xgboost"]:
        out = assess_payment_risk("A", day, 10, 100, context=ctx, method=method)
        assert out["status"] == "artifact_unavailable"
        assert out["forecast"] is None and out["scenarios"] is None
        assert not out["evaluation_flags"]["forecast_out_of_sample"]

    monkeypatch.setitem(ctx.serving, "default_method", METHOD_MEAN_4W)
    assert assess_payment_risk("A", day, 10, 100, context=ctx)["forecast"] is None
    explicit = assess_payment_risk("A", day, 10, 100, context=ctx, method=METHOD_MEAN_4W)
    assert explicit["status"] == "artifact_unavailable"
    assert "total_7d_net_cashflow_usd" in explicit["forecast"]
    assert explicit["scenarios"] is None and explicit["simulation"] is None
    for method in [None, "xgboost"]:
        ready = assess_payment_risk("A", "2026-02-28", 10, 100, context=ctx, method=method)
        assert ready["status"] == "ok"


def test_unknown_accounts_are_not_cached(ctx) -> None:
    for i in range(5):
        account = f"missing-{i}"
        assert ctx.account_panel(account).empty
        assert account not in ctx._by_account


def test_non_default_max_bin_applies_to_validation(ctx) -> None:
    data = build_features(ctx.panel, [AS_OF])
    model = train_xgboost_model(data, FEATS, TARGET_COL, {**CPU, "max_bin": 64},
                                eval_df=data, num_boost_round=2)
    assert np.isfinite(model.predict(data)).all()


# ---------------------------------------------------------------- payment date (A1-2)


def _same(a, b) -> bool:
    """Deep equality for simulation summaries that contain numpy arrays."""
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, np.ndarray):
        return np.array_equal(a, b)
    return a == b


def _core(scenario: dict) -> dict:
    """Scenario fields that must not depend on the payment date."""
    return {k: v for k, v in scenario.items() if "payment_time" not in k}


def test_simulation_deferred_payment_by_hand() -> None:
    """Zero residuals: the payment hits once, at the start of the chosen forecast day."""
    flows, zero = [10, -20, 5], np.zeros((1, 3))
    cases = [(0, [15, -5, 0], 5.0), (1, [25, -5, 0], 15.0), (2, [25, 5, 0], -5.0)]
    for k, with_eod, at_payment in cases:
        sim = simulate_cashflow_paths(flows, 1.0, 15.0, 10.0, 20, 1, zero, payment_day_index=k)
        no, yes = sim["no_payment"], sim["with_payment"]
        assert sim["payment_day_index"] == k
        assert no["point_eod_balance"].tolist() == [25, 5, 10]
        assert yes["point_eod_balance"].tolist() == with_eod
        assert yes["point_balance_at_payment_time"] == at_payment
        assert no["point_balance_at_payment_time"] == at_payment + 10
        assert yes["prob_negative_at_payment_time"] == float(at_payment < 0)
        assert yes["balance_after_decision"] == (5.0 if k == 0 else 15.0)
    # Paying at the start of day 3 leaves -5 right after the debit, yet day 3 ends at 0.
    assert yes["point_negative_at_payment_time"] and not yes["point_any_eod_negative"]
    assert yes["prob_any_eod_negative"] == 0.0


def test_simulation_payment_day_keeps_paths_and_later_never_raises_risk() -> None:
    """Same draws for every payment day; the debit applies once; later is never riskier."""
    rng = np.random.default_rng(4)
    vectors, flows = rng.normal(0, 60, (400, 7)), rng.normal(-15, 20, 7)
    args = (flows, 1.0, 90.0, 120.0, 1000, 9, vectors)
    runs = [simulate_cashflow_paths(*args, payment_day_index=k) for k in range(7)]
    assert _same(simulate_cashflow_paths(*args), runs[0])  # default = right after D
    for k, run in enumerate(runs):
        no, yes = run["no_payment"], run["with_payment"]
        assert _same(_core(no), _core(runs[0]["no_payment"]))
        diff = no["point_eod_balance"] - yes["point_eod_balance"]
        assert np.allclose(diff, [0.0] * k + [120.0] * (7 - k), atol=1e-9)
        for q, values in yes["eod_balance_quantiles"].items():
            assert np.array_equal(values[:k], no["eod_balance_quantiles"][q][:k])
    probs = [run["with_payment"]["prob_any_eod_negative"] for run in runs]
    assert probs == sorted(probs, reverse=True)
    assert min(probs) >= runs[0]["no_payment"]["prob_any_eod_negative"]


@pytest.mark.parametrize("index", [-1, 7, 1.5, True])
def test_simulation_rejects_bad_payment_day(index) -> None:
    """Payment day must be an integer index inside the horizon."""
    with pytest.raises(ValueError, match="payment_day_index"):
        simulate_cashflow_paths(np.zeros(7), 1.0, 10.0, 1.0, payment_day_index=index)


def test_assess_payment_date_defers_debit_once(ctx: RiskContext) -> None:
    """Default equals D+1; a later date debits once from that day; output stays strict JSON."""
    default = assess_payment_risk("A", AS_OF, 100.0, context=ctx)
    explicit = assess_payment_risk("A", AS_OF, 100.0, context=ctx, payment_date="2026-03-02")
    assert default == explicit
    assert default["payment"]["timing"] == PAYMENT_TIMING
    no0 = default["scenarios"]["no_payment"]
    probs = []
    for k, day in enumerate(pd.date_range("2026-03-02", periods=7)):
        out = assess_payment_risk("A", AS_OF, 100.0, context=ctx, payment_date=day)
        json.dumps(out, allow_nan=False)
        no, yes = out["scenarios"]["no_payment"], out["scenarios"]["with_payment"]
        assert out["payment"]["date"] == day.date().isoformat()
        assert out["payment"]["days_observed_from_payment_date"] == 7 - k
        assert out["payment"]["timing"] == (PAYMENT_TIMING if k == 0 else PAYMENT_TIMING_DEFERRED)
        assert _core(no) == _core(no0)
        diff = np.subtract(no["projected_eod_balance_usd"], yes["projected_eod_balance_usd"])
        assert np.allclose(diff, [0.0] * k + [100.0] * (7 - k), atol=0.006)
        assert yes["balance_at_payment_time_usd"] == pytest.approx(
            no["balance_at_payment_time_usd"] - 100, abs=0.006
        )
        expected_after = no["balance_after_decision_usd"] - (100 if k == 0 else 0)
        assert yes["balance_after_decision_usd"] == pytest.approx(expected_after, abs=0.006)
        assert 0 <= yes["prob_negative_at_payment_time"] <= 1
        probs.append(yes["prob_any_eod_negative_7d"])
    assert probs == sorted(probs, reverse=True)


@pytest.mark.parametrize("day", ["2026-03-01", "2026-03-09", "2026-03-03 10:00", "not a date"])
def test_assess_rejects_payment_date_outside_horizon(ctx: RiskContext, day: str) -> None:
    """Payment date must be a calendar day in D+1..D+7."""
    with pytest.raises(ValueError):
        assess_payment_risk("A", AS_OF, 10.0, context=ctx, payment_date=day)


# ---------------------------------------------------------------- real-engine fixtures

FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
REAL_FIXTURES = ["ok_full", "ok_full_payment_date"]
MODEL_META = PROJECT_ROOT / "artifacts" / "models" / "cashflow_forecaster" / METADATA_FILE


def _strict_json(name: str) -> dict:
    def reject(value: str) -> None:
        raise ValueError(f"non-standard JSON constant {value}")

    text = (FIXTURES_DIR / f"{name}.json").read_text(encoding="utf-8")
    return json.loads(text, parse_constant=reject)


@pytest.mark.parametrize("name", REAL_FIXTURES)
def test_real_fixtures_are_strict_contract_json(name: str) -> None:
    """Committed fixtures parse without NaN/Infinity and follow the current contract."""
    raw = _strict_json(name)
    assert raw["contract_version"] == RISK_CONTRACT_VERSION and raw["status"] == STATUS_OK
    assert len(raw["forecast"]["daily_net_cashflow_usd"]) == 7
    assert raw["payment"]["date"] in raw["forecast_dates"]
    for scenario in raw["scenarios"].values():
        assert len(scenario["projected_eod_balance_usd"]) == 7
        assert len(scenario["eod_balance_p05_usd"]) == 7


@pytest.mark.skipif(not MODEL_META.is_file(), reason="run scripts/train_cashflow_model.py first")
@pytest.mark.parametrize("name", REAL_FIXTURES)
def test_real_fixtures_match_engine(name: str) -> None:
    """Fixtures are exactly what the engine returns on the local data and model."""
    raw = _strict_json(name)
    opening = raw["opening_balance"]
    balance = opening["value_usd"] if opening["source"] == BALANCE_SOURCE_CALLER else None
    out = assess_payment_risk(
        raw["account_id"], raw["as_of_date"], raw["payment"]["amount_usd"], balance,
        context=default_risk_context(), payment_date=raw["payment"]["date"],
    )
    assert out == raw
