/**
 * Controller of the payment-risk screen: form state, API calls and derived view data.
 * No JSX here; views receive plain values and callbacks.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  DEMO_AS_OF_DATE,
  DEMO_SCENARIOS,
  EMPTY_FORM,
  scenarioForm,
  validateForm,
} from '../models/formModel'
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
import type {
  ApiFailure,
  EngineInfo,
  FieldErrors,
  FormField,
  PaymentRiskForm,
  RiskAssessment,
} from '../models/types'
import { isApiError } from '../services/apiClient'
import { paymentRiskService, type PaymentRiskService } from '../services/paymentRiskService'

export type EngineState =
  | { status: 'loading' }
  | { status: 'ready'; info: EngineInfo }
  | { status: 'error'; error: string }

type ResultState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'success'; assessment: RiskAssessment }
  | { status: 'error'; error: string }

function toFailure(error: unknown): ApiFailure {
  if (isApiError(error)) return error
  const message = error instanceof Error ? error.message : String(error)
  return { kind: 'invalid_response', message, details: [] }
}

function buildView(assessment: RiskAssessment) {
  return {
    assessment,
    notice: buildStatusNotice(assessment),
    request: describeRequest(assessment),
    openingBalance: describeOpeningBalance(assessment),
    summary: buildRiskSummary(assessment),
    chart: buildBalanceChart(assessment),
    rows: buildForecastRows(assessment),
    total: forecastTotal(assessment),
    caveats: buildCaveats(assessment),
  }
}

export type ResultView = ReturnType<typeof buildView>

export function usePaymentRiskController(service: PaymentRiskService = paymentRiskService) {
  const [form, setForm] = useState<PaymentRiskForm>(EMPTY_FORM)
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({})
  const [engine, setEngine] = useState<EngineState>({ status: 'loading' })
  const [engineAttempt, setEngineAttempt] = useState(0)
  const [result, setResult] = useState<ResultState>({ status: 'idle' })
  const [balanceFocusRequest, setBalanceFocusRequest] = useState(0)
  const inFlight = useRef<AbortController | null>(null)

  const engineInfo = engine.status === 'ready' ? engine.info : null
  const maxDate = engineInfo?.dataEndDate ?? null

  useEffect(() => {
    const controller = new AbortController()
    service.getEngineInfo(controller.signal).then(
      (info) => {
        setEngine({ status: 'ready', info })
        setForm((current) => (current.asOfDate ? current : { ...current, asOfDate: info.dataEndDate }))
      },
      (error: unknown) => {
        if (!controller.signal.aborted)
          setEngine({ status: 'error', error: describeFailure(toFailure(error)) })
      },
    )
    return () => controller.abort()
  }, [service, engineAttempt])

  useEffect(() => {
    const requests = inFlight
    return () => requests.current?.abort()
  }, [])

  const run = useCallback(
    (values: PaymentRiskForm) => {
      const { request, errors } = validateForm(values, maxDate)
      setFieldErrors(errors)
      if (!request) return
      inFlight.current?.abort()
      const controller = new AbortController()
      inFlight.current = controller
      setResult({ status: 'loading' })
      service.assess(request, controller.signal).then(
        (assessment) => {
          if (inFlight.current !== controller) return
          inFlight.current = null
          setResult({ status: 'success', assessment })
        },
        (error: unknown) => {
          if (inFlight.current !== controller) return
          inFlight.current = null
          setResult({ status: 'error', error: describeFailure(toFailure(error)) })
        },
      )
    },
    [maxDate, service],
  )

  const updateField = useCallback((field: FormField, value: string) => {
    setForm((current) => ({ ...current, [field]: value }))
    setFieldErrors((current) => {
      if (!(field in current)) return current
      const next = { ...current }
      delete next[field]
      return next
    })
  }, [])

  const submit = useCallback(() => run(form), [form, run])

  const applyScenario = useCallback(
    (id: string) => {
      const scenario = DEMO_SCENARIOS.find((s) => s.id === id)
      if (!scenario) return
      const values = scenarioForm(scenario, maxDate ?? DEMO_AS_OF_DATE)
      setForm(values)
      run(values)
    },
    [maxDate, run],
  )

  const selectLatestDate = useCallback(() => {
    if (!maxDate) return
    const values = { ...form, asOfDate: maxDate }
    setForm(values)
    run(values)
  }, [form, maxDate, run])

  const requestBalanceInput = useCallback(() => setBalanceFocusRequest((n) => n + 1), [])

  const retryEngine = useCallback(() => {
    setEngine({ status: 'loading' })
    setEngineAttempt((n) => n + 1)
  }, [])

  const assessment = result.status === 'success' ? result.assessment : null
  const view = useMemo(() => (assessment ? buildView(assessment) : null), [assessment])

  return {
    form,
    fieldErrors,
    updateField,
    submit,
    scenarios: DEMO_SCENARIOS,
    applyScenario,
    selectLatestDate,
    engine,
    retryEngine,
    maxDate,
    resultStatus: result.status,
    isSubmitting: result.status === 'loading',
    error: result.status === 'error' ? result.error : null,
    view,
    needsBalance: assessment?.status === 'balance_unavailable' && form.currentBalance.trim() === '',
    balanceFocusRequest,
    requestBalanceInput,
  }
}

export type PaymentRiskController = ReturnType<typeof usePaymentRiskController>
