# FinGuard AI — Predictive AI Architecture (MVP Scaffold)

## Overview

`predictive_ai` provides the modular machine learning, forecasting, and risk simulation layer for FinGuard AI.
It is structured for a 3-day MVP with clear separation between data preparation, feature engineering, modeling, cashflow forecasting, and Monte Carlo risk simulation.

## Directory Layout

- `configs/`: YAML configuration files for dataset paths, training hardware, and simulation parameters.
- `data/raw/`: Preserved immutable synthetic banking source files (`transactions.parquet` is primary).
- `data/processed/`: Cleaned and validated intermediate datasets.
- `data/features/`: Engineered feature tables for modeling.
- `notebooks/`: Exploratory data analysis (EDA) and experimentation notebooks.
- `predictive_ai/`: Core Python package:
  - `config.py`: Lightweight YAML config loader.
  - `data/loader.py`: Raw dataset loading.
  - `data/validation.py`: Schema and integrity checks.
  - `data/preprocessing.py`: Cleaning and time-series preparation.
  - `features/engineering.py`: Temporal, behavioral, and rolling feature generation.
  - `models/baseline.py`: Baseline forecasting benchmarks.
  - `models/training.py`: GPU-accelerated XGBoost training (`tree_method="hist"`, `device="cuda"`).
  - `models/evaluation.py`: Offline metrics and reporting.
  - `forecasting/cashflow.py`: CPU-compatible inference (`device="cpu"`).
  - `simulation/monte_carlo.py`: Stochastic cashflow simulation for payment risk evaluation.
- `artifacts/`: Persisted models (`models/`), evaluation reports (`metrics/`), and figures (`plots/`).
- `scripts/`: Standalone utility and pipeline scripts.
- `tests/`: Automated unit, scaffold, and integration tests.

## Compute Strategy

- **Training**: GPU-accelerated XGBoost (`device="cuda"`, `tree_method="hist"`) on NVIDIA RTX 5070 Ti.
- **Deployment / Inference**: CPU inference (`device="cpu"`) for lightweight serving compatibility.
