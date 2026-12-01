"""Tests for the daily panel, direct multi-horizon features and chronological split."""
import numpy as np
import pandas as pd
import pytest

from predictive_ai.data.loader import load_transactions
from predictive_ai.data.preprocessing import TARGET_COL, preprocess_transactions
from predictive_ai.features.engineering import (
    FEATURE_COLUMNS,
    build_features,
    default_origins,
)
from predictive_ai.forecasting.cashflow import backtest_cashflow_baseline
from predictive_ai.models.baseline import (
    METHOD_LAST_WEEK,
    aggregate_daily_cashflow,
    fit_baseline_forecaster,
)
from predictive_ai.models.evaluation import (
    SPLIT_HOLDOUT,
    SPLIT_TRAIN,
    SPLIT_VALIDATION,
    assign_split,
    make_split_plan,
    rolling_backtest_folds,
)

D0 = pd.Timestamp("2026-01-05")  # Monday


def _tx(rows: list[tuple[str, str, float]], fee_rows: int = 0) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["account_id", "timestamp", "amount"])
    df["currency"] = "USD"
    df["transaction_id"] = [f"t{i}" for i in range(len(df))]
    df["transaction_type"] = ["fee"] * fee_rows + ["card_payment"] * (len(df) - fee_rows)
    return df


def _panel(values: dict[str, list[float]], starts: dict[str, int] | None = None) -> pd.DataFrame:
    """Contiguous panel; account `a` starts at D0 + starts[a] days."""
    frames = []
    for acct, vals in values.items():
        start = D0 + pd.Timedelta(days=(starts or {}).get(acct, 0))
        dates = pd.date_range(start, periods=len(vals))
        frames.append(pd.DataFrame({"account_id": acct, "date": dates, TARGET_COL: vals}))
    return pd.concat(frames, ignore_index=True)


def _ramp(n: int) -> list[float]:
    return [float(i + 1) for i in range(n)]


