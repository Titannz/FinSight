"""FastAPI application: `POST /v1/payment-risk`, `GET /v1/meta` and `GET /healthz`.

The risk context (panel, balances, CPU model, residual pool) is loaded once at startup.
Invalid requests, including every `ValueError` raised by `assess_payment_risk`, return HTTP 400.
Data limitations are not errors: they return HTTP 200 with `status` and `reasons`.
"""

import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from finsight_api import __version__
from finsight_api.engine import PredictiveAiEngine, RiskEngine
from finsight_api.schemas import (
    EngineInfo,
    ErrorResponse,
    Health,
    PaymentRiskRequest,
    PaymentRiskResponse,
)
from finsight_api.settings import Settings

logger = logging.getLogger("finsight_api")

SERVER_ERROR: dict[int | str, dict[str, Any]] = {
    500: {"model": ErrorResponse, "description": "Unexpected server error"},
}
ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: {"model": ErrorResponse, "description": "Invalid request (schema or engine ValueError)"},
    **SERVER_ERROR,
}
HTTP_ERROR_CODES = {404: "not_found", 405: "method_not_allowed"}


class InvalidRequestError(Exception):
    """A request that `assess_payment_risk` rejected with `ValueError`."""


def _error(
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "details": details or []}}
    return JSONResponse(status_code=status_code, content=body, headers=headers)


def _validation_details(exc: RequestValidationError) -> list[dict[str, Any]]:
    """Field and message of each error; input values are dropped (they may be NaN)."""
    details = []
    for err in exc.errors():
        loc = list(err.get("loc", ()))
        if loc and loc[0] == "body":
            loc = loc[1:]
        field = None if err.get("type") == "json_invalid" else ".".join(map(str, loc)) or None
        details.append({"field": field, "message": str(err.get("msg", "Invalid value"))})
    return details


def _install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def _on_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _error(400, "invalid_request", "Request validation failed",
                      _validation_details(exc))

    @app.exception_handler(InvalidRequestError)
    async def _on_invalid_request(_: Request, exc: InvalidRequestError) -> JSONResponse:
        return _error(400, "invalid_request", str(exc))

    @app.exception_handler(StarletteHTTPException)
    async def _on_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = HTTP_ERROR_CODES.get(exc.status_code, "http_error")
        return _error(exc.status_code, code, str(exc.detail), headers=exc.headers)

    @app.exception_handler(Exception)
    async def _on_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        # Starlette re-raises after this response, so the server still logs the traceback.
        return _error(500, "internal_error", "Internal server error")


def _openapi_without_422(app: FastAPI) -> Callable[[], dict[str, Any]]:
    """OpenAPI schema that documents validation errors as 400, as the handlers return."""
    default_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            schema = default_openapi()  # FastAPI caches it in app.openapi_schema
            for path in schema.get("paths", {}).values():
                for operation in path.values():
                    operation.get("responses", {}).pop("422", None)
            for name in ("HTTPValidationError", "ValidationError"):
                schema.get("components", {}).get("schemas", {}).pop(name, None)
        return app.openapi_schema

    return openapi


def _engine(request: Request) -> RiskEngine:
    return request.app.state.engine


def create_app(
    engine_factory: Callable[[], RiskEngine] | None = None,
    settings: Settings | None = None,
) -> FastAPI:
    """Build the API. `engine_factory` runs once at startup (default: load the real engine)."""
    settings = Settings.from_env() if settings is None else settings
    load_engine = PredictiveAiEngine.load if engine_factory is None else engine_factory

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        started = time.perf_counter()
        try:
            app.state.engine = load_engine()
        except Exception:
            logger.error(
                "Could not load the risk engine. Generate data/processed and "
                "artifacts/models/cashflow_forecaster with scripts/build_features.py and "
                "scripts/train_cashflow_model.py first."
            )
            raise
        info = app.state.engine.info()
        logger.info(
            "Risk engine ready in %.2f s (contract %s, data until %s, default method %s)",
            time.perf_counter() - started,
            info["contract_version"],
            info["data_end_date"],
            info["default_method"],
        )
        yield

    app = FastAPI(
        title="FinSight Payment Risk API",
        version=__version__,
        summary="Shortfall risk of a payment over the next 7 days (contract 0.2-proposed).",
        lifespan=lifespan,
    )
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
        )
    _install_error_handlers(app)
    app.openapi = _openapi_without_422(app)  # type: ignore[method-assign]

    @app.get("/healthz", response_model=Health, tags=["ops"])
    def healthz() -> dict[str, str]:
        """Liveness check; the engine is loaded before the server accepts requests."""
        return {"status": "ok"}

    @app.get("/v1/meta", response_model=EngineInfo, responses=SERVER_ERROR,
             tags=["payment-risk"])
    def meta(request: Request) -> dict[str, Any]:
        """Contract version, last observed day (latest allowed `as_of_date`) and methods."""
        return _engine(request).info()

    @app.post("/v1/payment-risk", response_model=PaymentRiskResponse,
              responses=ERROR_RESPONSES, tags=["payment-risk"])
    def payment_risk(body: PaymentRiskRequest, request: Request) -> dict[str, Any]:
        """Forecast D+1..D+7 and compare the shortfall risk without and with the payment.

        The payment is debited right after D closes, or at the start of `payment_date`.
        """
        engine = _engine(request)
        try:
            return engine.assess(
                body.account_id,
                body.as_of_date,
                body.payment_amount,
                current_balance=body.current_balance,
                method=body.method,
                payment_date=body.payment_date,
            )
        except ValueError as exc:
            raise InvalidRequestError(str(exc)) from exc

    return app


app = create_app()
