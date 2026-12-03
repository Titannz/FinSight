/**
 * Turns a `RiskAssessment` into what the views display: status notice, risk summary, chart
 * points, forecast table and caveats. Pure functions; Vietnamese copy lives here.
 */

import {
  formatDate,
  formatPercentagePoints,
  formatProbability,
  formatShortDate,
  formatSignedUsd,
  formatUsd,
  weekdayName,
} from './formatters'
import type { ApiFailure, Reason, RiskAssessment, RiskStatus } from './types'

export type NoticeTone = 'success' | 'warning'
export type NoticeAction = 'enter_balance' | 'pick_later_date' | 'check_account'

export interface StatusNotice {
  status: RiskStatus
  tone: NoticeTone
  title: string
  message: string
  action: NoticeAction | null
}

export interface RiskSummary {
  probNoPayment: string
  probWithPayment: string
  increase: string
  increaseDirection: 'up' | 'flat' | 'down'
  balanceAfterPayment: string
  negativeAfterPayment: boolean
  projectedNegativeWithPayment: boolean
  minP05NoPayment: string
  minP05WithPayment: string
  minP05WithPaymentNegative: boolean
  simulationNote: string
}

export interface BalancePoint {
  date: string
  label: string
  noPayment: number
  withPayment: number
  noPaymentBand: [number, number]
  withPaymentBand: [number, number]
}

export interface ForecastRow {
  date: string
  label: string
  netCashflow: string
  noPayment: string | null
  withPayment: string | null
  withPaymentRange: string | null
  withPaymentNegative: boolean
}

const SOURCE_LABELS: Record<string, string> = {
  caller: 'do bạn nhập',
  dataset_reconciled_eod: 'từ dữ liệu, đã đối soát',
}

const API_FIELD_LABELS: Record<string, string> = {
  account_id: 'Mã tài khoản',
  as_of_date: 'Ngày D',
  payment_amount: 'Số tiền',
  current_balance: 'Số dư',
  method: 'Phương pháp',
}

function reasonText(reason: Reason, a: RiskAssessment): string {
  const day = formatDate(a.asOfDate)
  switch (reason.code) {
    case 'insufficient_history':
      return `Tài khoản mới có ${a.forecast?.observedHistoryDays ?? 0} ngày lịch sử trước ngày dự báo đầu tiên, cần ít nhất ${a.forecast?.requiredHistoryDays ?? 28} ngày.`
    case 'no_transaction_history':
      return `Không có giao dịch nào của tài khoản này đến hết ngày ${day}. Kiểm tra lại mã tài khoản.`
    case 'balance_not_reconciled':
      return 'Số dư ghi trong dữ liệu của tài khoản này lệch với tổng các giao dịch, nên không được dùng.'
    case 'no_balance_record':
      return `Dữ liệu không có số dư của tài khoản này vào ngày ${day}.`
    case 'no_balance_table':
      return 'Máy chủ chưa nạp bảng số dư cuối ngày.'
    case 'forecast_not_available_as_of':
      return `Mô hình được huấn luyện hoặc chọn bằng dữ liệu sau ngày ${day}, nên không thể dự báo trung thực cho ngày này.`
    case 'calibration_not_available_as_of':
      return `Kho sai số dùng để mô phỏng có dữ liệu sau ngày ${day}, nên chưa tính được xác suất rủi ro.`
    default:
      return reason.message
  }
}

function reasonsText(a: RiskAssessment): string {
  return a.reasons.map((r) => reasonText(r, a)).join(' ')
}