def _random_panel(seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    starts = {"A": 0, "B": 9, "C": 30, "D": 50}
    return _panel({a: list(rng.normal(0, 50, 90 - s).round(2)) for a, s in starts.items()}, starts)


# ---------------------------------------------------------------- preprocessing / totals


def test_preprocess_fills_gaps_without_fake_history() -> None:
    """Zeros only between the first transaction and the end date; nothing before it."""
    tx = _tx(
        [
            ("A", "2026-01-01T09:00:00", 10.0),
            ("A", "2026-01-01T23:59:59", -3.0),
            ("A", "2026-01-04T00:00:00", 5.0),
            ("B", "2026-01-03T12:00:00", -8.0),
            ("B", "2026-01-05T12:00:00", 2.0),
        ]
    )
    panel = preprocess_transactions(tx)
    a = panel[panel["account_id"] == "A"]
    b = panel[panel["account_id"] == "B"]
    assert a["date"].dt.day.tolist() == [1, 2, 3, 4, 5]
    assert a[TARGET_COL].tolist() == [7.0, 0.0, 0.0, 5.0, 0.0]
    assert a["n_transactions"].tolist() == [2, 0, 0, 1, 0]
    assert b["date"].dt.day.tolist() == [3, 4, 5]  # no rows on Jan 1-2
    assert b[TARGET_COL].tolist() == [-8.0, 0.0, 2.0]
    assert "balance_after_transaction" not in panel.columns


def test_panel_totals_match_raw_amounts_including_fees() -> None:
    """Per-account and total sums equal the raw signed amounts; fee rows are kept."""
    rng = np.random.default_rng(1)
    n = 400
    days = rng.integers(0, 60, n)
    ts = [(D0 + pd.Timedelta(days=int(d), seconds=int(s))).strftime("%Y-%m-%dT%H:%M:%S")
          for d, s in zip(days, rng.integers(0, 86400, n), strict=True)]
    tx = _tx(
        list(zip(rng.choice(["A", "B", "C"], n), ts, rng.normal(-20, 80, n).round(2),
                 strict=True)),
        fee_rows=40,
    )
    tx.loc[:39, "amount"] = -abs(tx.loc[:39, "amount"])
    panel = preprocess_transactions(tx)
    raw = tx.groupby("account_id")["amount"].sum()
    got = panel.groupby("account_id")[TARGET_COL].sum()
    assert np.allclose(got.reindex(raw.index), raw, atol=1e-9)
    assert panel[TARGET_COL].sum() == pytest.approx(tx["amount"].sum())
    assert panel["n_transactions"].sum() == len(tx)
    assert (panel.loc[panel["n_transactions"] == 0, TARGET_COL] == 0).all()


@pytest.mark.parametrize(
    ("column", "value", "match"),
    [
        ("currency", "EUR", "USD"),
        ("timestamp", None, "timestamp"),
        ("amount", np.nan, "non-finite"),
        ("timestamp", "2026-01-01 09:00", "does not match|doesn't match|unconverted"),
        ("transaction_id", "t0", "duplicates"),
    ],
)
def test_preprocess_rejects_invalid_rows(column: str, value: object, match: str) -> None:
    """Non-USD, non-finite amounts, malformed timestamps and duplicate IDs are rejected."""
    tx = _tx([("A", "2026-01-01T09:00:00", 1.0), ("A", "2026-01-02T09:00:00", 2.0)])
    tx[column] = tx[column].astype(object)
    tx.loc[1, column] = value
    with pytest.raises(ValueError, match=match):
        preprocess_transactions(tx)
    with pytest.raises(ValueError, match="missing columns"):
        preprocess_transactions(tx.drop(columns="currency"))


def test_loader_reads_selected_columns(tmp_path) -> None:
    """Loader reads a column subset and rejects missing files or columns."""
    path = tmp_path / "tx.parquet"
    _tx([("A", "2026-01-01T09:00:00", 1.0)]).to_parquet(path)
    assert list(load_transactions(path, ["account_id", "amount"]).columns) == [
        "account_id", "amount",
    ]
    with pytest.raises(ValueError, match="balance_after_transaction"):
        load_transactions(path, ["balance_after_transaction"])
    with pytest.raises(FileNotFoundError):
        load_transactions(tmp_path / "missing.parquet")


# ---------------------------------------------------------------- lag / rolling


def test_lag_and_rolling_by_hand() -> None:
    """Values 1..60 from D0, origin D0+35: hand-computed features for h=1 and h=3."""
    panel = _panel({"A": _ramp(60)})
    origin = D0 + pd.Timedelta(days=35)  # Monday 2026-02-09, last observed value 35
    f = build_features(panel, [origin]).set_index("horizon")
    assert len(f) == 7 and (f["history_days"] == 35).all()
    h1, h3 = f.loc[1], f.loc[3]
    assert (h1["day_of_week"], h1["day_of_month"], h1["is_weekend"]) == (0, 9, 0)
    assert (f.loc[6, "day_of_week"], f.loc[6, "is_weekend"]) == (5, 1)  # Saturday
    assert h1[TARGET_COL] == 36 and h3[TARGET_COL] == 38
    assert (h1["lag_1"], h1["lag_7"], h1["lag_14"], h1["lag_28"]) == (35, 29, 22, 8)
    assert (h3["lag_1"], h3["lag_7"], h3["lag_14"], h3["lag_28"]) == (35, 31, 24, 10)
    assert h1["rolling_mean_7"] == 32 and h1["rolling_mean_14"] == 28.5
    assert h1["rolling_mean_28"] == 21.5
    assert h1["rolling_std_7"] == pytest.approx(np.sqrt(7 * 8 / 12))  # ddof=1, 7 ints
    assert h1["rolling_std_28"] == pytest.approx(np.sqrt(28 * 29 / 12))


def test_features_match_pandas_reference() -> None:
    """All rows agree with an independent per-account pandas shift/rolling reference."""
    panel = _random_panel()
    feats = build_features(panel, drop_insufficient=False)
    assert len(feats) > 0
    ref = []
    for acct, g in panel.groupby("account_id"):
        s = g.set_index("date")[TARGET_COL]
        past = s.shift(1)  # value of day d-1 at row d
        ref.append(
            pd.DataFrame(
                {
                    "account_id": acct,
                    "date": s.index,
                    "y": s.to_numpy(),
                    "past_1": past.to_numpy(),
                    **{f"m{w}": past.rolling(w).mean().to_numpy() for w in (7, 14, 28)},
                    **{f"s{w}": past.rolling(w).std().to_numpy() for w in (7, 28)},
                }
            )
        )
    ref = pd.concat(ref)
    at_origin = feats.merge(ref, left_on=["account_id", "origin"], right_on=["account_id", "date"])
    assert len(at_origin) == len(feats)
    pd.testing.assert_series_equal(at_origin["lag_1"], at_origin["past_1"], check_names=False)
    for w in (7, 14, 28):
        assert np.allclose(at_origin[f"rolling_mean_{w}"], at_origin[f"m{w}"], equal_nan=True)
    for w in (7, 28):
        assert np.allclose(at_origin[f"rolling_std_{w}"], at_origin[f"s{w}"], equal_nan=True)
    y = ref.set_index(["account_id", "date"])["y"]
    for k in (7, 14, 28):
        src = pd.MultiIndex.from_arrays(
            [feats["account_id"], feats["target_date"] - pd.Timedelta(days=k)]
        )
        assert np.allclose(feats[f"lag_{k}"], y.reindex(src).to_numpy(), equal_nan=True)
    tgt = pd.MultiIndex.from_arrays([feats["account_id"], feats["target_date"]])
    assert np.allclose(feats[TARGET_COL], y.reindex(tgt).to_numpy(), equal_nan=True)


# ---------------------------------------------------------------- leakage


def test_no_leakage_from_days_on_or_after_origin() -> None:
    """Changing or deleting days >= origin changes only the target, never a feature."""
    panel = _random_panel()
    origin = D0 + pd.Timedelta(days=63)
    base = build_features(panel, [origin], drop_insufficient=False)
    perturbed = panel.copy()
    perturbed.loc[perturbed["date"] >= origin, TARGET_COL] += 1e6
    pert = build_features(perturbed, [origin], drop_insufficient=False)
    truncated = build_features(panel[panel["date"] < origin], [origin], drop_insufficient=False)
    pd.testing.assert_frame_equal(base[FEATURE_COLUMNS], pert[FEATURE_COLUMNS])
    pd.testing.assert_frame_equal(base[FEATURE_COLUMNS], truncated[FEATURE_COLUMNS])
    assert (pert[TARGET_COL] - base[TARGET_COL]).round(6).eq(1e6).all()
    assert truncated[TARGET_COL].isna().all()


def test_multistep_features_are_fixed_at_origin() -> None:
    """For h >= 2, lag_1 and rolling stay at O-1 instead of reading T-1 (future)."""
    feats = build_features(_panel({"A": _ramp(60)}), [D0 + pd.Timedelta(days=35)])
    fixed = ["lag_1"] + [c for c in FEATURE_COLUMNS if c.startswith("rolling_")]
    assert (feats[fixed].nunique() == 1).all()
    assert (feats["lag_1"] == 35).all()  # y[O-1], while y[T-1] for h=7 would be 41
    lags = [c for c in FEATURE_COLUMNS if c.startswith(("lag_", "rolling_mean_"))]
    assert (feats[lags] <= 35).all().all()  # value = day number, so every source day < O


def test_balance_columns_are_never_features() -> None:
    """Extra balance columns in the panel are ignored and not emitted."""
    panel = _random_panel()
    with_balance = panel.assign(balance_after_transaction=np.arange(len(panel)) * 1e3)
    a = build_features(panel)
    b = build_features(with_balance)
    assert not [c for c in b.columns if "balance" in c]
    pd.testing.assert_frame_equal(a, b)


def test_longer_horizon_that_would_leak_is_rejected() -> None:
    """lag_7 is target-anchored; a horizon above 7 would read future days, so it fails."""
    with pytest.raises(ValueError, match="on/after the origin"):
        build_features(_panel({"A": _ramp(60)}), horizon_days=8)


# ---------------------------------------------------------------- insufficient history


@pytest.mark.parametrize("n_days", [0, 7, 20, 27, 28])
def test_short_history_accounts(n_days: int) -> None:
    """< 28 observed days: excluded by default; when kept, missing windows are NaN, not 0."""
    origin = D0 + pd.Timedelta(days=60)
    values = {"LONG": _ramp(67)}
    if n_days:
        values["A"] = [5.0] * (n_days + 7)
    panel = _panel(values, {"A": 60 - n_days})
    kept = build_features(panel, [origin])
    assert ("A" in set(kept["account_id"])) == (n_days >= 28)
    loose = build_features(panel, [origin], drop_insufficient=False)
    a = loose[loose["account_id"] == "A"]
    if n_days == 0:
        assert a.empty
        return
    assert (a["history_days"] == n_days).all()
    for col, need in [("lag_1", 1), ("rolling_mean_7", 7), ("rolling_std_7", 7),
                      ("rolling_mean_14", 14), ("rolling_mean_28", 28),
                      ("rolling_std_28", 28)]:
        assert a[col].isna().all() == (n_days < need), col
    h1 = a[a["horizon"] == 1].iloc[0]
    assert np.isnan(h1["lag_28"]) == (n_days < 28)
    assert np.isnan(h1["lag_14"]) == (n_days < 14)
    value_cols = [c for c in FEATURE_COLUMNS if c.startswith(("lag_", "rolling_mean_"))]
    assert not (a[value_cols] == 0).any().any()  # all real values are 5.0: no zero fill


def test_eligibility_matches_baseline_cohort() -> None:
    """Accounts per origin, targets and lag_7 match the baseline backtest exactly."""
    rng = np.random.default_rng(3)
    rows = []
    for acct, first in {"A": 0, "B": 40, "C": 70, "D": 85, "E": 100}.items():
        for d in range(first, 120):
            if rng.random() < 0.6:
                ts = (D0 + pd.Timedelta(days=d, hours=10)).strftime("%Y-%m-%dT%H:%M:%S")
                rows.append((acct, ts, round(float(rng.normal(0, 30)), 2)))
    tx = _tx(rows)
    panel = preprocess_transactions(tx)
    windows, preds = backtest_cashflow_baseline(aggregate_daily_cashflow(tx), n_windows=4)
    plan = make_split_plan(panel["date"].max(), 7, 2, 2)
    origins = plan["validation_origins"] + plan["holdout_origins"]
    assert [o.date().isoformat() for o in origins] == windows["start"].unique().tolist()
    feats = build_features(panel, origins)
    counts = feats[feats["horizon"] == 1].groupby("origin").size().tolist()
    assert counts == windows.groupby("window")["n_accounts"].first().tolist()
    lw = preds[METHOD_LAST_WEEK].rename(columns={"date": "target_date"})
    merged = feats.merge(lw, on=["account_id", "target_date"], validate="one_to_one")
    assert len(merged) == len(feats) == len(lw)
    assert np.allclose(merged["lag_7"], merged["forecast"])
    assert np.allclose(merged[TARGET_COL], merged["actual"])
    model = fit_baseline_forecaster(
        aggregate_daily_cashflow(tx), "net_cashflow", origin=origins[0]
    )
    first = feats[feats["origin"] == origins[0]]["account_id"].unique().tolist()
    assert first == model.eligible_accounts().tolist()


# ---------------------------------------------------------------- cross-account isolation


def test_accounts_do_not_affect_each_other() -> None:
    """Adding, changing or back-dating another account leaves account A unchanged."""
    a_only = _panel({"A": _ramp(80)}, {"A": 10})
    both = _panel({"A": _ramp(80), "B": [100.0] * 90}, {"A": 10, "B": 0})
    changed = both.copy()
    changed.loc[changed["account_id"] == "B", TARGET_COL] = -7e5
    origins = pd.date_range(D0 + pd.Timedelta(days=45), periods=4, freq="7D")
    results = [build_features(p, origins) for p in (a_only, both, changed)]
    a_feats = [r[r["account_id"] == "A"].reset_index(drop=True) for r in results]
    pd.testing.assert_frame_equal(a_feats[0], a_feats[1])
    pd.testing.assert_frame_equal(a_feats[0], a_feats[2])


# ---------------------------------------------------------------- split / backtest


def test_default_origins_and_split_plan() -> None:
    """Weekly origins end with the last full window; split blocks do not overlap."""
    panel = _random_panel()  # D0 .. D0+89
    origins = default_origins(panel)
    assert origins[-1] == D0 + pd.Timedelta(days=83)
    assert origins[0] >= D0 + pd.Timedelta(days=28)
    assert (origins[1:] - origins[:-1] == pd.Timedelta(days=7)).all()
    feats = build_features(panel)
    plan = make_split_plan(panel["date"].max(), 7, 2, 2)
    split = assign_split(feats, plan)
    train = feats[split == SPLIT_TRAIN]
    val = feats[split == SPLIT_VALIDATION]
    hold = feats[split == SPLIT_HOLDOUT]
    assert len(train) + len(val) + len(hold) == len(feats)
    assert train["target_date"].max() < val["origin"].min()
    assert val["target_date"].max() < hold["origin"].min()
    assert hold["target_date"].max() == panel["date"].max()


def test_rolling_folds_only_train_on_known_targets() -> None:
    """Each fold trains on rows whose target is known before the evaluation origin."""
    feats = build_features(_random_panel())
    plan = make_split_plan(feats["target_date"].max(), 7, 2, 2)
    folds = rolling_backtest_folds(feats, plan["validation_origins"] + plan["holdout_origins"])
    sizes = []
    for origin, train, evaluate in folds:
        assert (feats.loc[train, "target_date"] < origin).all()
        assert (feats.loc[evaluate, "origin"] == origin).all()
        assert not (train & evaluate).any()
        assert feats.loc[evaluate, "horizon"].nunique() == 7
        sizes.append(train.sum())
    assert sizes == sorted(sizes)  # expanding window


def test_same_day_numeric_strings_are_summed() -> None:
    tx = _tx([("A", "2026-01-01T09:00:00", 10), ("A", "2026-01-01T12:00:00", 20)])
    tx["amount"] = tx["amount"].astype(str)
    assert preprocess_transactions(tx)[TARGET_COL].tolist() == [30.0]
    assert aggregate_daily_cashflow(tx)["net_cashflow"].tolist() == [30.0]
