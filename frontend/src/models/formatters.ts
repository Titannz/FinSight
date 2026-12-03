/** Vietnamese display formats for money (USD), probabilities and calendar days. */

const MINUS = '\u2212'
const money = new Intl.NumberFormat('vi-VN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const upToOneDecimal = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 })
const wholeNumber = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 0 })
const WEEKDAYS = ['Chủ nhật', 'Thứ hai', 'Thứ ba', 'Thứ tư', 'Thứ năm', 'Thứ sáu', 'Thứ bảy']
const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})$/

function withSign(value: number, text: string, showPlus: boolean): string {
  if (value < 0) return `${MINUS}${text}`
  return showPlus && value > 0 ? `+${text}` : text
}

function cents(value: number): number {
  return Math.round(value * 100) / 100
}

/** `1284.81` -> `1.284,81 USD`; negative values use a true minus sign. */
export function formatUsd(value: number): string {
  const rounded = cents(value)
  return `${withSign(rounded, money.format(Math.abs(rounded)), false)} USD`
}

/** Like `formatUsd` but with `+` for positive amounts (cashflows). */
export function formatSignedUsd(value: number): string {
  const rounded = cents(value)
  return `${withSign(rounded, money.format(Math.abs(rounded)), true)} USD`
}

/** Axis ticks: whole USD with thousands separators. */
export function formatAxisUsd(value: number): string {
  const rounded = Math.round(value)
  return withSign(rounded, wholeNumber.format(Math.abs(rounded)), false)
}

/** Share in [0, 1] -> `6,3%`; a non-zero share below 0.05% shows as `<0,1%`. */
export function formatProbability(share: number): string {
  if (share > 0 && share < 0.0005) return `<${upToOneDecimal.format(0.1)}%`
  return `${upToOneDecimal.format(Math.round(share * 1000) / 10)}%`
}

/** Percentage points -> `+6,3 điểm %`. */
export function formatPercentagePoints(pp: number): string {
  const rounded = Math.round(pp * 10) / 10
  return `${withSign(rounded, upToOneDecimal.format(Math.abs(rounded)), true)} điểm %`
}

function parseDay(iso: string): [number, number, number] | null {
  const match = ISO_DAY.exec(iso)
  if (!match) return null
  return [Number(match[1]), Number(match[2]), Number(match[3])]
}

/** `2026-11-29` -> `29/11/2026` (other strings are returned unchanged). */
export function formatDate(iso: string): string {
  const day = parseDay(iso)
  if (!day) return iso
  const [y, m, d] = day
  return `${String(d).padStart(2, '0')}/${String(m).padStart(2, '0')}/${y}`
}

/** `2026-11-29` -> `29/11`. */
export function formatShortDate(iso: string): string {
  return formatDate(iso).slice(0, 5)
}

/** `2026-11-29` -> `Chủ nhật`. */
export function weekdayName(iso: string): string {
  const day = parseDay(iso)
  if (!day) return ''
  const [y, m, d] = day
  return WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()] ?? ''
}

/** `true` when `iso` is a real calendar day written as YYYY-MM-DD. */
export function isCalendarDay(iso: string): boolean {
  const day = parseDay(iso)
  if (!day) return false
  const [y, m, d] = day
  const date = new Date(Date.UTC(y, m - 1, d))
  return date.getUTCFullYear() === y && date.getUTCMonth() === m - 1 && date.getUTCDate() === d
}