/** Headline and explanation of the result status, with the next step for the user. */
export function buildStatusNotice(a: RiskAssessment): StatusNotice {
  const codes = a.reasons.map((r) => r.code)
  switch (a.status) {
    case 'ok': {
      const first = a.forecastDates[0] ?? a.asOfDate
      const last = a.forecastDates[a.forecastDates.length - 1] ?? a.asOfDate
      const paths = a.simulation?.nSimulations.toLocaleString('vi-VN') ?? '1.000'
      return {
        status: a.status,
        tone: 'success',
        title: 'Đủ dữ liệu để đánh giá',
        message: `Đã dự báo dòng tiền từ ${formatDate(first)} đến ${formatDate(last)} và mô phỏng ${paths} kịch bản cho cả hai phương án.`,
        action: null,
      }
    }
    case 'insufficient_history':
      return {
        status: a.status,
        tone: 'warning',
        title: 'Chưa đủ lịch sử giao dịch',
        message: `${reasonsText(a)} Chưa có dự báo và xác suất rủi ro.`,
        action: codes.includes('no_transaction_history') ? 'check_account' : null,
      }
    case 'balance_unavailable':
      return {
        status: a.status,
        tone: 'warning',
        title: 'Cần số dư hiện tại để tính rủi ro',
        message: `${reasonsText(a)} Nhập số dư cuối ngày ${formatDate(a.asOfDate)} đã xác nhận rồi bấm Đánh giá lại. Dự báo dòng tiền vẫn hiển thị bên dưới.`,
        action: 'enter_balance',
      }
    case 'artifact_unavailable': {
      const noForecast = codes.includes('forecast_not_available_as_of')
      return {
        status: a.status,
        tone: 'warning',
        title: noForecast
          ? 'Mô hình chưa dùng được cho ngày này'
          : 'Chưa tính được xác suất rủi ro cho ngày này',
        message: noForecast
          ? `${reasonsText(a)} Hãy chọn ngày D muộn hơn.`
          : `${reasonsText(a)} Dự báo dòng tiền vẫn hiển thị bên dưới. Hãy chọn ngày D muộn hơn để có xác suất.`,
        action: 'pick_later_date',
      }
    }
  }
}

/** `A00000181 · D = 29/11/2026 (Chủ nhật) · chi 500,00 USD`. */
export function describeRequest(a: RiskAssessment): string {
  return `${a.accountId} · D = ${formatDate(a.asOfDate)} (${weekdayName(a.asOfDate)}) · chi ${formatUsd(a.paymentAmountUsd)}`
}

/** `1.284,81 USD (từ dữ liệu, đã đối soát)`, or null when no balance is known. */
export function describeOpeningBalance(a: RiskAssessment): string | null {
  const { valueUsd, source } = a.openingBalance
  if (valueUsd === null) return null
  const label = source ? SOURCE_LABELS[source] ?? source : null
  return label ? `${formatUsd(valueUsd)} (${label})` : formatUsd(valueUsd)
}

/** Probabilities and balances of both scenarios; null when no risk was computed. */
export function buildRiskSummary(a: RiskAssessment): RiskSummary | null {
  if (!a.scenarios) return null
  const { noPayment, withPayment } = a.scenarios
  const pp = a.riskIncreasePp ?? 100 * (withPayment.probAnyEodNegative7d - noPayment.probAnyEodNegative7d)
  const rounded = Math.round(pp * 10) / 10
  const paths = a.simulation?.nSimulations.toLocaleString('vi-VN') ?? '1.000'
  const seed = a.simulation ? `, seed ${a.simulation.seed}` : ''
  return {
    probNoPayment: formatProbability(noPayment.probAnyEodNegative7d),
    probWithPayment: formatProbability(withPayment.probAnyEodNegative7d),
    increase: formatPercentagePoints(pp),
    increaseDirection: rounded > 0 ? 'up' : rounded < 0 ? 'down' : 'flat',
    balanceAfterPayment: formatUsd(withPayment.balanceAfterDecisionUsd),
    negativeAfterPayment: withPayment.negativeImmediatelyAfterDecision,
    projectedNegativeWithPayment: withPayment.projectedAnyEodNegative,
    minP05NoPayment: formatUsd(noPayment.minEodBalance7dP05Usd),
    minP05WithPayment: formatUsd(withPayment.minEodBalance7dP05Usd),
    minP05WithPaymentNegative: withPayment.minEodBalance7dP05Usd < 0,
    simulationNote: `Xác suất là tỷ lệ trong ${paths} kịch bản mô phỏng${seed} có ít nhất một ngày số dư cuối ngày dưới 0 USD. Đây không phải xác suất ngân hàng từ chối giao dịch.`,
  }
}

