import { describe, expect, it } from 'vitest'
import { DEMO_SCENARIOS, EMPTY_FORM, parseDecimal, scenarioForm, validateForm } from '../models/formModel'
import {
  formatDate,
  formatPercentagePoints,
  formatProbability,
  formatSignedUsd,
  formatUsd,
  isCalendarDay,
  weekdayName,
} from '../models/formatters'
import {
  buildBalanceChart,
  buildCaveats,
  buildForecastRows,
  buildRiskSummary,
  buildStatusNotice,
  describeFailure,
  describeOpeningBalance,
  describeRequest,
  forecastTotal,
} from '../models/riskViewModel'
import { normalizePaymentRisk } from '../services/responseNormalizer'
import artifact from './fixtures/payment_risk_artifact_unavailable.json'
import noBalance from './fixtures/payment_risk_balance_unavailable.json'
import short from './fixtures/payment_risk_insufficient_history.json'
import ok from './fixtures/payment_risk_ok.json'
import okCaller from './fixtures/payment_risk_ok_caller_balance.json'

const okResult = normalizePaymentRisk(ok.response)
const shortResult = normalizePaymentRisk(short.response)
const noBalanceResult = normalizePaymentRisk(noBalance.response)
const artifactResult = normalizePaymentRisk(artifact.response)

describe('formatters', () => {
  it('formats USD the Vietnamese way with a true minus sign', () => {
    expect(formatUsd(1284.81)).toBe('1.284,81 USD')
    expect(formatUsd(-6.41)).toBe('\u22126,41 USD')
    expect(formatUsd(-0.001)).toBe('0,00 USD')
    expect(formatSignedUsd(18.36)).toBe('+18,36 USD')
    expect(formatSignedUsd(-391.65)).toBe('\u2212391,65 USD')
  })

  it('formats probabilities, percentage points and days', () => {
    expect(formatProbability(0)).toBe('0%')
    expect(formatProbability(0.063)).toBe('6,3%')
    expect(formatProbability(0.0004)).toBe('<0,1%')
    expect(formatProbability(1)).toBe('100%')
    expect(formatPercentagePoints(6.3)).toBe('+6,3 điểm %')
    expect(formatPercentagePoints(0)).toBe('0 điểm %')
    expect(formatDate('2026-11-29')).toBe('29/11/2026')
    expect(weekdayName('2026-11-29')).toBe('Chủ nhật')
    expect(isCalendarDay('2026-02-30')).toBe(false)
    expect(isCalendarDay('2026-11-29')).toBe(true)
  })
})

describe('validateForm', () => {
  const j5 = scenarioForm(DEMO_SCENARIOS[0]!, '2026-11-29')

  it('builds the request of the J-5 scenario without a balance', () => {
    expect(validateForm(j5, '2026-11-29')).toEqual({
      request: { account_id: 'A00000181', as_of_date: '2026-11-29', payment_amount: 500 },
      errors: {},
    })
  })

  it('sends a caller balance, including negative ones', () => {
    const { request } = validateForm({ ...j5, currentBalance: '-50.5' }, '2026-11-29')
    expect(request?.current_balance).toBe(-50.5)
  })

  it('reports every invalid field and builds no request', () => {
    const { request, errors } = validateForm(
      { accountId: ' ', asOfDate: '2026-12-01', paymentAmount: '-1', currentBalance: 'abc' },
      '2026-11-29',
    )
    expect(request).toBeNull()
    expect(errors).toEqual({
      accountId: 'Nhập mã tài khoản.',
      asOfDate: 'Dữ liệu chỉ có đến 29/11/2026.',
      paymentAmount: 'Số tiền không được âm.',
      currentBalance: 'Số dư phải là một số, ví dụ 1000 hoặc -50.',
    })
    expect(validateForm(EMPTY_FORM, null).errors).toMatchObject({
      asOfDate: 'Chọn ngày quyết định D.',
      paymentAmount: 'Nhập số tiền định chi.',
    })
  })

  it('accepts decimal commas and rejects other number syntaxes', () => {
    expect(parseDecimal('120,5')).toBe(120.5)
    for (const text of ['0x10', '1e3', '5 USD', '']) expect(parseDecimal(text)).toBeNaN()
  })
})

