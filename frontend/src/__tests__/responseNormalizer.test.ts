import { describe, expect, it } from 'vitest'
import { ApiError } from '../services/apiClient'
import { normalizeEngineInfo, normalizePaymentRisk } from '../services/responseNormalizer'
import artifact from './fixtures/payment_risk_artifact_unavailable.json'
import noBalance from './fixtures/payment_risk_balance_unavailable.json'
import short from './fixtures/payment_risk_insufficient_history.json'
import ok from './fixtures/payment_risk_ok.json'
import okCaller from './fixtures/payment_risk_ok_caller_balance.json'

/** Fixtures are mutated freely to build invalid payloads. */
type Mutable = any

function invalid(mutate: (body: Mutable) => void): () => unknown {
  const body: Mutable = structuredClone(ok.response)
  mutate(body)
  return () => normalizePaymentRisk(body)
}

describe('normalizePaymentRisk', () => {
  it('maps the ok sample from snake_case to camelCase', () => {
    const a = normalizePaymentRisk(ok.response)
    expect(a.status).toBe('ok')
    expect(a.accountId).toBe('A00000181')
    expect(a.asOfDate).toBe('2026-11-29')
    expect(a.forecastDates).toHaveLength(7)
    expect(a.paymentAmountUsd).toBe(500)
    expect(a.openingBalance).toEqual({
      valueUsd: 1284.81,
      source: 'dataset_reconciled_eod',
      negative: false,
    })
    expect(a.forecast?.dailyNetCashflowUsd).toEqual(ok.response.forecast.daily_net_cashflow_usd)
    expect(a.forecast?.total7dNetCashflowUsd).toBe(18.36)
    const paid = ok.response.scenarios.with_payment
    expect(a.scenarios?.withPayment).toMatchObject({
      balanceAfterDecisionUsd: paid.balance_after_decision_usd,
      probAnyEodNegative7d: paid.prob_any_eod_negative_7d,
      eodBalanceP05Usd: paid.eod_balance_p05_usd,
      minEodBalance7dP05Usd: paid.min_eod_balance_7d_p05_usd,
    })
    expect(a.riskIncreasePp).toBe(ok.response.risk_change.prob_any_eod_negative_7d_increase_pp)
    expect(a.simulation).toEqual({
      nSimulations: 1000,
      seed: 42,
      residualPoolStart: '2026-10-05',
      residualPoolEnd: '2026-11-01',
    })
    expect(a.flags).toEqual({
      horizonValidated: true,
      asOfWeekdayEvaluated: true,
      forecastOutOfSample: true,
      riskResidualsPrecedeAsOf: true,
    })
  })

  it('accepts every recorded status', () => {
    expect(normalizePaymentRisk(okCaller.response).openingBalance.source).toBe('caller')
    const shortResult = normalizePaymentRisk(short.response)
    expect(shortResult.status).toBe('insufficient_history')
    expect(shortResult.forecast).toMatchObject({
      dailyNetCashflowUsd: null,
      observedHistoryDays: 2,
      requiredHistoryDays: 28,
    })
    expect(shortResult.scenarios).toBeNull()
    const noBalanceResult = normalizePaymentRisk(noBalance.response)
    expect(noBalanceResult.status).toBe('balance_unavailable')
    expect(noBalanceResult.forecast?.dailyNetCashflowUsd).toHaveLength(7)
    expect(noBalanceResult.openingBalance.valueUsd).toBeNull()
    expect(noBalanceResult.riskIncreasePp).toBeNull()
    const artifactResult = normalizePaymentRisk(artifact.response)
    expect(artifactResult.status).toBe('artifact_unavailable')
    expect(artifactResult.forecast).toBeNull()
    expect(artifactResult.reasons[0]?.code).toBe('forecast_not_available_as_of')
  })

  it('also reads keys that the engine omits for short histories', () => {
    const body: Mutable = structuredClone(short.response)
    delete body.forecast.daily_net_cashflow_usd
    delete body.forecast.total_7d_net_cashflow_usd
    expect(normalizePaymentRisk(body).forecast?.total7dNetCashflowUsd).toBeNull()
  })

  it.each([
    ['unknown status', (b: Mutable) => (b.status = 'maybe')],
    ['six forecast days', (b: Mutable) => b.forecast_dates.pop()],
    ['probability above 1', (b: Mutable) => (b.scenarios.with_payment.prob_any_eod_negative_7d = 1.5)],
    ['NaN sent as text', (b: Mutable) => (b.scenarios.no_payment.eod_balance_p05_usd[3] = 'NaN')],
    ['missing flags', (b: Mutable) => delete b.evaluation_flags],
    ['ok without scenarios', (b: Mutable) => (b.scenarios = null)],
    ['unknown balance source', (b: Mutable) => (b.opening_balance.source = 'guess')],
    ['date with time', (b: Mutable) => (b.as_of_date = '2026-11-29T00:00:00')],
  ])('rejects %s as invalid_response', (_, mutate) => {
    expect(invalid(mutate)).toThrow(ApiError)
    try {
      invalid(mutate)()
    } catch (error) {
      expect((error as ApiError).kind).toBe('invalid_response')
    }
  })

  it('rejects non-objects without crashing', () => {
    for (const body of [null, 'ok', 42, []]) expect(() => normalizePaymentRisk(body)).toThrow(ApiError)
  })
})

describe('normalizeEngineInfo', () => {
  it('maps GET /v1/meta', () => {
    expect(
      normalizeEngineInfo({
        contract_version: '0.2-proposed',
        currency: 'USD',
        data_end_date: '2026-11-29',
        default_method: 'xgboost',
        methods: ['xgboost', 'mean_4_same_weekday', 'last_week_same_weekday'],
        horizon_days: 7,
      }),
    ).toEqual({
      contractVersion: '0.2-proposed',
      currency: 'USD',
      dataEndDate: '2026-11-29',
      defaultMethod: 'xgboost',
      methods: ['xgboost', 'mean_4_same_weekday', 'last_week_same_weekday'],
      horizonDays: 7,
    })
  })

  it('rejects a body without data_end_date', () => {
    expect(() => normalizeEngineInfo({ contract_version: '0.2-proposed' })).toThrow(ApiError)
  })
})
