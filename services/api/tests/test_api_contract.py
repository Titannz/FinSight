"""HTTP contract of the API with a fake engine; needs no data, so it also runs in CI."""

import copy
import json
import math
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from finsight_api.app import create_app
from finsight_api.schemas import (
    API_CONTRACT_VERSION,
    HORIZON_DAYS,
    METHODS,
    PAYMENT_TIMINGS,
    STATUSES,
    PaymentRiskResponse,
)
from finsight_api.settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_FIXTURES = REPO_ROOT / "frontend" / "src" / "__tests__" / "fixtures"
SAMPLES_DIR = REPO_ROOT / "services" / "api" / "samples"
URL = "/v1/payment-risk"
VALID = {"account_id": "A00000181", "as_of_date": "2026-11-29", "payment_amount": 500.0}
# Written by AI 1's scripts/export_contract_fixtures.py: J-5, and J-5 paid on 2026-12-03.
ENGINE_FIXTURES = ("ok_full.json", "ok_full_payment_date.json")


def parse_strict(text: str) -> Any:
    """`json.loads` that fails on NaN/Infinity, which browsers cannot parse."""

    def reject(token: str) -> None:
        raise AssertionError(f"non-standard JSON constant {token}")

    return json.loads(text, parse_constant=reject)


class FakeEngine:
    """Returns the recorded sample named by `account_id` (default `ok`), or misbehaves."""

    def __init__(self, samples: dict[str, dict[str, Any]]) -> None:
        self.samples = samples
        self.calls: list[dict[str, Any]] = []

    def info(self) -> dict[str, Any]:
        return {
            "contract_version": API_CONTRACT_VERSION,
            "currency": "USD",
            "data_end_date": date(2026, 11, 29),
            "default_method": "xgboost",
            "methods": list(METHODS),
            "horizon_days": HORIZON_DAYS,
        }

    def assess(self, account_id: str, as_of_date: date, payment_amount: float, *,
               current_balance: float | None = None, method: str | None = None,
               payment_date: date | None = None) -> dict[str, Any]:
        self.calls.append({"account_id": account_id, "as_of_date": as_of_date,
                           "payment_amount": payment_amount,
                           "current_balance": current_balance, "method": method,
                           "payment_date": payment_date})
        if account_id == "raises_value_error":
            raise ValueError("as_of_date is after the last observed day 2026-11-29")
        if account_id == "raises_runtime_error":
            raise RuntimeError("engine bug")
        result = copy.deepcopy(self.samples.get(account_id, self.samples["ok"])["response"])
        if account_id == "returns_nan":
            result["scenarios"]["with_payment"]["prob_any_eod_negative_7d"] = math.nan
        if account_id == "drops_a_field":
            del result["evaluation_flags"]
        if account_id == "engine_omits_keys":  # what the engine returns for short histories
            result = copy.deepcopy(self.samples["insufficient_history"]["response"])
            del result["forecast"]["daily_net_cashflow_usd"]
            del result["forecast"]["total_7d_net_cashflow_usd"]
        return result


@pytest.fixture()
def engine(samples: dict[str, dict[str, Any]]) -> FakeEngine:
    return FakeEngine(samples)


@pytest.fixture()
def client(engine: FakeEngine):
    with TestClient(create_app(engine_factory=lambda: engine, settings=Settings())) as c:
        yield c


@pytest.fixture()
def lenient_client(engine: FakeEngine):
    """Returns 500 responses instead of re-raising server errors into the test."""
    app = create_app(engine_factory=lambda: engine, settings=Settings())
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_samples_cover_every_status_and_match_the_schema(samples) -> None:
    assert {s["response"]["status"] for s in samples.values()} == set(STATUSES)
    for pair in samples.values():
        model = PaymentRiskResponse.model_validate(pair["response"])
        assert model.model_dump(mode="json") == pair["response"]


@pytest.mark.parametrize("case", sorted(p.stem.removeprefix("payment_risk_")
                                        for p in SAMPLES_DIR.glob("payment_risk_*.json")))
def test_every_status_returns_200_unchanged(client, samples, case: str) -> None:
    response = client.post(URL, json={**VALID, "account_id": case})
    assert response.status_code == 200
    assert parse_strict(response.text) == samples[case]["response"]


