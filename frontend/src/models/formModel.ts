/** Form state, demo scenarios and client-side validation of a payment-risk request. */

import { formatDate, isCalendarDay } from './formatters'
import type { DemoScenario, FieldErrors, PaymentRiskForm, PaymentRiskRequestDto } from './types'

/** Same bounds as the API (services/api/finsight_api/schemas.py). */
export const MAX_ABS_USD = 1e12
export const MAX_ACCOUNT_ID_LENGTH = 64
/** J-5 demo day (docs/team-tasks.md); replaced by `data_end_date` from GET /v1/meta. */
export const DEMO_AS_OF_DATE = '2026-11-29'

export const EMPTY_FORM: PaymentRiskForm = {
  accountId: '',
  asOfDate: '',
  paymentAmount: '',
  currentBalance: '',
}

/** The three cases of scripts/demo_payment_risk.py, one per data status. */
export const DEMO_SCENARIOS: readonly DemoScenario[] = [
  {
    id: 'j5',
    title: 'Kịch bản J-5',
    description: 'A00000181 chi 500 USD, số dư lấy từ dữ liệu',
    accountId: 'A00000181',
    paymentAmount: '500',
    currentBalance: '',
  },
  {
    id: 'short-history',
    title: 'Thiếu lịch sử',
    description: 'A00001058 mới có 2 ngày giao dịch',
    accountId: 'A00001058',
    paymentAmount: '500',
    currentBalance: '',
  },
  {
    id: 'needs-balance',
    title: 'Cần nhập số dư',
    description: 'A00000001 có số dư không đối soát được',
    accountId: 'A00000001',
    paymentAmount: '500',
    currentBalance: '',
  },
]

export function scenarioForm(scenario: DemoScenario, asOfDate: string): PaymentRiskForm {
  return {
    accountId: scenario.accountId,
    asOfDate,
    paymentAmount: scenario.paymentAmount,
    currentBalance: scenario.currentBalance,
  }
}

const DECIMAL = /^-?\d+(\.\d+)?$/

/** Parses `500`, `120.5` or `120,5`; returns NaN for anything else (hex, exponents, text). */
export function parseDecimal(text: string): number {
  const normalized = text.trim().replace(',', '.')
  return DECIMAL.test(normalized) ? Number(normalized) : Number.NaN
}

export interface FormValidation {
  request: PaymentRiskRequestDto | null
  errors: FieldErrors
}

/** Checks the form; `maxDate` is the last observed day when known. */
export function validateForm(form: PaymentRiskForm, maxDate: string | null): FormValidation {
  const errors: FieldErrors = {}

  const accountId = form.accountId.trim()
  if (!accountId) errors.accountId = 'Nhập mã tài khoản.'
  else if (accountId.length > MAX_ACCOUNT_ID_LENGTH)
    errors.accountId = `Mã tài khoản tối đa ${MAX_ACCOUNT_ID_LENGTH} ký tự.`

  const asOfDate = form.asOfDate.trim()
  if (!asOfDate) errors.asOfDate = 'Chọn ngày quyết định D.'
  else if (!isCalendarDay(asOfDate)) errors.asOfDate = 'Ngày không hợp lệ.'
  else if (maxDate && asOfDate > maxDate)
    errors.asOfDate = `Dữ liệu chỉ có đến ${formatDate(maxDate)}.`

  const amount = parseDecimal(form.paymentAmount)
  if (!form.paymentAmount.trim()) errors.paymentAmount = 'Nhập số tiền định chi.'
  else if (Number.isNaN(amount)) errors.paymentAmount = 'Số tiền phải là một số, ví dụ 500.'
  else if (amount < 0) errors.paymentAmount = 'Số tiền không được âm.'
  else if (amount > MAX_ABS_USD) errors.paymentAmount = 'Số tiền quá lớn.'

  const hasBalance = form.currentBalance.trim() !== ''
  const balance = hasBalance ? parseDecimal(form.currentBalance) : null
  if (balance !== null && Number.isNaN(balance))
    errors.currentBalance = 'Số dư phải là một số, ví dụ 1000 hoặc -50.'
  else if (balance !== null && Math.abs(balance) > MAX_ABS_USD)
    errors.currentBalance = 'Số dư quá lớn.'

  if (Object.keys(errors).length > 0) return { request: null, errors }
  const request: PaymentRiskRequestDto = {
    account_id: accountId,
    as_of_date: asOfDate,
    payment_amount: amount,
  }
  if (balance !== null) request.current_balance = balance
  return { request, errors }
}
