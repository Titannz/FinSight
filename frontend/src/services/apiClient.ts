/** `fetch` wrapper: JSON in and out, timeout, and one error type for every failure. */

import type { ApiErrorDetail, ApiFailure, ApiFailureKind } from '../models/types'
import type { ApiConfig } from './apiConfig'

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>

export class ApiError extends Error implements ApiFailure {
  readonly kind: ApiFailureKind
  readonly status?: number
  readonly code?: string
  readonly details: ApiErrorDetail[]

  constructor(
    kind: ApiFailureKind,
    message: string,
    extra: { status?: number; code?: string; details?: ApiErrorDetail[]; cause?: unknown } = {},
  ) {
    super(message, { cause: extra.cause })
    this.name = 'ApiError'
    this.kind = kind
    this.status = extra.status
    this.code = extra.code
    this.details = extra.details ?? []
  }
}

export function isApiError(value: unknown): value is ApiError {
  return value instanceof ApiError
}

export interface RequestOptions {
  method?: 'GET' | 'POST'
  body?: unknown
  signal?: AbortSignal
}

function errorBody(payload: unknown): { code?: string; message?: string; details: ApiErrorDetail[] } {
  if (typeof payload !== 'object' || payload === null || !('error' in payload)) return { details: [] }
  const error = (payload as { error: unknown }).error
  if (typeof error !== 'object' || error === null) return { details: [] }
  const { code, message, details } = error as Record<string, unknown>
  return {
    code: typeof code === 'string' ? code : undefined,
    message: typeof message === 'string' ? message : undefined,
    details: Array.isArray(details)
      ? details
          .filter((d): d is Record<string, unknown> => typeof d === 'object' && d !== null)
          .map((d) => ({
            field: typeof d.field === 'string' ? d.field : null,
            message: typeof d.message === 'string' ? d.message : 'invalid value',
          }))
      : [],
  }
}

/** Calls `config.baseUrl + path` and returns the parsed JSON body of a 2xx response. */
export async function requestJson(
  config: ApiConfig,
  path: string,
  options: RequestOptions = {},
  fetchImpl: FetchLike = (input, init) => globalThis.fetch(input, init),
): Promise<unknown> {
  const controller = new AbortController()
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, config.timeoutMs)
  const forwardAbort = () => controller.abort()
  if (options.signal?.aborted) controller.abort()
  options.signal?.addEventListener('abort', forwardAbort, { once: true })

  const failure = (cause: unknown): ApiError => {
    if (timedOut) return new ApiError('timeout', `No response within ${config.timeoutMs} ms`, { cause })
    if (options.signal?.aborted) return new ApiError('aborted', 'Request aborted', { cause })
    return new ApiError('network', 'Network error', { cause })
  }

  try {
    let response: Response
    let text: string
    try {
      response = await fetchImpl(`${config.baseUrl}${path}`, {
        method: options.method ?? 'GET',
        headers:
          options.body === undefined
            ? { Accept: 'application/json' }
            : { Accept: 'application/json', 'Content-Type': 'application/json' },
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
        signal: controller.signal,
      })
      text = await response.text()
    } catch (cause) {
      throw failure(cause)
    }

    let payload: unknown
    let parsed = true
    try {
      payload = text === '' ? null : JSON.parse(text)
    } catch {
      parsed = false
    }
    if (!response.ok) {
      const body = parsed ? errorBody(payload) : { details: [] }
      throw new ApiError('http', body.message ?? `HTTP ${response.status}`, {
        status: response.status,
        code: body.code,
        details: body.details,
      })
    }
    if (!parsed) throw new ApiError('invalid_response', 'response body is not JSON')
    return payload
  } finally {
    clearTimeout(timer)
    options.signal?.removeEventListener('abort', forwardAbort)
  }
}
