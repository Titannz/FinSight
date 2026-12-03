"""Request and response schemas of the payment-risk API.

The response mirrors contract `0.2-proposed` of `assess_payment_risk` (docs/ai1-handoff.md,
section 8), including the optional payment day of A1-2. Every key is always present: values
the engine omits or cannot compute are null. Money is USD rounded to cents, probabilities are
shares in [0, 1].
"""

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

API_CONTRACT_VERSION = "0.2-proposed"
HORIZON_DAYS = 7
MAX_ABS_USD = 1e12

Method = Literal["xgboost", "mean_4_same_weekday", "last_week_same_weekday"]
METHODS: tuple[str, ...] = get_args(Method)
Status = Literal["ok", "insufficient_history", "balance_unavailable", "artifact_unavailable"]
STATUSES: tuple[str, ...] = get_args(Status)
BalanceSource = Literal["caller", "dataset_reconciled_eod"]
PaymentTiming = Literal[
    "debited_once_after_close_of_as_of_date_before_first_forecast_day",
    "debited_once_at_start_of_payment_date_before_its_cashflow",
]
PAYMENT_TIMINGS: tuple[str, ...] = get_args(PaymentTiming)

Usd = Annotated[float, Field(allow_inf_nan=False)]
Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
DailyUsd = Annotated[list[Usd], Field(min_length=HORIZON_DAYS, max_length=HORIZON_DAYS)]
RequestUsd = Annotated[
    float, Field(strict=True, ge=-MAX_ABS_USD, le=MAX_ABS_USD, allow_inf_nan=False)
]
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


class PaymentRiskRequest(BaseModel):
    """Body of `POST /v1/payment-risk`: the arguments of `assess_payment_risk`."""

    model_config = ConfigDict(extra="forbid")

    account_id: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=64),
        Field(description="Account ID, for example A00000181.", examples=["A00000181"]),
    ]
    as_of_date: Annotated[
        date,
        Field(
            description="Day D as YYYY-MM-DD. The decision is taken at the close of D, which "
            "must not be after the last observed day (GET /v1/meta).",
            examples=["2026-11-29"],
        ),
    ]
    payment_amount: Annotated[
        float,
        Field(
            strict=True,
            ge=0,
            le=MAX_ABS_USD,
            allow_inf_nan=False,
            description="New hypothetical payment in USD, debited once: right after D closes, "
            "or at the start of payment_date.",
            examples=[500.0],
        ),
    ]
    current_balance: RequestUsd | None = Field(
        default=None,
        description="Confirmed balance at the close of D in USD. Null uses the dataset "
        "balance only when it reconciles; otherwise status is balance_unavailable.",
        examples=[None, 1000.0],
    )
    method: Method | None = Field(
        default=None, description="Forecast method; null uses the artifact default."
    )
    payment_date: date | None = Field(
        default=None,
        description="Day the payment is debited, YYYY-MM-DD, from D+1 to D+7: at the start of "
        "that day, before its cashflow. Null debits it right after D closes (same result as "
        "D+1). Other days return 400.",
        examples=[None, "2026-12-03"],
    )

    @field_validator("as_of_date", "payment_date", mode="before")
    @classmethod
    def _calendar_day(cls, value: Any) -> Any:
        if value is None or (isinstance(value, date) and not isinstance(value, datetime)):
            return value
        if isinstance(value, str) and _ISO_DAY.fullmatch(value):
            return value
        raise ValueError("must be a calendar day written as YYYY-MM-DD")


class Reason(BaseModel):
    """Why the status is not `ok`, for example `balance_not_reconciled`."""

    code: str
    message: str


class PaymentInfo(BaseModel):
    """The hypothetical payment and when it is debited."""

    amount_usd: Usd
    timing: PaymentTiming
    date: date  # debit day: payment_date, or D+1 when the request has none
    # Forecast days from the debit day to D+7, debit day included (7 = not deferred).
    days_observed_from_payment_date: Annotated[int, Field(ge=1, le=HORIZON_DAYS)]


