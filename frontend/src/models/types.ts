/**
 * Types of the payment-risk UI.
 *
 * `*Dto` types mirror the API JSON (snake_case, contract 0.2-proposed, see
 * services/api/finsight_api/schemas.py). The rest of the app uses the camelCase domain types
 * produced by services/responseNormalizer.ts.
 */

export const RISK_STATUSES = [
  'ok',
  'insufficient_history',
  'balance_unavailable',
  'artifact_unavailable',
] as const
export type RiskStatus = (typeof RISK_STATUSES)[number]

export type BalanceSource = 'caller' | 'dataset_reconciled_eod'

// ---------------------------------------------------------------- API DTO

export interface PaymentRiskRequestDto {
  account_id: string
  as_of_date: string
  payment_amount: number
  current_balance?: number
}

export interface EngineInfoDto {
  contract_version: string
  currency: string
  data_end_date: string
  default_method: string
  methods: string[]
  horizon_days: number
}

export interface ApiErrorDetail {
  field: string | null
  message: string
}

// ---------------------------------------------------------------- domain

export interface Reason {
  code: string
  message: string
}

export interface Forecast {
  method: string
  dailyNetCashflowUsd: number[] | null
  total7dNetCashflowUsd: number | null
  observedHistoryDays: number
  requiredHistoryDays: number
}

export interface OpeningBalance {
  valueUsd: number | null
  source: BalanceSource | null
  negative: boolean | null
}

export interface Scenario {
  balanceAfterDecisionUsd: number
  negativeImmediatelyAfterDecision: boolean
  projectedEodBalanceUsd: number[]
  projectedAnyEodNegative: boolean
  probAnyEodNegative7d: number
  eodBalanceP05Usd: number[]
  eodBalanceP50Usd: number[]
  eodBalanceP95Usd: number[]
  minEodBalance7dP05Usd: number
  minEodBalance7dP50Usd: number
  minEodBalance7dP95Usd: number
}

export interface Simulation {
  nSimulations: number
  seed: number
  residualPoolStart: string
  residualPoolEnd: string
}

export interface EvaluationFlags {
  horizonValidated: boolean
  asOfWeekdayEvaluated: boolean
  forecastOutOfSample: boolean
  riskResidualsPrecedeAsOf: boolean
}

export interface RiskAssessment {
  contractVersion: string
  status: RiskStatus
  reasons: Reason[]
  accountId: string
  currency: string
  asOfDate: string
  forecastDates: string[]
  paymentAmountUsd: number
  forecast: Forecast | null
  openingBalance: OpeningBalance
  scenarios: { noPayment: Scenario; withPayment: Scenario } | null
  riskIncreasePp: number | null
  simulation: Simulation | null
  flags: EvaluationFlags
}

export interface EngineInfo {
  contractVersion: string
  currency: string
  dataEndDate: string
  defaultMethod: string
  methods: string[]
  horizonDays: number
}

export type ApiFailureKind = 'network' | 'timeout' | 'http' | 'invalid_response' | 'aborted'

/** What the UI needs to explain a failed call (implemented by services/apiClient ApiError). */
export interface ApiFailure {
  kind: ApiFailureKind
  message: string
  status?: number
  details: ApiErrorDetail[]
}

// ---------------------------------------------------------------- form

export interface PaymentRiskForm {
  accountId: string
  asOfDate: string
  paymentAmount: string
  currentBalance: string
}

export type FormField = keyof PaymentRiskForm
export type FieldErrors = Partial<Record<FormField, string>>

export interface DemoScenario {
  id: string
  title: string
  description: string
  accountId: string
  paymentAmount: string
  currentBalance: string
}