def test_request_is_parsed_and_forwarded(client, engine) -> None:
    body = {"account_id": "  A00000181 ", "as_of_date": "2026-11-29", "payment_amount": 500,
            "current_balance": -12.5, "method": "mean_4_same_weekday",
            "payment_date": "2026-12-03"}
    assert client.post(URL, json=body).status_code == 200
    assert engine.calls == [{"account_id": "A00000181", "as_of_date": date(2026, 11, 29),
                             "payment_amount": 500.0, "current_balance": -12.5,
                             "method": "mean_4_same_weekday",
                             "payment_date": date(2026, 12, 3)}]
    for request in (VALID, {**VALID, "current_balance": None, "method": None,
                            "payment_date": None}):
        assert client.post(URL, json=request).status_code == 200
        assert engine.calls[-1]["current_balance"] is None
        assert engine.calls[-1]["method"] is None
        assert engine.calls[-1]["payment_date"] is None


def test_engine_fixtures_pass_through_unchanged() -> None:
    """AI 1's real-engine outputs (scripts/export_contract_fixtures.py) keep every field.

    Runs without data, so CI fails as soon as the engine contract gains a field the API
    schema does not have yet.
    """
    for name in ENGINE_FIXTURES:
        raw = json.loads((REPO_ROOT / "tests" / "fixtures" / name).read_text("utf-8"))
        assert PaymentRiskResponse.model_validate(raw).model_dump(mode="json") == raw, name


def test_keys_the_engine_omits_are_null(client) -> None:
    forecast = client.post(URL, json={**VALID, "account_id": "engine_omits_keys"}).json()[
        "forecast"]
    assert forecast["daily_net_cashflow_usd"] is None
    assert forecast["total_7d_net_cashflow_usd"] is None


def test_engine_value_error_is_400(client) -> None:
    response = client.post(URL, json={**VALID, "account_id": "raises_value_error"})
    assert response.status_code == 400
    assert response.json() == {"error": {
        "code": "invalid_request",
        "message": "as_of_date is after the last observed day 2026-11-29",
        "details": [],
    }}


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"account_id": "   "}, "account_id"),
        ({"account_id": "A" * 65}, "account_id"),
        ({"account_id": 181}, "account_id"),
        ({"as_of_date": "29/11/2026"}, "as_of_date"),
        ({"as_of_date": "2026-11-29T00:00:00"}, "as_of_date"),
        ({"as_of_date": 1764374400}, "as_of_date"),
        ({"as_of_date": "2026-02-30"}, "as_of_date"),
        ({"as_of_date": None}, "as_of_date"),
        ({"payment_date": "03/12/2026"}, "payment_date"),
        ({"payment_date": "2026-12-03T09:00:00"}, "payment_date"),
        ({"payment_date": 20261203}, "payment_date"),
        ({"payment_date": "2026-02-30"}, "payment_date"),
        ({"payment_amount": -0.01}, "payment_amount"),
        ({"payment_amount": "500"}, "payment_amount"),
        ({"payment_amount": True}, "payment_amount"),
        ({"payment_amount": 1e13}, "payment_amount"),
        ({"payment_amount": None}, "payment_amount"),
        ({"current_balance": "1000"}, "current_balance"),
        ({"method": "prophet"}, "method"),
        ({"paymentAmount": 500}, "paymentAmount"),
    ],
)
def test_invalid_fields_are_400_and_never_reach_the_engine(client, engine, change,
                                                           field: str) -> None:
    response = client.post(URL, json={**VALID, **change})
    assert response.status_code == 400
    error = parse_strict(response.text)["error"]
    assert error["code"] == "invalid_request"
    assert field in [d["field"] for d in error["details"]]
    assert engine.calls == []


@pytest.mark.parametrize("missing", sorted(VALID))
def test_missing_required_field_is_400(client, missing: str) -> None:
    body = {k: v for k, v in VALID.items() if k != missing}
    response = client.post(URL, json=body)
    assert response.status_code == 400
    assert missing in [d["field"] for d in response.json()["error"]["details"]]


