/** Calls of the payment-risk API used by the controller. */

import type { EngineInfo, PaymentRiskRequestDto, RiskAssessment } from '../models/types'
import { requestJson, type FetchLike } from './apiClient'
import { apiConfig, type ApiConfig } from './apiConfig'
import { normalizeEngineInfo, normalizePaymentRisk } from './responseNormalizer'

export interface PaymentRiskService {
  /** GET /v1/meta: contract version and last observed day. */
  getEngineInfo(signal?: AbortSignal): Promise<EngineInfo>
  /** POST /v1/payment-risk. */
  assess(request: PaymentRiskRequestDto, signal?: AbortSignal): Promise<RiskAssessment>
}

export function createPaymentRiskService(
  config: ApiConfig = apiConfig,
  fetchImpl?: FetchLike,
): PaymentRiskService {
  return {
    async getEngineInfo(signal) {
      return normalizeEngineInfo(await requestJson(config, '/v1/meta', { signal }, fetchImpl))
    },
    async assess(request, signal) {
      const body = await requestJson(
        config,
        '/v1/payment-risk',
        { method: 'POST', body: request, signal },
        fetchImpl,
      )
      return normalizePaymentRisk(body)
    },
  }
}

export const paymentRiskService: PaymentRiskService = createPaymentRiskService()
