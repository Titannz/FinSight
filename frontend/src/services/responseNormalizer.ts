/**
 * Validates API JSON and maps it from snake_case DTOs to the camelCase domain types.
 * Any shape the UI cannot render safely becomes `ApiError('invalid_response')` instead of a
 * crash or a wrong number on screen.
 */

import { RISK_STATUSES } from '../models/types'
import type {
  BalanceSource,
  EngineInfo,
  EvaluationFlags,
  Forecast,
  RiskAssessment,
  RiskStatus,
  Scenario,
  Simulation,
} from '../models/types'
import { ApiError } from './apiClient'

export const HORIZON_DAYS = 7
const BALANCE_SOURCES: readonly string[] = ['caller', 'dataset_reconciled_eod']
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/

type Json = Record<string, unknown>

class ShapeError extends Error {}

function fail(path: string, expected: string): never {
  throw new ShapeError(`${path}: expected ${expected}`)
}

function record(value: unknown, path: string): Json {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) fail(path, 'an object')
  return value as Json
}

function num(value: unknown, path: string): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) fail(path, 'a finite number')
  return value
}

function int(value: unknown, path: string): number {
  const n = num(value, path)
  if (!Number.isInteger(n)) fail(path, 'an integer')
  return n
}

function numOrNull(value: unknown, path: string): number | null {
  return value === null ? null : num(value, path)
}

function str(value: unknown, path: string): string {
  if (typeof value !== 'string') fail(path, 'a string')
  return value
}

function bool(value: unknown, path: string): boolean {
  if (typeof value !== 'boolean') fail(path, 'a boolean')
  return value
}

function boolOrNull(value: unknown, path: string): boolean | null {
  return value === null ? null : bool(value, path)
}

function day(value: unknown, path: string): string {
  const text = str(value, path)
  if (!ISO_DAY.test(text)) fail(path, 'a YYYY-MM-DD day')
  return text
}

function list(value: unknown, path: string, length: number): unknown[] {
  if (!Array.isArray(value) || value.length !== length) fail(path, `a list of ${length} items`)
  return value
}

function numbers(value: unknown, path: string): number[] {
  return list(value, path, HORIZON_DAYS).map((v, i) => num(v, `${path}[${i}]`))
}

function forecast(value: unknown): Forecast | null {
  if (value === null) return null
  const f = record(value, 'forecast')
  const daily = f.daily_net_cashflow_usd ?? null
  return {
    method: str(f.method, 'forecast.method'),
    dailyNetCashflowUsd: daily === null ? null : numbers(daily, 'forecast.daily_net_cashflow_usd'),
    total7dNetCashflowUsd: numOrNull(
      f.total_7d_net_cashflow_usd ?? null,
      'forecast.total_7d_net_cashflow_usd',
    ),
    observedHistoryDays: int(f.observed_history_days, 'forecast.observed_history_days'),
    requiredHistoryDays: int(f.required_history_days, 'forecast.required_history_days'),
  }
}

function probability(value: unknown, path: string): number {
  const p = num(value, path)
  if (p < 0 || p > 1) fail(path, 'a probability in [0, 1]')
  return p
}

function scenario(value: unknown, path: string): Scenario {
  const s = record(value, path)
  return {
    balanceAfterDecisionUsd: num(s.balance_after_decision_usd, `${path}.balance_after_decision_usd`),
    negativeImmediatelyAfterDecision: bool(
      s.negative_immediately_after_decision,
      `${path}.negative_immediately_after_decision`,
    ),
    projectedEodBalanceUsd: numbers(s.projected_eod_balance_usd, `${path}.projected_eod_balance_usd`),
    projectedAnyEodNegative: bool(s.projected_any_eod_negative, `${path}.projected_any_eod_negative`),
    probAnyEodNegative7d: probability(s.prob_any_eod_negative_7d, `${path}.prob_any_eod_negative_7d`),
    eodBalanceP05Usd: numbers(s.eod_balance_p05_usd, `${path}.eod_balance_p05_usd`),
    eodBalanceP50Usd: numbers(s.eod_balance_p50_usd, `${path}.eod_balance_p50_usd`),
    eodBalanceP95Usd: numbers(s.eod_balance_p95_usd, `${path}.eod_balance_p95_usd`),
    minEodBalance7dP05Usd: num(s.min_eod_balance_7d_p05_usd, `${path}.min_eod_balance_7d_p05_usd`),
    minEodBalance7dP50Usd: num(s.min_eod_balance_7d_p50_usd, `${path}.min_eod_balance_7d_p50_usd`),
    minEodBalance7dP95Usd: num(s.min_eod_balance_7d_p95_usd, `${path}.min_eod_balance_7d_p95_usd`),
  }
}

