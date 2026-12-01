#!/usr/bin/env python3
"""Verify Python environment, core ML dependencies, raw dataset presence, and XGBoost GPU/CPU."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import numpy as np
import xgboost as xgb

REQUIRED_MODULES = (
    "numpy",
    "pandas",
    "pyarrow",
    "sklearn",
    "xgboost",
    "optuna",
    "matplotlib",
    "seaborn",
    "joblib",
    "pytest",
    "jupyter",
    "yaml",
)


def check_dependencies() -> dict[str, str]:
    """Import required packages and return their versions."""
    versions: dict[str, str] = {}
    for mod_name in REQUIRED_MODULES:
        mod = importlib.import_module(mod_name)
        versions[mod_name] = getattr(mod, "__version__", "installed")
    return versions


def run_xgboost_gpu_smoke_test() -> tuple[str, list[float]]:
    """Train a minimal XGBoost model on CUDA and verify CPU inference."""
    rng = np.random.default_rng(42)
    features = rng.normal(size=(128, 6)).astype(np.float32)
    target = (features[:, 0] * 1.5 - features[:, 1] * 0.5).astype(np.float32)

    model = xgb.XGBRegressor(
        n_estimators=8,
        max_depth=3,
        tree_method="hist",
        device="cuda",
        random_state=42,
    )
    model.fit(features, target)

    config = json.loads(model.get_booster().save_config())
    device = config["learner"]["generic_param"]["device"]
    model.set_params(device="cpu")
    preds = model.predict(features[:4])
    return device, [float(round(val, 5)) for val in preds]


def main() -> int:
    """Run environment verification checks."""
    project_root = Path(__file__).resolve().parent.parent
    raw_tx_path = project_root / "data" / "raw" / "transactions.parquet"

    print(f"Python: {sys.version.split()[0]}")
    print(f"Executable: {sys.executable}")

    versions = check_dependencies()
    for name, version in versions.items():
        print(f"  - {name}: {version}")

    if not raw_tx_path.exists():
        print(f"ERROR: Missing primary dataset at {raw_tx_path}", file=sys.stderr)
        return 1
    print(f"Primary dataset present: {raw_tx_path} ({raw_tx_path.stat().st_size:,} bytes)")

    device, preds = run_xgboost_gpu_smoke_test()
    trained_on = "cpu (CUDA fallback)" if device == "cpu" else device
    print(f"XGBoost training device: {trained_on}. CPU inference OK. Sample preds: {preds}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
