"""Fixtures for the API tests: import paths, recorded samples and the real engine.

Run from the repository root: `python -m pytest services/api/tests`. Tests that need the
pipeline outputs fail with instructions when they are missing; with
FINSIGHT_ALLOW_MISSING_DATA=1 (set in CI, which has no data) they are skipped instead.
"""

import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

SERVICE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SERVICE_DIR.parents[1]
SAMPLES_DIR = SERVICE_DIR / "samples"
ALLOW_MISSING_DATA_ENV = "FINSIGHT_ALLOW_MISSING_DATA"

for _path in (SERVICE_DIR, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))


def _engine_inputs() -> list[Path]:
    """Files `load_risk_context` reads, from configs/project.yaml."""
    from predictive_ai.config import load_yaml_config

    paths = load_yaml_config("configs/project.yaml")["paths"]
    model_dir = REPO_ROOT / paths["cashflow_model_dir"]
    return [
        model_dir / "metadata.json",
        model_dir / "residual_pool.parquet",
        REPO_ROOT / paths["daily_cashflow"],
        REPO_ROOT / paths["daily_balances"],
    ]


@pytest.fixture(scope="session")
def samples() -> dict[str, dict[str, Any]]:
    """Recorded request/response pairs by case name (services/api/samples/*.json)."""
    out = {}
    for path in sorted(SAMPLES_DIR.glob("payment_risk_*.json")):
        out[path.stem.removeprefix("payment_risk_")] = json.loads(path.read_text("utf-8"))
    assert out, f"no samples in {SAMPLES_DIR}"
    return out


@pytest.fixture(scope="session")
def real_engine() -> Any:
    """The real engine, loaded once per session; needs the pipeline outputs."""
    missing = [str(p.relative_to(REPO_ROOT)) for p in _engine_inputs() if not p.is_file()]
    if missing:
        message = (
            f"missing {', '.join(missing)}; run scripts/build_features.py and "
            "scripts/train_cashflow_model.py first"
        )
        if os.environ.get(ALLOW_MISSING_DATA_ENV) == "1":
            pytest.skip(f"{message} ({ALLOW_MISSING_DATA_ENV}=1)")
        pytest.fail(message)
    from finsight_api.engine import PredictiveAiEngine

    return PredictiveAiEngine.load()