function simulation(value: unknown): Simulation | null {
  if (value === null) return null
  const s = record(value, 'simulation')
  return {
    nSimulations: int(s.n_simulations, 'simulation.n_simulations'),
    seed: int(s.seed, 'simulation.seed'),
    residualPoolStart: day(s.residual_pool_start, 'simulation.residual_pool_start'),
    residualPoolEnd: day(s.residual_pool_end, 'simulation.residual_pool_end'),
  }
}

function flags(value: unknown): EvaluationFlags {
  const f = record(value, 'evaluation_flags')
  return {
    horizonValidated: bool(f.horizon_validated, 'evaluation_flags.horizon_validated'),
    asOfWeekdayEvaluated: bool(f.as_of_weekday_evaluated, 'evaluation_flags.as_of_weekday_evaluated'),
    forecastOutOfSample: bool(f.forecast_out_of_sample, 'evaluation_flags.forecast_out_of_sample'),
    riskResidualsPrecedeAsOf: bool(
      f.risk_residuals_precede_as_of,
      'evaluation_flags.risk_residuals_precede_as_of',
    ),
  }
}

function convert<T>(build: () => T): T {
  try {
    return build()
  } catch (error) {
    if (error instanceof ShapeError) throw new ApiError('invalid_response', error.message)
    throw error
  }
}

/** Body of `POST /v1/payment-risk` -> `RiskAssessment`. */
export function normalizePaymentRisk(payload: unknown): RiskAssessment {
  return convert(() => {
    const r = record(payload, 'response')
    const status = str(r.status, 'status')
    if (!(RISK_STATUSES as readonly string[]).includes(status))
      fail('status', `one of ${RISK_STATUSES.join(', ')}`)
    const opening = record(r.opening_balance, 'opening_balance')
    const source = opening.source === null ? null : str(opening.source, 'opening_balance.source')
    if (source !== null && !BALANCE_SOURCES.includes(source))
      fail('opening_balance.source', BALANCE_SOURCES.join(' or '))
    const scenarios =
      r.scenarios === null
        ? null
        : {
            noPayment: scenario(record(r.scenarios, 'scenarios').no_payment, 'scenarios.no_payment'),
            withPayment: scenario(
              record(r.scenarios, 'scenarios').with_payment,
              'scenarios.with_payment',
            ),
          }
    const riskChange = r.risk_change === null ? null : record(r.risk_change, 'risk_change')
    const result: RiskAssessment = {
      contractVersion: str(r.contract_version, 'contract_version'),
      status: status as RiskStatus,
      reasons: (Array.isArray(r.reasons) ? r.reasons : fail('reasons', 'a list')).map((x, i) => {
        const reason = record(x, `reasons[${i}]`)
        return { code: str(reason.code, `reasons[${i}].code`), message: str(reason.message, `reasons[${i}].message`) }
      }),
      accountId: str(r.account_id, 'account_id'),
      currency: str(r.currency, 'currency'),
      asOfDate: day(r.as_of_date, 'as_of_date'),
      forecastDates: list(r.forecast_dates, 'forecast_dates', HORIZON_DAYS).map((d, i) =>
        day(d, `forecast_dates[${i}]`),
      ),
      paymentAmountUsd: num(record(r.payment, 'payment').amount_usd, 'payment.amount_usd'),
      forecast: forecast(r.forecast),
      openingBalance: {
        valueUsd: numOrNull(opening.value_usd, 'opening_balance.value_usd'),
        source: source as BalanceSource | null,
        negative: boolOrNull(opening.negative, 'opening_balance.negative'),
      },
      scenarios,
      riskIncreasePp:
        riskChange === null
          ? null
          : num(
              riskChange.prob_any_eod_negative_7d_increase_pp,
              'risk_change.prob_any_eod_negative_7d_increase_pp',
            ),
      simulation: simulation(r.simulation),
      flags: flags(r.evaluation_flags),
    }
    if (result.status === 'ok' && (!result.scenarios || !result.forecast?.dailyNetCashflowUsd))
      fail('scenarios', 'scenarios and a daily forecast when status is ok')
    if (result.status === 'balance_unavailable' && !result.forecast?.dailyNetCashflowUsd)
      fail('forecast', 'a daily forecast when status is balance_unavailable')
    return result
  })
}

/** Body of `GET /v1/meta` -> `EngineInfo`. */
export function normalizeEngineInfo(payload: unknown): EngineInfo {
  return convert(() => {
    const r = record(payload, 'meta')
    const methods = Array.isArray(r.methods) ? r.methods : fail('methods', 'a list')
    return {
      contractVersion: str(r.contract_version, 'contract_version'),
      currency: str(r.currency, 'currency'),
      dataEndDate: day(r.data_end_date, 'data_end_date'),
      defaultMethod: str(r.default_method, 'default_method'),
      methods: methods.map((m, i) => str(m, `methods[${i}]`)),
      horizonDays: int(r.horizon_days, 'horizon_days'),
    }
  })
}
