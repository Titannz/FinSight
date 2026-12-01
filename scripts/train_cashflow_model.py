"""Train XGBoost, compare with both baselines on identical account-weeks, evaluate risk.

Reads the outputs of scripts/build_features.py. Steps:
1. Train XGBoost candidates on the train split (GPU when available), early-stop and select by
   validation MAE of 7-day totals. Select the default method among XGBoost and baselines on
   validation only.
2. Score every method once on the 4 holdout weeks, same account-weeks and actuals.
3. Save the selected XGBoost, reload it on CPU and check prediction parity.
4. Build the residual pool (out-of-sample validation errors) and evaluate the shortfall
   probability on holdout windows whose start balance reconciles.
Writes artifacts/models/cashflow_forecaster/ and artifacts/metrics/cashflow_model_*.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from predictive_ai.config import load_yaml_config  # noqa: E402
from predictive_ai.data.preprocessing import TARGET_COL  # noqa: E402
from predictive_ai.features.engineering import FEATURE_COLUMNS, build_features  # noqa: E402
from predictive_ai.forecasting.cashflow import (  # noqa: E402
    FORECAST_METHODS,
    METHOD_XGBOOST,
    RESIDUAL_COLUMNS,
    RESIDUAL_POOL_FILE,
    backtest_cashflow_baseline,
    load_forecaster_for_cpu,
)
from predictive_ai.models.baseline import (  # noqa: E402
    METHOD_MEAN_4W,
    fit_baseline_forecaster,
    predict_baseline,
)
from predictive_ai.models.evaluation import (  # noqa: E402
    SPLIT_HOLDOUT,
    SPLIT_TRAIN,
    SPLIT_VALIDATION,
    brier_score,
    save_evaluation_report,
    summarize_weekly_errors,
)
from predictive_ai.models.training import (  # noqa: E402
    booster_device,
    cuda_device_available,
    save_model_artifact,
    train_xgboost_model,
)
from predictive_ai.simulation.monte_carlo import (  # noqa: E402
    assign_scale_bins,
    scale_bin_edges,
    simulate_cashflow_paths,
)

KEY = ["account_id", "origin"]
RELIABILITY_BINS = [0.0, 0.05, 0.2, 0.5, 0.8, 0.95, 1.0]


def _iso(ts: pd.Timestamp) -> str:
    return pd.Timestamp(ts).date().isoformat()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _check_split(feats: pd.DataFrame) -> dict:
    """Each origin's whole 7-day label window sits in one split; splits do not overlap."""
    per_origin = feats.groupby("origin").agg(
        n_split=("split", "nunique"), split=("split", "first"),
        horizons=("horizon", "nunique"), end=("target_date", "max"),
    )
    if (per_origin["n_split"] != 1).any() or (per_origin["horizons"] != 7).any():
        raise SystemExit("an origin's 7-day window spans several splits")
    blocks = per_origin.reset_index().groupby("split").agg(
        first_origin=("origin", "min"), last_origin=("origin", "max"), last_target=("end", "max")
    )
    order = [SPLIT_TRAIN, SPLIT_VALIDATION, SPLIT_HOLDOUT]
    for a, b in zip(order, order[1:], strict=False):
        if blocks.loc[a, "last_target"] >= blocks.loc[b, "first_origin"]:
            raise SystemExit(f"{a} labels reach into {b}")
    return {s: {k: _iso(v) for k, v in blocks.loc[s].items()} for s in order}


def _weekly_mae_metric(eval_df: pd.DataFrame):
    """XGBoost eval metric: MAE of 7-day totals per account-week of `eval_df` (row order)."""
    codes = eval_df.groupby(KEY, sort=False).ngroup().to_numpy()
    n = int(codes.max()) + 1

    def metric(predt: np.ndarray, dmat: xgb.DMatrix) -> tuple[str, float]:
        err = np.bincount(codes, weights=predt - dmat.get_label(), minlength=n)
        return "mae_7d_total", float(np.abs(err).mean())

    return metric


