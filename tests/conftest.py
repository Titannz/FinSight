"""Pytest hooks shared by the test suite.

`data/raw/` is not in Git. Tests marked `requires_raw_data` fail as usual when the raw
transactions are missing, except when FINSIGHT_ALLOW_MISSING_DATA=1 (set by CI), where they are
skipped with a reason.
"""

import os
from pathlib import Path

import pytest

ALLOW_MISSING_DATA_ENV = "FINSIGHT_ALLOW_MISSING_DATA"
RAW_TRANSACTIONS = Path(__file__).resolve().parents[1] / "data" / "raw" / "transactions.parquet"


def pytest_configure(config: pytest.Config) -> None:
    """Register the marker so that it is documented in `pytest --markers`."""
    config.addinivalue_line(
        "markers",
        "requires_raw_data: needs data/raw/transactions.parquet; skipped when it is missing "
        f"and {ALLOW_MISSING_DATA_ENV}=1",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip `requires_raw_data` tests in environments without data that opted in (CI)."""
    if os.environ.get(ALLOW_MISSING_DATA_ENV) != "1" or RAW_TRANSACTIONS.is_file():
        return
    skip = pytest.mark.skip(
        reason=f"data/raw/transactions.parquet is not available ({ALLOW_MISSING_DATA_ENV}=1)"
    )
    for item in items:
        if item.get_closest_marker("requires_raw_data"):
            item.add_marker(skip)
