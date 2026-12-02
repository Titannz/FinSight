/** API location and timeout, read from Vite env variables at build time (see .env.example). */

export interface ApiConfig {
  /** Origin of the API without a trailing slash; empty means the UI's own origin. */
  baseUrl: string
  timeoutMs: number
}

export const DEFAULT_TIMEOUT_MS = 15_000

export function resolveApiConfig(env: Record<string, unknown>): ApiConfig {
  const rawUrl = typeof env.VITE_API_BASE_URL === 'string' ? env.VITE_API_BASE_URL.trim() : ''
  const timeout = Number(env.VITE_API_TIMEOUT_MS)
  return {
    baseUrl: rawUrl.replace(/\/+$/, ''),
    timeoutMs: Number.isFinite(timeout) && timeout > 0 ? timeout : DEFAULT_TIMEOUT_MS,
  }
}

export const apiConfig: ApiConfig = resolveApiConfig(import.meta.env)