def _baseline_long(panel: pd.DataFrame) -> pd.DataFrame:
    """Both baselines on the 8 backtest windows, in the long prediction format."""
    daily = panel.rename(columns={TARGET_COL: "net_cashflow"})
    windows, preds = backtest_cashflow_baseline(daily)
    starts = dict(zip(windows["window"], pd.to_datetime(windows["start"]), strict=False))
    out = []
    for method, df in preds.items():
        df = df.rename(columns={"date": "target_date"})
        df["origin"] = df["window"].map(starts)
        df["horizon"] = (df["target_date"] - df["origin"]).dt.days + 1
        df["method"] = method
        out.append(df.drop(columns="window"))
    return pd.concat(out, ignore_index=True)


def _xgb_long(feats: pd.DataFrame, pred: np.ndarray) -> pd.DataFrame:
    out = feats[["account_id", "origin", "target_date", "horizon", TARGET_COL, "split"]].copy()
    out = out.rename(columns={TARGET_COL: "actual"})
    out["forecast"] = pred
    out["method"] = METHOD_XGBOOST
    return out


def _residual_vectors(preds: pd.DataFrame, feats: pd.DataFrame) -> pd.DataFrame:
    """One 7-day vector actual - forecast per method, account and origin, with its scale."""
    err = preds.assign(e=preds["actual"] - preds["forecast"])
    wide = err.pivot_table(index=["method", *KEY], columns="horizon", values="e")
    wide.columns = [f"r_{h}" for h in wide.columns]
    wide = wide.reset_index()
    scale = feats.loc[feats["horizon"] == 1, [*KEY, "rolling_std_28"]]
    wide = wide.merge(scale, on=KEY, how="left", validate="many_to_one")
    if wide[RESIDUAL_COLUMNS + ["rolling_std_28"]].isna().any().any():
        raise SystemExit("incomplete residual vectors")
    return wide.rename(columns={"rolling_std_28": "scale"})


def _window_labels(balances: pd.DataFrame, pairs: pd.DataFrame) -> pd.DataFrame:
    """Start balance (close of D = origin - 1), reconciliation flag and realized outcome."""
    bal = balances.set_index(["account_id", "date"])
    start = pairs.assign(date=pairs["origin"] - pd.Timedelta(days=1))
    idx = pd.MultiIndex.from_frame(start[["account_id", "date"]])
    out = pairs.copy()
    out["start_balance"] = bal["recorded_eod_balance"].reindex(idx).to_numpy()
    out["start_reconciled"] = bal["balance_reconciled"].reindex(idx).fillna(False).to_numpy()
    days = []
    for h in range(7):
        d = pd.MultiIndex.from_arrays([pairs["account_id"], pairs["origin"] + pd.Timedelta(h, "D")])
        days.append(bal["recorded_eod_balance"].reindex(d).to_numpy())
    eod = np.column_stack(days)
    if np.isnan(eod).any():
        raise SystemExit("missing end-of-day balances inside evaluation windows")
    out["actual_any_eod_negative"] = (np.round(eod, 2) < 0).any(axis=1)
    return out