class Forecast(BaseModel):
    """Daily net cashflow forecast for D+1..D+7 (null values under insufficient_history)."""

    method: Method
    daily_net_cashflow_usd: DailyUsd | None = None
    total_7d_net_cashflow_usd: Usd | None = None
    observed_history_days: int
    required_history_days: int


class OpeningBalance(BaseModel):
    """Balance at the close of D and where it comes from."""

    value_usd: Usd | None
    source: BalanceSource | None
    negative: bool | None


class Scenario(BaseModel):
    """End-of-day balance projection and shortfall risk of one scenario.

    `*_after_decision` is the balance at the close of D. `*_at_payment_time` is the balance
    right after the debit (point forecast) and the share of paths below 0 at that moment; for
    `no_payment` it is the same moment without the debit. Both pairs match when the payment
    is not deferred.
    """

    balance_after_decision_usd: Usd
    negative_immediately_after_decision: bool
    balance_at_payment_time_usd: Usd
    negative_at_payment_time: bool
    prob_negative_at_payment_time: Probability
    projected_eod_balance_usd: DailyUsd
    projected_any_eod_negative: bool
    prob_any_eod_negative_7d: Probability
    eod_balance_p05_usd: DailyUsd
    eod_balance_p50_usd: DailyUsd
    eod_balance_p95_usd: DailyUsd
    min_eod_balance_7d_p05_usd: Usd
    min_eod_balance_7d_p50_usd: Usd
    min_eod_balance_7d_p95_usd: Usd


class Scenarios(BaseModel):
    """Both scenarios use the same simulated cashflow paths."""

    no_payment: Scenario
    with_payment: Scenario


class RiskChange(BaseModel):
    """Change of the shortfall probability caused by the payment, in percentage points."""

    prob_any_eod_negative_7d_increase_pp: Annotated[
        float, Field(ge=-100, le=100, allow_inf_nan=False)
    ]


class Simulation(BaseModel):
    """How the Monte Carlo risk was produced."""

    n_simulations: int
    seed: int
    sampling: str
    residual_source: str
    residual_pool_start: date
    residual_pool_end: date
    scale_feature: str
    scale_value_usd: Usd
    scale_stratum: int
    n_residual_vectors_in_stratum: int
    event: str


class EvaluationFlags(BaseModel):
    """`false` marks a limitation the UI and AI 2 must state."""

    horizon_validated: bool
    as_of_weekday_evaluated: bool
    forecast_out_of_sample: bool
    risk_residuals_precede_as_of: bool


class PaymentRiskResponse(BaseModel):
    """Result of `assess_payment_risk`, contract `0.2-proposed`."""

    contract_version: str
    status: Status
    reasons: list[Reason]
    account_id: str
    currency: Literal["USD"]
    as_of_date: date
    forecast_dates: Annotated[
        list[date], Field(min_length=HORIZON_DAYS, max_length=HORIZON_DAYS)
    ]
    payment: PaymentInfo
    forecast: Forecast | None
    opening_balance: OpeningBalance
    scenarios: Scenarios | None
    risk_change: RiskChange | None
    simulation: Simulation | None
    evaluation_flags: EvaluationFlags


class EngineInfo(BaseModel):
    """What the loaded engine serves; the UI uses it for defaults and date limits."""

    contract_version: str
    currency: Literal["USD"]
    data_end_date: date
    default_method: Method
    methods: list[Method]
    horizon_days: int


class Health(BaseModel):
    """Liveness: the process is up and the engine was loaded at startup."""

    status: Literal["ok"]


class ErrorDetail(BaseModel):
    """One invalid field of a request."""

    field: str | None
    message: str


class ErrorBody(BaseModel):
    """Machine-readable error code and a short message."""

    code: str
    message: str
    details: list[ErrorDetail] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    """Body of every 4xx/5xx response."""

    error: ErrorBody