/** Day D (balance right after the decision) followed by D+1..D+7. */
export function buildBalanceChart(a: RiskAssessment): BalancePoint[] {
  if (!a.scenarios) return []
  const { noPayment: no, withPayment: paid } = a.scenarios
  const points: BalancePoint[] = [
    {
      date: a.asOfDate,
      label: `${formatShortDate(a.asOfDate)} (D)`,
      noPayment: no.balanceAfterDecisionUsd,
      withPayment: paid.balanceAfterDecisionUsd,
      noPaymentBand: [no.balanceAfterDecisionUsd, no.balanceAfterDecisionUsd],
      withPaymentBand: [paid.balanceAfterDecisionUsd, paid.balanceAfterDecisionUsd],
    },
  ]
  a.forecastDates.forEach((date, i) => {
    points.push({
      date,
      label: formatShortDate(date),
      noPayment: no.projectedEodBalanceUsd[i] ?? Number.NaN,
      withPayment: paid.projectedEodBalanceUsd[i] ?? Number.NaN,
      noPaymentBand: [no.eodBalanceP05Usd[i] ?? Number.NaN, no.eodBalanceP95Usd[i] ?? Number.NaN],
      withPaymentBand: [
        paid.eodBalanceP05Usd[i] ?? Number.NaN,
        paid.eodBalanceP95Usd[i] ?? Number.NaN,
      ],
    })
  })
  return points
}

/** One row per forecast day; balance columns only when the risk was computed. */
export function buildForecastRows(a: RiskAssessment): ForecastRow[] {
  const flows = a.forecast?.dailyNetCashflowUsd
  if (!flows) return []
  const no = a.scenarios?.noPayment
  const paid = a.scenarios?.withPayment
  return a.forecastDates.map((date, i) => {
    const low = paid?.eodBalanceP05Usd[i]
    const high = paid?.eodBalanceP95Usd[i]
    const withPayment = paid?.projectedEodBalanceUsd[i]
    return {
      date,
      label: `${formatShortDate(date)} · ${weekdayName(date)}`,
      netCashflow: formatSignedUsd(flows[i] ?? 0),
      noPayment: no ? formatUsd(no.projectedEodBalanceUsd[i] ?? 0) : null,
      withPayment: withPayment === undefined ? null : formatUsd(withPayment),
      withPaymentRange:
        low === undefined || high === undefined ? null : `${formatUsd(low)} … ${formatUsd(high)}`,
      withPaymentNegative: withPayment !== undefined && withPayment < 0,
    }
  })
}

/** `+18,36 USD`, or null without a forecast. */
export function forecastTotal(a: RiskAssessment): string | null {
  const total = a.forecast?.total7dNetCashflowUsd
  return total === null || total === undefined ? null : formatSignedUsd(total)
}

/** Limitations to state next to the result (`evaluation_flags` that are false). */
export function buildCaveats(a: RiskAssessment): string[] {
  const out: string[] = []
  if (!a.flags.asOfWeekdayEvaluated)
    out.push('Mô hình mới được chấm chính thức với ngày D là Chủ nhật; các thứ khác chỉ có số liệu chẩn đoán.')
  if (!a.flags.forecastOutOfSample)
    out.push('Mô hình đã dùng dữ liệu sau ngày D khi huấn luyện hoặc chọn mô hình.')
  if (!a.flags.riskResidualsPrecedeAsOf)
    out.push('Kho sai số dùng để mô phỏng có dữ liệu sau ngày D.')
  if (!a.flags.horizonValidated) out.push('Độ dài dự báo này chưa được kiểm định.')
  return out
}

/** User-facing explanation of a failed API call. */
export function describeFailure(failure: ApiFailure): string {
  switch (failure.kind) {
    case 'network':
      return 'Không kết nối được tới API. Kiểm tra máy chủ (services/api/start.sh) đang chạy rồi thử lại.'
    case 'timeout':
      return 'API không phản hồi kịp. Vui lòng thử lại.'
    case 'aborted':
      return 'Yêu cầu đã bị hủy.'
    case 'invalid_response':
      return `Phản hồi của API không đúng hợp đồng 0.2-proposed (${failure.message}).`
    case 'http': {
      const status = failure.status ?? 0
      if (status === 400) {
        const fields = failure.details
          .map((d) => (d.field ? `${API_FIELD_LABELS[d.field] ?? d.field}: ${d.message}` : d.message))
          .join('; ')
        return `Yêu cầu không hợp lệ: ${fields || failure.message}`
      }
      if (status >= 500) return `Máy chủ API gặp lỗi (mã ${status}). Vui lòng thử lại sau.`
      return `API trả lỗi ${status}: ${failure.message}`
    }
  }
}
