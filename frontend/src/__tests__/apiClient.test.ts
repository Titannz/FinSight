import { describe, expect, it, vi } from 'vitest'
import { ApiError, requestJson, type FetchLike } from '../services/apiClient'
import { DEFAULT_TIMEOUT_MS, resolveApiConfig } from '../services/apiConfig'
import { createPaymentRiskService } from '../services/paymentRiskService'
import ok from './fixtures/payment_risk_ok.json'

const config = { baseUrl: 'http://api.test', timeoutMs: 1000 }

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise
  } catch (error) {
    expect(error).toBeInstanceOf(ApiError)
    return error as ApiError
  }
  throw new Error('expected the request to fail')
}

/** A fetch that never answers but honours the abort signal, like a hung server. */
const hanging: FetchLike = (_input, init) =>
  new Promise((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
  })

describe('requestJson', () => {
  it('posts JSON to baseUrl + path and returns the parsed body', async () => {
    const fetchImpl = vi.fn<FetchLike>(async () => json({ ok: true }))
    await expect(
      requestJson(config, '/v1/payment-risk', { method: 'POST', body: { a: 1 } }, fetchImpl),
    ).resolves.toEqual({ ok: true })
    const [url, init] = fetchImpl.mock.calls[0]!
    expect(url).toBe('http://api.test/v1/payment-risk')
    expect(init?.method).toBe('POST')
    expect(init?.body).toBe('{"a":1}')
    expect(init?.headers).toMatchObject({ 'Content-Type': 'application/json' })
  })

  it('keeps the API error body of a 400', async () => {
    const body = {
      error: {
        code: 'invalid_request',
        message: 'Request validation failed',
        details: [{ field: 'payment_amount', message: 'Input should be a finite number' }],
      },
    }
    const error = await failure(requestJson(config, '/x', {}, async () => json(body, 400)))
    expect(error).toMatchObject({
      kind: 'http',
      status: 400,
      code: 'invalid_request',
      message: 'Request validation failed',
      details: [{ field: 'payment_amount', message: 'Input should be a finite number' }],
    })
  })

  it('reports a 5xx without a JSON body', async () => {
    const error = await failure(
      requestJson(config, '/x', {}, async () => new Response('Bad Gateway', { status: 502 })),
    )
    expect(error).toMatchObject({ kind: 'http', status: 502, message: 'HTTP 502' })
  })

  it('reports network failures', async () => {
    const error = await failure(
      requestJson(config, '/x', {}, async () => {
        throw new TypeError('Failed to fetch')
      }),
    )
    expect(error.kind).toBe('network')
  })

  it('times out a request that never answers', async () => {
    const error = await failure(requestJson({ ...config, timeoutMs: 20 }, '/x', {}, hanging))
    expect(error.kind).toBe('timeout')
  })

  it('reports an abort by the caller separately from a timeout', async () => {
    const controller = new AbortController()
    const pending = requestJson(config, '/x', { signal: controller.signal }, hanging)
    controller.abort()
    expect((await failure(pending)).kind).toBe('aborted')
  })

  it('rejects a 200 whose body is not JSON', async () => {
    const error = await failure(
      requestJson(config, '/x', {}, async () => new Response('<html>', { status: 200 })),
    )
    expect(error.kind).toBe('invalid_response')
  })
})

describe('paymentRiskService', () => {
  it('posts the request and normalizes the response', async () => {
    const fetchImpl = vi.fn<FetchLike>(async () => json(ok.response))
    const service = createPaymentRiskService(config, fetchImpl)
    const result = await service.assess(ok.request)
    expect(result.status).toBe('ok')
    expect(result.scenarios?.withPayment.balanceAfterDecisionUsd).toBe(784.81)
    expect(JSON.parse(String(fetchImpl.mock.calls[0]![1]?.body))).toEqual(ok.request)
  })

  it('reads the engine info', async () => {
    const service = createPaymentRiskService(config, async () =>
      json({
        contract_version: '0.2-proposed',
        currency: 'USD',
        data_end_date: '2026-11-29',
        default_method: 'xgboost',
        methods: ['xgboost'],
        horizon_days: 7,
      }),
    )
    expect((await service.getEngineInfo()).dataEndDate).toBe('2026-11-29')
  })
})

describe('resolveApiConfig', () => {
  it('trims trailing slashes and falls back to the default timeout', () => {
    expect(resolveApiConfig({ VITE_API_BASE_URL: ' https://api.example.com/ ' })).toEqual({
      baseUrl: 'https://api.example.com',
      timeoutMs: DEFAULT_TIMEOUT_MS,
    })
    expect(resolveApiConfig({ VITE_API_TIMEOUT_MS: '5000' })).toEqual({ baseUrl: '', timeoutMs: 5000 })
    expect(resolveApiConfig({ VITE_API_TIMEOUT_MS: '-1' }).timeoutMs).toBe(DEFAULT_TIMEOUT_MS)
  })
})
