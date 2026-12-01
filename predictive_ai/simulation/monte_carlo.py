"""Monte Carlo risk simulation for pre-payment financial decision support.

Convention: `current_balance` is the confirmed end-of-day balance of the as-of day D. The
hypothetical payment is debited once, right after D closes and before any cashflow of D+1.
Both scenarios use the same simulated cashflow paths, so their difference is the effect of
the payment alone:

    eod_no_payment[s, d]   = current_balance + cumsum(expected + volatility * z_s)[d]
    eod_with_payment[s, d] = eod_no_payment[s, d] - payment_amount

`z_s` is a whole 7-day row resampled from `residual_vectors` (keeps within-week dependence)
or, without residuals, i.i.d. standard normal noise.
"""

from typing import Any

import numpy as np

DEFAULT_QUANTILES = (0.05, 0.5, 0.95)


def scale_bin_edges(scale: np.ndarray, n_bins: int) -> list[float]:
    """Inner quantile edges of `scale` for `n_bins` volatility strata (duplicates removed)."""
    values = np.asarray(scale, dtype=float)
    if values.size == 0 or not np.isfinite(values).all() or n_bins < 1:
        raise ValueError("scale must be non-empty and finite, n_bins >= 1")
    inner = np.quantile(values, np.linspace(0, 1, n_bins + 1)[1:-1])
    return [float(e) for e in np.unique(inner)]


def assign_scale_bins(scale: np.ndarray, edges: list[float]) -> np.ndarray:
    """Stratum index of each `scale` value for the given edges (0 .. len(edges))."""
    return np.searchsorted(np.asarray(edges, dtype=float), np.asarray(scale, float), "right")


def _scenario(
    balance_after_decision: float,
    eod: np.ndarray,
    point_eod: np.ndarray,
    quantiles: tuple[float, ...],
) -> dict[str, Any]:
    eod = np.round(eod, 2)
    point_eod = np.round(point_eod, 2)
    balance_after_decision = round(balance_after_decision, 2)
    minimum = eod.min(axis=1)
    return {
        "balance_after_decision": float(balance_after_decision),
        "negative_immediately_after_decision": bool(balance_after_decision < 0),
        "point_eod_balance": point_eod,
        "point_any_eod_negative": bool((point_eod < 0).any()),
        "prob_any_eod_negative": float((minimum < 0).mean()),
        "eod_balance_quantiles": {q: np.quantile(eod, q, axis=0) for q in quantiles},
        "min_eod_balance_quantiles": {q: float(np.quantile(minimum, q)) for q in quantiles},
    }


def simulate_cashflow_paths(
    expected_cashflow: np.ndarray,
    volatility: np.ndarray,
    current_balance: float,
    payment_amount: float,
    n_simulations: int = 1000,
    seed: int = 42,
    residual_vectors: np.ndarray | None = None,
    quantiles: tuple[float, ...] = DEFAULT_QUANTILES,
) -> dict[str, Any]:
    """Simulate daily balance paths with and without one payment and summarize the risk.

    `expected_cashflow` has one point forecast per day (USD). `volatility` is a scalar or
    per-day multiplier of the noise (use 1.0 with raw USD residual vectors). Returns the
    `no_payment` and `with_payment` summaries and `prob_any_eod_negative_increase`
    (probability units, not percentage points). Probabilities are shares of paths where at
    least one end-of-day balance is below 0.
    """
    expected = np.asarray(expected_cashflow, dtype=float)
    if expected.ndim != 1 or expected.size == 0 or not np.isfinite(expected).all():
        raise ValueError("expected_cashflow must be a non-empty finite 1-D array")
    horizon = expected.size
    scale = np.broadcast_to(np.asarray(volatility, dtype=float), (horizon,))
    if not np.isfinite(scale).all() or (scale < 0).any():
        raise ValueError("volatility must be finite and non-negative")
    balance = float(current_balance)
    payment = float(payment_amount)
    if not np.isfinite(balance):
        raise ValueError("current_balance must be finite")
    if not np.isfinite(payment) or payment < 0:
        raise ValueError("payment_amount must be finite and >= 0")
    if n_simulations < 1:
        raise ValueError("n_simulations must be >= 1")
    if any(not 0 <= q <= 1 for q in quantiles):
        raise ValueError("quantiles must lie in [0, 1]")

    balance = round(balance, 2)
    payment = round(payment, 2)
    rng = np.random.default_rng(seed)
    if residual_vectors is None:
        noise = rng.standard_normal((n_simulations, horizon))
        sampling = "iid_standard_normal"
    else:
        pool = np.asarray(residual_vectors, dtype=float)
        if pool.ndim != 2 or pool.shape[1] != horizon or pool.shape[0] == 0:
            raise ValueError(f"residual_vectors must have shape (n >= 1, {horizon})")
        if not np.isfinite(pool).all():
            raise ValueError("residual_vectors must be finite")
        noise = pool[rng.integers(0, pool.shape[0], size=n_simulations)]
        sampling = "resampled_residual_vectors"
    eod_no = balance + np.cumsum(expected + scale * noise, axis=1)
    point_no = balance + np.cumsum(expected)
    no_payment = _scenario(balance, eod_no, point_no, quantiles)
    with_payment = _scenario(balance - payment, eod_no - payment, point_no - payment, quantiles)
    return {
        "n_simulations": int(n_simulations),
        "seed": int(seed),
        "sampling": sampling,
        "n_residual_vectors": None if residual_vectors is None else int(pool.shape[0]),
        "horizon_days": int(horizon),
        "opening_balance": balance,
        "payment_amount": payment,
        "opening_balance_negative": bool(balance < 0),
        "no_payment": no_payment,
        "with_payment": with_payment,
        "prob_any_eod_negative_increase": with_payment["prob_any_eod_negative"]
        - no_payment["prob_any_eod_negative"],
    }
