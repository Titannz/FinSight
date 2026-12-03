"""Adapter between the HTTP layer and AI 1's payment-risk engine (`predictive_ai`).

The API only calls the public functions of `predictive_ai.forecasting.cashflow`; it never
reads Parquet files or the model directly (docs/team-tasks.md, section 2).
"""

from datetime import date
from typing import Any, Protocol


class RiskEngine(Protocol):
    """What the API needs from the engine; tests replace it with a fake."""

    def info(self) -> dict[str, Any]:
        """Return the fields of `schemas.EngineInfo`."""
        ...

    def assess(
        self,
        account_id: str,
        as_of_date: date,
        payment_amount: float,
        *,
        current_balance: float | None = None,
        method: str | None = None,
        payment_date: date | None = None,
    ) -> dict[str, Any]:
        """Return the `assess_payment_risk` dict; raise `ValueError` for invalid requests."""
        ...


class PredictiveAiEngine:
    """Calls `assess_payment_risk` with a `RiskContext` loaded once (CPU inference)."""

    def __init__(self, context: Any) -> None:
        # Imported here so that the HTTP layer and its tests load without the ML stack.
        from predictive_ai.forecasting import cashflow

        self._context = context
        self._assess = cashflow.assess_payment_risk
        self._info = {
            "contract_version": cashflow.RISK_CONTRACT_VERSION,
            "currency": cashflow.DATASET_CURRENCY,
            "data_end_date": context.panel["date"].max().date(),
            "default_method": context.serving["default_method"],
            "methods": list(cashflow.FORECAST_METHODS),
            "horizon_days": cashflow.VALIDATED_HORIZON_DAYS,
        }

    @classmethod
    def load(cls) -> "PredictiveAiEngine":
        """Load panel, balances, CPU model and residual pool from the configured paths."""
        from predictive_ai.forecasting.cashflow import load_risk_context

        return cls(load_risk_context())

    def info(self) -> dict[str, Any]:
        """Contract version, data end date and methods of the loaded artifacts."""
        return dict(self._info)

    def assess(
        self,
        account_id: str,
        as_of_date: date,
        payment_amount: float,
        *,
        current_balance: float | None = None,
        method: str | None = None,
        payment_date: date | None = None,
    ) -> dict[str, Any]:
        """Run `assess_payment_risk` on the shared context (default seed, 1,000 paths)."""
        return self._assess(
            account_id,
            as_of_date.isoformat(),
            payment_amount,
            current_balance,
            context=self._context,
            method=method,
            payment_date=None if payment_date is None else payment_date.isoformat(),
        )