@pytest.mark.parametrize("raw", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_numbers_are_400(client, raw: str) -> None:
    content = ('{"account_id": "A00000181", "as_of_date": "2026-11-29", '
               f'"payment_amount": {raw}}}')
    response = client.post(URL, content=content, headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    assert parse_strict(response.text)["error"]["details"][0]["field"] == "payment_amount"


def test_malformed_json_is_400(client) -> None:
    response = client.post(URL, content="{", headers={"Content-Type": "application/json"})
    assert response.status_code == 400
    assert response.json()["error"]["details"][0]["field"] is None


@pytest.mark.parametrize("case", ["returns_nan", "drops_a_field", "raises_runtime_error"])
def test_engine_faults_are_500_with_a_json_body(lenient_client, case: str) -> None:
    response = lenient_client.post(URL, json={**VALID, "account_id": case})
    assert response.status_code == 500
    assert parse_strict(response.text) == {"error": {
        "code": "internal_error", "message": "Internal server error", "details": []}}


def test_meta_and_health(client) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/v1/meta").json() == {
        "contract_version": API_CONTRACT_VERSION,
        "currency": "USD",
        "data_end_date": "2026-11-29",
        "default_method": "xgboost",
        "methods": list(METHODS),
        "horizon_days": HORIZON_DAYS,
    }


def test_unknown_route_and_wrong_method_use_the_error_shape(client) -> None:
    missing = client.get("/v1/unknown")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    wrong = client.get(URL)
    assert wrong.status_code == 405
    assert wrong.json()["error"]["code"] == "method_not_allowed"
    assert "POST" in wrong.headers["allow"]


def test_cors_is_off_by_default_and_follows_settings(engine) -> None:
    origin = "http://localhost:4173"
    with TestClient(create_app(engine_factory=lambda: engine, settings=Settings())) as c:
        response = c.post(URL, json=VALID, headers={"Origin": origin})
        assert "access-control-allow-origin" not in response.headers
    allowed = Settings(cors_origins=(origin,))
    with TestClient(create_app(engine_factory=lambda: engine, settings=allowed)) as c:
        preflight = c.options(URL, headers={"Origin": origin,
                                            "Access-Control-Request-Method": "POST",
                                            "Access-Control-Request-Headers": "content-type"})
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == origin
        other = c.options(URL, headers={"Origin": "https://evil.example",
                                        "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in other.headers


def test_settings_read_cors_origins_from_env() -> None:
    env = {"FINSIGHT_API_CORS_ORIGINS": " http://a.example/ , ,https://b.example"}
    assert Settings.from_env(env).cors_origins == ("http://a.example", "https://b.example")
    assert Settings.from_env({}).cors_origins == ()


def test_openapi_documents_400_instead_of_422(client) -> None:
    schema = client.get("/openapi.json").json()
    responses = schema["paths"][URL]["post"]["responses"]
    assert {"200", "400", "500"} <= set(responses)
    assert "422" not in responses
    assert "HTTPValidationError" not in schema["components"]["schemas"]


def test_schema_constants_match_the_engine() -> None:
    from predictive_ai.forecasting import cashflow
    from predictive_ai.models import baseline

    assert cashflow.RISK_CONTRACT_VERSION == API_CONTRACT_VERSION
    assert tuple(cashflow.FORECAST_METHODS) == METHODS
    assert cashflow.VALIDATED_HORIZON_DAYS == HORIZON_DAYS
    known = {baseline.STATUS_OK, baseline.STATUS_INSUFFICIENT_HISTORY,
             cashflow.STATUS_BALANCE_UNAVAILABLE}
    assert known <= set(STATUSES)
    assert (cashflow.PAYMENT_TIMING, cashflow.PAYMENT_TIMING_DEFERRED) == PAYMENT_TIMINGS


def test_frontend_fixtures_are_copies_of_the_samples() -> None:
    samples = {p.name: p.read_bytes() for p in SAMPLES_DIR.glob("payment_risk_*.json")}
    fixtures = {p.name: p.read_bytes() for p in FRONTEND_FIXTURES.glob("payment_risk_*.json")}
    assert fixtures == samples, "run services/api/scripts/export_samples.py"
