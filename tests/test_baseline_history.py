"""History-sufficiency, ordering and balance-projection tests for the cashflow baseline."""
import numpy as np
import pandas as pd
import pytest

from predictive_ai.forecasting.cashflow import forecast_balance_projection, forecast_cashflow
from predictive_ai.models.baseline import (
    METHOD_LAST_WEEK,
    METHOD_MEAN_4W,
    METHODS,
    STATUS_INSUFFICIENT_HISTORY,
    STATUS_OK,
    InsufficientHistoryError,
    fit_baseline_forecaster,
    predict_baseline,
)

ORIGIN = pd.Timestamp("2026-03-01")


def _account_history(n_days: int, account_id: str = "A") -> pd.DataFrame:
    """`n_days` consecutive days ending at ORIGIN - 1, value = day number 1..n_days."""
    dates = pd.date_range(end=ORIGIN - pd.Timedelta(days=1), periods=n_days)
    return pd.DataFrame(
        {"account_id": account_id, "date": dates, "net_cashflow": np.arange(1.0, n_days + 1)}
    )


def _horizon(account_id: str = "A", days: int = 7) -> pd.DataFrame:
    return pd.DataFrame({"account_id": account_id, "date": pd.date_range(ORIGIN, periods=days)})


def _with_other_account(n_days: int) -> pd.DataFrame:
    """A long-lived account keeps the global history at 60 days so only `A` is short."""
    other = _account_history(60, "LONG")
    if n_days == 0:  # A only transacts on the origin day, which is not history.
        a = pd.DataFrame({"account_id": ["A"], "date": [ORIGIN], "net_cashflow": [999.0]})
    else:
        a = _account_history(n_days)
    return pd.concat([other, a], ignore_index=True)


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("n_days", [0, 7, 20, 27])
def test_short_account_history_is_rejected(method: str, n_days: int) -> None:
    """Accounts with < 28 observed days get an explicit insufficient_history error."""
    model = fit_baseline_forecaster(_with_other_account(n_days), "net_cashflow", method, ORIGIN)
    assert list(model.eligible_accounts()) == ["LONG"]
    assert model.observed_history_days(["A"]).tolist() == [n_days]
    with pytest.raises(InsufficientHistoryError) as err:
        predict_baseline(model, _horizon("A"))
    assert err.value.account_ids == ["A"]
    assert err.value.required_days == 28
    assert STATUS_INSUFFICIENT_HISTORY in str(err.value)


@pytest.mark.parametrize("n_days", [0, 7, 20, 27])
def test_short_global_history_never_wraps_around(n_days: int) -> None:
    """Audit repro: with only 20 days of data the old code returned 12.5 via index -1."""
    data = _account_history(n_days) if n_days else _account_history(1).iloc[:0]
    model = fit_baseline_forecaster(data, "net_cashflow", METHOD_MEAN_4W, ORIGIN)
    assert len(model.eligible_accounts()) == 0
    with pytest.raises(InsufficientHistoryError):
        predict_baseline(model, _horizon("A"))


def test_exactly_28_days_forecasts_by_hand() -> None:
    """28 days valued 1..28: the 4-week mean for step s is s + 11.5, last week is s + 22."""
    data = _with_other_account(28)
    mean = fit_baseline_forecaster(data, "net_cashflow", METHOD_MEAN_4W, ORIGIN)
    last = fit_baseline_forecaster(data, "net_cashflow", METHOD_LAST_WEEK, ORIGIN)
    assert set(mean.eligible_accounts()) == {"A", "LONG"}
    # Step 0 averages days 1, 8, 15, 22 -> 11.5; last week uses day 22.
    assert predict_baseline(mean, _horizon()).tolist() == [11.5 + s for s in range(7)]
    assert predict_baseline(last, _horizon()).tolist() == [22.0 + s for s in range(7)]


def test_mixed_batch_reports_only_short_accounts() -> None:
    """A batch containing one short account fails and names only that account."""
    model = fit_baseline_forecaster(_with_other_account(20), "net_cashflow", origin=ORIGIN)
    batch = pd.concat([_horizon("LONG"), _horizon("A"), _horizon("NEW")], ignore_index=True)
    with pytest.raises(InsufficientHistoryError) as err:
        forecast_cashflow(model, batch)
    assert err.value.account_ids == ["A", "NEW"]
    assert len(forecast_cashflow(model, _horizon("LONG"))) == 7


def test_row_order_and_future_rows_do_not_change_forecast() -> None:
    """Shuffled input and rows on/after the origin give identical forecasts (no leakage)."""
    data = _with_other_account(28)
    future = pd.DataFrame(
        {"account_id": "A", "date": pd.date_range(ORIGIN, periods=7), "net_cashflow": 1e6}
    )
    shuffled = pd.concat([data, future]).sample(frac=1.0, random_state=0)
    a = predict_baseline(fit_baseline_forecaster(data, "net_cashflow", origin=ORIGIN), _horizon())
    b = predict_baseline(
        fit_baseline_forecaster(shuffled, "net_cashflow", origin=ORIGIN), _horizon()
    )
    assert a.tolist() == b.tolist()


