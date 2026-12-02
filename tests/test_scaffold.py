"""Scaffold and environment smoke tests for FinGuard AI."""

from pathlib import Path

import numpy as np
import pytest
import xgboost as xgb

from predictive_ai import __version__
from predictive_ai.config import PROJECT_ROOT, load_yaml_config
from predictive_ai.data import validation
from predictive_ai.models.training import booster_device, cuda_device_available


def test_package_metadata_and_configs() -> None:
    """Verify package metadata and YAML configuration files load cleanly."""
    assert __version__ == "0.1.0"
    project_cfg = load_yaml_config("configs/project.yaml")
    model_cfg = load_yaml_config("configs/model.yaml")

    assert project_cfg["paths"]["primary_transactions"] == "data/raw/transactions.parquet"
    assert model_cfg["training"]["device"] == "cuda"
    assert model_cfg["inference"]["device"] == "cpu"


@pytest.mark.requires_raw_data
def test_raw_primary_dataset_exists() -> None:
    """Verify raw transactions parquet file is present without modifying raw data."""
    tx_path = Path(PROJECT_ROOT) / "data" / "raw" / "transactions.parquet"
    assert tx_path.is_file()


def test_placeholder_modules_raise_not_implemented() -> None:
    """Verify the remaining scaffold placeholder entrypoint is still an unimplemented stub."""
    with pytest.raises(NotImplementedError):
        validation.validate_transactions_schema(None)  # type: ignore[arg-type]


def test_xgboost_gpu_train_and_cpu_inference_smoke() -> None:
    """Verify XGBoost trains on CUDA GPU and supports CPU inference."""
    rng = np.random.default_rng(42)
    X = rng.normal(size=(64, 4)).astype(np.float32)
    y = (X[:, 0] + 0.5 * X[:, 1]).astype(np.float32)

    model = xgb.XGBRegressor(
        n_estimators=5,
        max_depth=3,
        tree_method="hist",
        device="cuda",
        random_state=42,
    )
    model.fit(X, y)
    if cuda_device_available():  # a visible GPU must really be used, not a CPU fallback
        assert booster_device(model.get_booster()).startswith("cuda")

    model.set_params(device="cpu")
    preds = model.predict(X[:5])
    assert preds.shape == (5,)
    assert np.all(np.isfinite(preds))
