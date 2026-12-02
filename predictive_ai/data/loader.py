"""Data loading utilities for raw transaction and reference tables."""
from collections.abc import Sequence
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from predictive_ai.config import PROJECT_ROOT


def load_transactions(path: str | Path, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Load the primary transactions parquet dataset (read-only).

    Relative paths resolve against the project root. `columns` restricts the read and must
    exist in the file schema.
    """
    path = Path(path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    if not path.is_file():
        raise FileNotFoundError(f"Transactions file not found: {path}")
    if columns is not None:
        columns = list(columns)
        missing = set(columns) - set(pq.read_schema(path).names)
        if missing:
            raise ValueError(f"Columns not in {path.name}: {sorted(missing)}")
    return pd.read_parquet(path, columns=columns)


def load_reference_table(path: str | Path, columns: Sequence[str] | None = None) -> pd.DataFrame:
    """Load an auxiliary CSV or Parquet reference table (read-only).

    Relative paths resolve against the project root. `columns` restricts the result and must
    exist in the table.
    """
    path = Path(path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    if not path.is_file():
        raise FileNotFoundError(f"Reference table not found: {path}")
    if path.suffix == ".parquet":
        df = pd.read_parquet(path)
    elif path.suffix == ".csv":
        df = pd.read_csv(path)
    else:
        raise ValueError(f"Unsupported reference table format: {path.suffix}")
    if columns is not None:
        missing = set(columns) - set(df.columns)
        if missing:
            raise ValueError(f"Columns not in {path.name}: {sorted(missing)}")
        df = df[list(columns)]
    return df