def test_invalid_inputs_are_rejected() -> None:
    """Dates must be calendar days, values finite, horizon dates inside the window."""
    data = _account_history(28)
    with pytest.raises(TypeError):
        fit_baseline_forecaster(data.assign(date=data["date"].astype(str)), "net_cashflow")
    with pytest.raises(ValueError, match="non-finite"):
        fit_baseline_forecaster(data.assign(net_cashflow=np.nan), "net_cashflow")
    with pytest.raises(ValueError, match="calendar days"):
        fit_baseline_forecaster(
            data.assign(date=data["date"] + pd.Timedelta(hours=1)), "net_cashflow"
        )
    model = fit_baseline_forecaster(data, "net_cashflow", origin=ORIGIN)
    with pytest.raises(ValueError, match="horizon dates"):
        predict_baseline(model, _horizon(days=8))
    with pytest.raises(ValueError, match="horizon dates"):
        predict_baseline(model, _horizon().assign(date=lambda d: d["date"] - pd.Timedelta(1, "D")))


def test_longer_horizon_reuses_latest_observed_weeks() -> None:
    """Horizon 14 (not validated): week 2 repeats week 1, looking back at most 28 days."""
    data = _account_history(28)
    model = fit_baseline_forecaster(
        data, "net_cashflow", METHOD_LAST_WEEK, ORIGIN, horizon_days=14
    )
    preds = predict_baseline(model, _horizon(days=14)).tolist()
    assert preds == [22.0 + s for s in range(7)] * 2


def _projection_history() -> pd.DataFrame:
    """28 days of +10 USD, except -40 on the same weekday as the first forecast day."""
    data = _account_history(28).assign(net_cashflow=10.0)
    data.loc[0, "net_cashflow"] = -40.0  # day ORIGIN - 28
    return data


def test_balance_projection_by_hand() -> None:
    """Forecast [-2.5, 10 x6]; balance 100, purchase 50 on day 3 -> hand-computed path."""
    as_of = ORIGIN - pd.Timedelta(days=1)
    out = forecast_balance_projection(
        _projection_history(), "A", as_of, 100.0, 50.0, ORIGIN + pd.Timedelta(days=2)
    )
    assert out["status"] == STATUS_OK
    assert out["currency"] == "USD" and out["horizon_validated"] is True
    assert out["observed_history_days"] == 28
    flows = [d["net_cashflow_forecast"] for d in out["daily"]]
    before = [d["projected_balance_before_purchase"] for d in out["daily"]]
    after = [d["projected_balance_after_purchase"] for d in out["daily"]]
    assert flows == [-2.5] + [10.0] * 6
    assert before == [97.5, 107.5, 117.5, 127.5, 137.5, 147.5, 157.5]
    assert after == [97.5, 107.5, 67.5, 77.5, 87.5, 97.5, 107.5]
    assert out["balance_at_purchase_before"] == 107.5
    assert out["balance_at_purchase_after"] == 57.5
    assert out["end_balance_before_purchase"] == 157.5
    assert out["end_balance_after_purchase"] == 107.5
    assert out["min_balance_after_purchase"] == 57.5


def test_balance_projection_negative_right_after_purchase() -> None:
    """Purchase on the first day larger than the confirmed balance is negative immediately."""
    out = forecast_balance_projection(
        _projection_history(), "A", ORIGIN - pd.Timedelta(days=1), 20.0, 100.0, ORIGIN
    )
    assert out["balance_at_purchase_before"] == 20.0
    assert out["balance_at_purchase_after"] == -80.0
    assert out["daily"][0]["projected_balance_after_purchase"] == -82.5
    assert out["min_balance_after_purchase"] == -82.5


@pytest.mark.parametrize("n_days", [0, 7, 20, 27])
def test_balance_projection_insufficient_history_status(n_days: int) -> None:
    """Short or missing history returns a status with no forecast, not an exception."""
    data = _with_other_account(n_days)
    out = forecast_balance_projection(data, "A", ORIGIN - pd.Timedelta(days=1), 100.0, 10.0, ORIGIN)
    assert out["status"] == STATUS_INSUFFICIENT_HISTORY
    assert out["observed_history_days"] == n_days
    assert out["daily"] == [] and out["end_balance_after_purchase"] is None


def test_balance_projection_rejects_invalid_requests() -> None:
    """Only USD, positive finite amounts and purchase dates inside the horizon are accepted."""
    data, as_of = _projection_history(), ORIGIN - pd.Timedelta(days=1)
    with pytest.raises(ValueError, match="currency"):
        forecast_balance_projection(data, "A", as_of, 100.0, 10.0, ORIGIN, currency="EUR")
    for amount in (0.0, -5.0, float("nan")):
        with pytest.raises(ValueError, match="purchase_amount"):
            forecast_balance_projection(data, "A", as_of, 100.0, amount, ORIGIN)
    with pytest.raises(ValueError, match="confirmed_current_balance"):
        forecast_balance_projection(data, "A", as_of, float("inf"), 10.0, ORIGIN)
    for day in (as_of, ORIGIN + pd.Timedelta(days=7)):
        with pytest.raises(ValueError, match="purchase_date"):
            forecast_balance_projection(data, "A", as_of, 100.0, 10.0, day)
    out = forecast_balance_projection(
        data, "A", as_of, 100.0, 10.0, ORIGIN + pd.Timedelta(days=10), horizon_days=14
    )
    assert out["horizon_validated"] is False and len(out["daily"]) == 14


def test_post_purchase_minimum_excludes_earlier_overdraft() -> None:
    out = forecast_balance_projection(
        _projection_history(), "A", ORIGIN - pd.Timedelta(days=1),
        1.0, 1.0, ORIGIN + pd.Timedelta(days=2),
    )
    assert out["daily"][0]["projected_balance_after_purchase"] == -1.5
    assert out["min_balance_after_purchase"] == 7.5