def _risk_eval(
    method: str, preds: pd.DataFrame, labels: pd.DataFrame, pool: pd.DataFrame,
    edges: list[float], rcfg: dict, payments: list[float], clim: float,
) -> tuple[dict, pd.DataFrame]:
    """Simulated P(any EOD < 0) on trusted holdout windows vs realized outcomes."""
    trusted = labels[labels["start_reconciled"]].reset_index(drop=True)
    flows = preds.pivot_table(index=KEY, columns="horizon", values="forecast")
    actual = preds.pivot_table(index=KEY, columns="horizon", values="actual")
    idx = pd.MultiIndex.from_frame(trusted[KEY])
    flows, actual = flows.reindex(idx).to_numpy(), actual.reindex(idx).to_numpy()
    mp = pool[pool["method"] == method]
    mp_bins = assign_scale_bins(mp["scale"], edges)
    vectors = mp[RESIDUAL_COLUMNS].to_numpy()
    by_bin = {b: vectors[mp_bins == b] for b in np.unique(mp_bins)}
    t_bins = assign_scale_bins(trusted["scale"], edges)
    probs = {p: np.empty(len(trusted)) for p in payments}
    point_neg = np.empty(len(trusted), dtype=bool)
    for i in range(len(trusted)):
        vec = by_bin.get(int(t_bins[i]), vectors)
        for p in payments:
            sim = simulate_cashflow_paths(
                flows[i], 1.0, trusted.at[i, "start_balance"], p, rcfg["n_simulations"],
                rcfg["seed"] + i, vec, tuple(rcfg["quantiles"]),
            )
            probs[p][i] = sim["with_payment"]["prob_any_eod_negative"]
            if p == 0:
                point_neg[i] = sim["no_payment"]["point_any_eod_negative"]
    y = trusted["actual_any_eod_negative"].to_numpy(dtype=float)
    ledger_eod = trusted["start_balance"].to_numpy()[:, None] + np.cumsum(actual, axis=1)
    ledger = np.round(ledger_eod, 2) < 0
    p0 = probs[0]
    start_neg = trusted["start_balance"].round(2).to_numpy() < 0

    def block(mask: np.ndarray) -> dict:
        if not mask.any():
            return {"n_windows": 0}
        return {
            "n_windows": int(mask.sum()),
            "observed_rate": round(float(y[mask].mean()), 4),
            "mean_predicted_prob": round(float(p0[mask].mean()), 4),
            "brier_simulation": round(brier_score(p0[mask], y[mask]), 4),
            "brier_point_forecast_0_1": round(
                brier_score(point_neg[mask].astype(float), y[mask]), 4
            ),
            "brier_climatology": round(brier_score(np.full(mask.sum(), clim), y[mask]), 4),
        }

    bins = pd.cut(p0, RELIABILITY_BINS, include_lowest=True)
    reliability = (
        pd.DataFrame({"bin": bins.astype(str), "p": p0, "y": y})
        .groupby("bin", observed=True, sort=False)
        .agg(n=("y", "size"), mean_predicted=("p", "mean"), observed_rate=("y", "mean"))
        .reset_index()
        .assign(method=method)
    )
    mono = all((probs[b] >= probs[a] - 1e-12).all() for a, b in zip(payments, payments[1:],
                                                                       strict=False))
    report = {
        "all": block(np.ones(len(trusted), dtype=bool)),
        "start_balance_negative": block(start_neg),
        "start_balance_non_negative": block(~start_neg),
        "label_agreement_recorded_vs_ledger": round(
            float((ledger.any(axis=1) == y.astype(bool)).mean()), 6
        ),
        "counterfactual_check": {
            "payments_usd": payments,
            "monotone_non_decreasing_in_payment": bool(mono),
            "mean_prob_any_eod_negative": {
                str(p): round(float(probs[p].mean()), 4) for p in payments
            },
            "share_windows_prob_increase_vs_0": {
                str(p): round(float((probs[p] > p0).mean()), 4) for p in payments[1:]
            },
        },
    }
    return report, reliability