describe('status notices', () => {
  it('ok tells what was computed', () => {
    const notice = buildStatusNotice(okResult)
    expect(notice).toMatchObject({ status: 'ok', tone: 'success', action: null })
    expect(notice.message).toContain('30/11/2026 đến 06/12/2026')
    expect(notice.message).toContain('1.000 kịch bản')
  })

  it('insufficient_history gives the history counts', () => {
    const notice = buildStatusNotice(shortResult)
    expect(notice).toMatchObject({ tone: 'warning', title: 'Chưa đủ lịch sử giao dịch' })
    expect(notice.message).toContain('2 ngày lịch sử')
    expect(notice.message).toContain('ít nhất 28 ngày')
  })

  it('balance_unavailable asks for the balance', () => {
    const notice = buildStatusNotice(noBalanceResult)
    expect(notice).toMatchObject({ tone: 'warning', action: 'enter_balance' })
    expect(notice.message).toContain('lệch với tổng các giao dịch')
    expect(notice.message).toContain('Nhập số dư cuối ngày 29/11/2026')
  })

  it('artifact_unavailable points to a later day', () => {
    const notice = buildStatusNotice(artifactResult)
    expect(notice).toMatchObject({
      tone: 'warning',
      title: 'Mô hình chưa dùng được cho ngày này',
      action: 'pick_later_date',
    })
  })
})

describe('result view', () => {
  it('summarizes the J-5 risk exactly as returned', () => {
    expect(buildRiskSummary(okResult)).toMatchObject({
      probNoPayment: formatProbability(ok.response.scenarios.no_payment.prob_any_eod_negative_7d),
      probWithPayment: '6,3%',
      increase: '+6,3 điểm %',
      increaseDirection: 'up',
      balanceAfterPayment: '784,81 USD',
      negativeAfterPayment: false,
      minP05WithPayment: formatUsd(ok.response.scenarios.with_payment.min_eod_balance_7d_p05_usd),
    })
    expect(buildRiskSummary(noBalanceResult)).toBeNull()
    expect(describeRequest(okResult)).toBe('A00000181 · D = 29/11/2026 (Chủ nhật) · chi 500,00 USD')
    expect(describeOpeningBalance(okResult)).toBe('1.284,81 USD (từ dữ liệu, đã đối soát)')
    expect(describeOpeningBalance(normalizePaymentRisk(okCaller.response))).toBe(
      '1.000,00 USD (do bạn nhập)',
    )
    expect(describeOpeningBalance(noBalanceResult)).toBeNull()
  })

  it('charts day D plus seven forecast days for both scenarios', () => {
    const points = buildBalanceChart(okResult)
    const no = ok.response.scenarios.no_payment
    const paid = ok.response.scenarios.with_payment
    expect(points).toHaveLength(8)
    expect(points[0]).toMatchObject({
      label: '29/11 (D)',
      noPayment: 1284.81,
      withPayment: 784.81,
      withPaymentBand: [784.81, 784.81],
    })
    expect(points[7]).toMatchObject({
      date: '2026-12-06',
      noPayment: no.projected_eod_balance_usd[6],
      withPayment: paid.projected_eod_balance_usd[6],
      withPaymentBand: [paid.eod_balance_p05_usd[6], paid.eod_balance_p95_usd[6]],
    })
    expect(buildBalanceChart(noBalanceResult)).toEqual([])
  })

  it('lists the daily forecast, with balances only when the risk exists', () => {
    const rows = buildForecastRows(okResult)
    expect(rows).toHaveLength(7)
    expect(rows[0]).toMatchObject({ label: '30/11 · Thứ hai', netCashflow: '+29,17 USD' })
    expect(rows[0]?.withPayment).toBe(formatUsd(ok.response.scenarios.with_payment.projected_eod_balance_usd[0]!))
    expect(forecastTotal(okResult)).toBe('+18,36 USD')
    const cashflowOnly = buildForecastRows(noBalanceResult)
    expect(cashflowOnly).toHaveLength(7)
    expect(cashflowOnly.every((row) => row.withPayment === null && row.noPayment === null)).toBe(true)
    expect(buildForecastRows(shortResult)).toEqual([])
  })

  it('states the limitations flagged by the engine', () => {
    expect(buildCaveats(okResult)).toEqual([])
    expect(buildCaveats(artifactResult)).toEqual([
      'Mô hình đã dùng dữ liệu sau ngày D khi huấn luyện hoặc chọn mô hình.',
      'Kho sai số dùng để mô phỏng có dữ liệu sau ngày D.',
    ])
    expect(buildCaveats(normalizePaymentRisk(okCaller.response))).toEqual([])
  })

  it('explains API failures', () => {
    expect(
      describeFailure({
        kind: 'http',
        status: 400,
        message: 'Request validation failed',
        details: [{ field: 'payment_amount', message: 'Input should be greater than or equal to 0' }],
      }),
    ).toBe('Yêu cầu không hợp lệ: Số tiền: Input should be greater than or equal to 0')
    expect(
      describeFailure({ kind: 'http', status: 400, message: 'as_of_date is after the last observed day', details: [] }),
    ).toBe('Yêu cầu không hợp lệ: as_of_date is after the last observed day')
    expect(describeFailure({ kind: 'http', status: 503, message: 'x', details: [] })).toContain('mã 503')
    expect(describeFailure({ kind: 'network', message: 'x', details: [] })).toContain('Không kết nối được')
    expect(describeFailure({ kind: 'timeout', message: 'x', details: [] })).toContain('không phản hồi kịp')
  })
})
