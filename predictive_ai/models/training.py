"""GPU-accelerated XGBoost model training and artifact persistence."""

import ctypes
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xgboost as xgb

MODEL_FILE = "model.ubj"
METADATA_FILE = "metadata.json"


def cuda_device_available() -> bool:
    """True when the CUDA driver API reports at least one device (Linux `libcuda.so.1`)."""
    try:
        lib = ctypes.CDLL("libcuda.so.1")
    except OSError:
        return False
    count = ctypes.c_int(0)
    if lib.cuInit(0) != 0 or lib.cuDeviceGetCount(ctypes.byref(count)) != 0:
        return False
    return count.value > 0


def booster_device(booster: xgb.Booster) -> str:
    """Device recorded in the booster configuration, e.g. `cuda:0` or `cpu`."""
    return json.loads(booster.save_config())["learner"]["generic_param"]["device"]


@dataclass
class XGBoostForecaster:
    """Trained booster plus the ordered feature list and metadata needed for inference."""

    booster: xgb.Booster
    feature_cols: list[str]
    target_col: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def predict(self, features_df: pd.DataFrame) -> np.ndarray:
        """Predict `target_col` for each row; columns are selected in the trained order."""
        missing = [c for c in self.feature_cols if c not in features_df.columns]
        if missing:
            raise ValueError(f"features_df is missing model features: {missing}")
        matrix = xgb.DMatrix(
            features_df[self.feature_cols].to_numpy(dtype=np.float32),
            feature_names=self.feature_cols,
        )
        return self.booster.predict(matrix).astype(np.float64)


def _matrix(df: pd.DataFrame, feature_cols: list[str], target_col: str) -> tuple:
    y = df[target_col].to_numpy(dtype=np.float32)
    if not np.isfinite(y).all():
        raise ValueError(f"`{target_col}` must be finite for training/evaluation rows")
    return df[feature_cols].to_numpy(dtype=np.float32), y


def train_xgboost_model(
    train_df: pd.DataFrame,
    feature_cols: list[str],
    target_col: str,
    params: dict[str, Any] | None = None,
    *,
    eval_df: pd.DataFrame | None = None,
    num_boost_round: int = 1000,
    early_stopping_rounds: int | None = None,
    custom_metric: Callable[[np.ndarray, xgb.DMatrix], tuple[str, float]] | None = None,
) -> XGBoostForecaster:
    """Train an XGBoost regressor, on CUDA when available and requested, else on CPU.

    `params` are XGBoost booster parameters; `device` defaults to `cuda`. If CUDA is
    requested but no device is visible, training falls back to CPU and the metadata records
    it. With `eval_df` and `early_stopping_rounds`, the booster is cut at the best iteration
    on `eval_df`; `custom_metric` (row order of `eval_df` is preserved) then drives early
    stopping and the default metric is disabled.
    """
    if not feature_cols:
        raise ValueError("feature_cols must not be empty")
    params = {"tree_method": "hist", "device": "cuda", "seed": 42, **(params or {})}
    requested = str(params["device"])
    fallback = requested.startswith("cuda") and not cuda_device_available()
    if fallback:
        params["device"] = "cpu"
    x_train, y_train = _matrix(train_df, feature_cols, target_col)
    matrix_params = {"feature_names": feature_cols, "max_bin": params.get("max_bin", 256)}
    dtrain = xgb.QuantileDMatrix(x_train, y_train, **matrix_params)
    evals = []
    if eval_df is not None:
        x_eval, y_eval = _matrix(eval_df, feature_cols, target_col)
        evals = [(xgb.QuantileDMatrix(x_eval, y_eval, ref=dtrain, **matrix_params),
                  "eval")]
    if early_stopping_rounds is not None and not evals:
        raise ValueError("early stopping needs eval_df")
    if custom_metric is not None:
        params = {k: v for k, v in params.items() if k != "eval_metric"}
        params["disable_default_eval_metric"] = 1
    history: dict[str, Any] = {}
    booster = xgb.train(
        params,
        dtrain,
        num_boost_round=num_boost_round,
        evals=evals,
        early_stopping_rounds=early_stopping_rounds,
        evals_result=history,
        verbose_eval=False,
        custom_metric=custom_metric,
    )
    device = booster_device(booster)
    if early_stopping_rounds is not None:
        best = int(booster.best_iteration)
        booster = booster[: best + 1]
    else:
        best = num_boost_round - 1
    eval_curve = next(iter(history.get("eval", {}).values()), [])
    metadata = {
        "params": params,
        "requested_device": requested,
        "training_device": device,
        "cuda_fallback_to_cpu": fallback,
        "best_iteration": best,
        "n_boosted_rounds": best + 1,
        "n_train_rows": len(train_df),
        "best_eval_score": float(eval_curve[best]) if eval_curve else None,
    }
    return XGBoostForecaster(booster, list(feature_cols), target_col, metadata)


def save_model_artifact(model: XGBoostForecaster, output_path: str | Path) -> Path:
    """Persist the booster (UBJSON) and its metadata to directory `output_path`."""
    out = Path(output_path)
    out.mkdir(parents=True, exist_ok=True)
    model.booster.save_model(out / MODEL_FILE)
    meta = {
        "model_file": MODEL_FILE,
        "feature_cols": model.feature_cols,
        "target_col": model.target_col,
        "xgboost_version": xgb.__version__,
        **model.metadata,
    }
    (out / METADATA_FILE).write_text(
        json.dumps(meta, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )
    return out