def _weekday_diagnostic(panel: pd.DataFrame, model, plan_val: list, feature_cols: list) -> dict:
    """7-day MAE by as-of weekday on validation origins (XGBoost vs 4-week mean)."""
    first, last = min(plan_val), max(plan_val)
    origins = pd.date_range(first, last)
    feats = build_features(panel, origins)
    feats = feats.assign(actual=feats[TARGET_COL], forecast=model.predict(feats))
    daily = panel.rename(columns={TARGET_COL: "net_cashflow"})
    base = []
    for origin, rows in feats.groupby("origin"):
        m = fit_baseline_forecaster(daily, "net_cashflow", METHOD_MEAN_4W, origin)
        grid = rows[["account_id", "target_date"]].rename(columns={"target_date": "date"})
        base.append(rows.assign(forecast=predict_baseline(m, grid).to_numpy()))
    base = pd.concat(base)
    out = {}
    for name, df in [(METHOD_XGBOOST, feats), (METHOD_MEAN_4W, base)]:
        df = df.assign(as_of_weekday=(df["origin"] - pd.Timedelta(days=1)).dt.day_name())
        s = summarize_weekly_errors(df, "as_of_weekday").set_index("as_of_weekday")
        out[name] = s["mae_7d_total_usd"].round(2).to_dict()
    out["n_origins"] = len(origins)
    out["origin_range"] = [_iso(first), _iso(last)]
    return out


def main() -> None:
    """Train, select, evaluate, save and report."""
    t0 = time.perf_counter()
    paths = load_yaml_config("configs/project.yaml")["paths"]
    cfg = load_yaml_config("configs/model.yaml")
    xcfg, rcfg = cfg["xgboost"], cfg["risk"]
    seed = int(cfg["training"]["random_state"])
    feats_path = ROOT / paths["cashflow_features"]
    feats = pd.read_parquet(feats_path)
    panel = pd.read_parquet(ROOT / paths["daily_cashflow"])
    balances = pd.read_parquet(ROOT / paths["daily_balances"])
    feature_cols = FEATURE_COLUMNS + list(xcfg["extra_features"])
    report: dict = {"split": _check_split(feats), "cuda_available": cuda_device_available()}
    train = feats[feats["split"] == SPLIT_TRAIN]
    val = feats[feats["split"] == SPLIT_VALIDATION]
    hold = feats[feats["split"] == SPLIT_HOLDOUT]

    # 1. XGBoost candidates (train only) selected on validation.
    candidates, best = [], None
    for objective in xcfg["candidates"]["objective"]:
        for depth in xcfg["candidates"]["max_depth"]:
            params = {
                "objective": objective, "max_depth": depth, "device": cfg["training"]["device"],
                "tree_method": cfg["training"]["tree_method"], "seed": seed,
                "learning_rate": xcfg["learning_rate"], "subsample": xcfg["subsample"],
                "colsample_bytree": xcfg["colsample_bytree"],
                "min_child_weight": xcfg["min_child_weight"], "eval_metric": xcfg["eval_metric"],
            }
            if objective == "reg:pseudohubererror":
                params["huber_slope"] = xcfg["huber_slope"]
            tic = time.perf_counter()
            model = train_xgboost_model(
                train, feature_cols, TARGET_COL, params, eval_df=val,
                num_boost_round=xcfg["max_rounds"],
                early_stopping_rounds=xcfg["early_stopping_rounds"],
                custom_metric=_weekly_mae_metric(val),
            )
            seconds = time.perf_counter() - tic
            vpred = _xgb_long(val, model.predict(val))
            s = summarize_weekly_errors(vpred).set_index("origin").loc["all"]
            row = {
                "objective": objective, "max_depth": depth,
                "n_boosted_rounds": model.metadata["n_boosted_rounds"],
                "training_device": model.metadata["training_device"],
                "train_seconds": round(seconds, 2),
                "val_mae_daily_usd": round(s["mae_daily_usd"], 2),
                "val_mae_7d_total_usd": round(s["mae_7d_total_usd"], 2),
            }
            candidates.append(row)
            print(row, flush=True)
            if best is None or row["val_mae_7d_total_usd"] < best[0]["val_mae_7d_total_usd"]:
                best = (row, model)
    best_row, model = best

    # 2. Baselines, then identical pairs for every method.
    base = _baseline_long(panel)
    base["split"] = np.where(base["origin"].isin(val["origin"].unique()), SPLIT_VALIDATION,
                             np.where(base["origin"].isin(hold["origin"].unique()),
                                      SPLIT_HOLDOUT, "other"))
    xgb_pred = pd.concat([_xgb_long(val, model.predict(val)), _xgb_long(hold, model.predict(hold))])
    preds = pd.concat([base, xgb_pred], ignore_index=True)
    preds = preds[preds["split"].isin([SPLIT_VALIDATION, SPLIT_HOLDOUT])]
    ref = preds[preds["method"] == METHOD_XGBOOST].set_index([*KEY, "horizon"])["actual"]
    for method in FORECAST_METHODS:
        other = preds[preds["method"] == method].set_index([*KEY, "horizon"])["actual"]
        if not other.sort_index().index.equals(ref.sort_index().index):
            raise SystemExit(f"{method} is not scored on the same account-days")
        if float((other.sort_index() - ref.sort_index()).abs().max()) != 0.0:
            raise SystemExit(f"{method} actuals differ")

    tables = {}
    for split in (SPLIT_VALIDATION, SPLIT_HOLDOUT):
        rows = []
        for method in FORECAST_METHODS:
            s = summarize_weekly_errors(preds[(preds["split"] == split)
                                              & (preds["method"] == method)])
            rows.append(s.assign(method=method, split=split))
        tables[split] = pd.concat(rows, ignore_index=True)
    val_all = tables[SPLIT_VALIDATION].query("origin == 'all'").set_index("method")
    default_method = str(val_all["mae_7d_total_usd"].idxmin())

    # 3. Save the selected XGBoost and verify CPU reload parity.
    gpu_pred = model.predict(hold)
    trained_on = model.metadata["training_device"]
    model.booster.set_param({"device": "cpu"})
    cpu_pred = model.predict(hold)
    model_dir = ROOT / paths["cashflow_model_dir"]

    # 4. Residual pool from validation (out-of-sample, before holdout) for every method.
    pool = _residual_vectors(preds[preds["split"] == SPLIT_VALIDATION], val)
    edges = {
        m: scale_bin_edges(pool.loc[pool["method"] == m, "scale"], rcfg["n_scale_bins"])
        for m in FORECAST_METHODS
    }
    serving = {
        "default_method": default_method,
        "selection_rule": "lowest validation MAE of 7-day totals per account-week",
        "train_target_end": _iso(train["target_date"].max()),
        "selection_target_end": _iso(val["target_date"].max()),
        "validation_origins": sorted(_iso(o) for o in val["origin"].unique()),
        "holdout_origins": sorted(_iso(o) for o in hold["origin"].unique()),
        "holdout_independent": bool(cfg["split"]["holdout_independent"]),
        "residual_source": "out-of-sample validation errors (actual - forecast), whole "
        "7-day vectors, stratified by rolling_std_28 deciles",
        "residual_pool_start": _iso(val["origin"].min()),
        "residual_pool_end": _iso(val["target_date"].max()),
        "scale_bin_edges": edges,
        "n_residual_vectors": {m: int((pool["method"] == m).sum()) for m in FORECAST_METHODS},
        "evaluated_as_of_weekday": "Sunday",
    }
    model.metadata.update(
        {
            "serving": serving,
            "selected_candidate": best_row,
            "data": {
                "features_file": paths["cashflow_features"],
                "features_sha256": _sha256(feats_path),
                "source_commit": (ROOT / paths["raw_dir"] / "source_commit.txt")
                .read_text().strip(),
            },
        }
    )
    save_model_artifact(model, model_dir)
    pool.to_parquet(model_dir / RESIDUAL_POOL_FILE, index=False)
    loaded = load_forecaster_for_cpu(model_dir)
    loaded_pred = loaded.predict(hold)
    report["artifact"] = {
        "dir": paths["cashflow_model_dir"],
        "trained_on_device": trained_on,
        "loaded_device": booster_device(loaded.booster),
        "feature_cols": loaded.feature_cols,
        "max_abs_diff_reloaded_cpu_vs_in_memory_cpu": float(np.abs(loaded_pred - cpu_pred).max()),
        "max_abs_diff_reloaded_cpu_vs_gpu_predict": float(np.abs(loaded_pred - gpu_pred).max()),
        "n_holdout_rows_checked": len(hold),
    }
    if report["artifact"]["max_abs_diff_reloaded_cpu_vs_in_memory_cpu"] > 1e-6:
        raise SystemExit("reloaded model predictions differ")

    # 5. Risk evaluation on holdout windows with a reconciled start balance.
    hold_pairs = hold.loc[hold["horizon"] == 1, [*KEY, "rolling_std_28"]].rename(
        columns={"rolling_std_28": "scale"}
    ).reset_index(drop=True)
    hold_labels = _window_labels(balances, hold_pairs)
    val_pairs = val.loc[val["horizon"] == 1, KEY].reset_index(drop=True)
    val_labels = _window_labels(balances, val_pairs)
    clim = float(val_labels.loc[val_labels["start_reconciled"], "actual_any_eod_negative"].mean())
    risk = {
        "cohort": {
            "holdout_account_weeks": len(hold_pairs),
            "with_reconciled_start_balance": int(hold_labels["start_reconciled"].sum()),
            "excluded_unreconciled_start": int((~hold_labels["start_reconciled"]).sum()),
            "climatology_rate_from_validation": round(clim, 4),
            "validation_windows_for_climatology": int(val_labels["start_reconciled"].sum()),
        },
        "methods": {},
    }
    reliability = []
    tic = time.perf_counter()
    hold_preds = preds[preds["split"] == SPLIT_HOLDOUT]
    for method in FORECAST_METHODS:
        payments = rcfg["check_payments"] if method == default_method else [0]
        rep, rel = _risk_eval(
            method, hold_preds[hold_preds["method"] == method], hold_labels, pool,
            edges[method], rcfg, [float(p) for p in payments], clim,
        )
        risk["methods"][method] = rep
        reliability.append(rel)
    risk["simulation_seconds"] = round(time.perf_counter() - tic, 1)
    risk["n_simulations"] = rcfg["n_simulations"]
    risk["seed_rule"] = f"{rcfg['seed']} + window index"

    report.update(
        {
            "feature_cols": feature_cols,
            "candidates": candidates,
            "selected_xgboost": best_row,
            "default_method": default_method,
            "validation": tables[SPLIT_VALIDATION].to_dict("records"),
            "holdout": tables[SPLIT_HOLDOUT].to_dict("records"),
            "risk": risk,
            "weekday_diagnostic_validation": _weekday_diagnostic(
                panel, loaded, list(val["origin"].unique()), feature_cols
            ),
            "xgboost_version": xgb.__version__,
            "seconds_total": round(time.perf_counter() - t0, 1),
        }
    )
    metrics = ROOT / paths["metrics_dir"]
    metrics.mkdir(parents=True, exist_ok=True)  # fresh clones have no artifacts/
    pd.DataFrame(candidates).to_csv(metrics / "cashflow_model_candidates.csv", index=False)
    pd.concat(tables.values()).to_csv(metrics / "cashflow_model_comparison.csv", index=False)
    pd.concat(reliability).to_csv(metrics / "payment_risk_reliability.csv", index=False)
    save_evaluation_report(json.loads(json.dumps(report, default=str)),
                           str(metrics / "cashflow_model_report.json"))
    cols = ["split", "method", "origin", "n_account_weeks", "mae_daily_usd", "mae_7d_total_usd"]
    show = pd.concat(tables.values())[cols]
    print(show.round(2).to_string(index=False))
    print(json.dumps({k: report[k] for k in ("default_method", "artifact")}, indent=2))
    print(json.dumps(risk, indent=2))
    print(json.dumps(report["weekday_diagnostic_validation"], indent=2))
    print(f"total {report['seconds_total']} s")


if __name__ == "__main__":
    main()
