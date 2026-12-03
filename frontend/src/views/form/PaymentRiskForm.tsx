import { Loader2, PlayCircle } from 'lucide-react'
import { useEffect, useRef, type InputHTMLAttributes, type RefObject } from 'react'
import type { DemoScenario, FieldErrors, FormField, PaymentRiskForm as FormValues } from '../../models/types'

interface PaymentRiskFormProps {
  form: FormValues
  fieldErrors: FieldErrors
  maxDate: string | null
  scenarios: readonly DemoScenario[]
  isSubmitting: boolean
  needsBalance: boolean
  balanceFocusRequest: number
  onFieldChange: (field: FormField, value: string) => void
  onSubmit: () => void
  onScenario: (id: string) => void
}

interface FieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'onChange' | 'value'> {
  name: FormField
  label: string
  hint?: string
  error?: string
  highlight?: boolean
  value: string
  inputRef?: RefObject<HTMLInputElement | null>
  onValue: (field: FormField, value: string) => void
}

function Field({ name, label, hint, error, highlight, value, inputRef, onValue, ...input }: FieldProps) {
  const id = `field-${name}`
  const describedBy = [hint ? `${id}-hint` : null, error ? `${id}-error` : null]
    .filter(Boolean)
    .join(' ')
  const border = error
    ? 'border-danger focus:ring-danger/30'
    : highlight
      ? 'border-amber-400 ring-2 ring-amber-200 focus:ring-amber-300'
      : 'border-slate-300 focus:border-primary focus:ring-primary/20'
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium text-slate-700">
        {label}
      </label>
      <input
        {...input}
        id={id}
        ref={inputRef}
        name={name}
        value={value}
        onChange={(event) => onValue(name, event.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy || undefined}
        className={`mt-1 block w-full rounded-lg border bg-white px-3 py-2 text-sm tabular-nums shadow-xs outline-none transition focus:ring-4 ${border}`}
      />
      {hint && (
        <p id={`${id}-hint`} className={`mt-1 text-xs ${highlight ? 'font-medium text-amber-700' : 'text-slate-500'}`}>
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} data-testid={`field-error-${name}`} className="mt-1 text-xs text-danger">
          {error}
        </p>
      )}
    </div>
  )
}

export function PaymentRiskForm(props: PaymentRiskFormProps) {
  const { form, fieldErrors, maxDate, scenarios, isSubmitting, needsBalance } = props
  const balanceRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (props.balanceFocusRequest === 0) return
    balanceRef.current?.focus()
    balanceRef.current?.scrollIntoView?.({ block: 'center', behavior: 'smooth' })
  }, [props.balanceFocusRequest])

  return (
    <section aria-label="Thông tin khoản chi" className="space-y-4 lg:sticky lg:top-6 lg:self-start">
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-900">Kịch bản mẫu</h2>
        <p className="mt-0.5 text-xs text-slate-500">Điền sẵn và đánh giá ngay với ngày dữ liệu mới nhất.</p>
        <div className="mt-3 grid gap-2">
          {scenarios.map((scenario) => (
            <button
              key={scenario.id}
              type="button"
              data-testid={`scenario-${scenario.id}`}
              disabled={isSubmitting}
              onClick={() => props.onScenario(scenario.id)}
              className="group flex items-start gap-2 rounded-xl border border-slate-200 px-3 py-2 text-left transition hover:border-primary/50 hover:bg-primary/5 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <PlayCircle aria-hidden size={18} className="mt-0.5 shrink-0 text-primary" />
              <span>
                <span className="block text-sm font-medium text-slate-800">{scenario.title}</span>
                <span className="block text-xs text-slate-500">{scenario.description}</span>
              </span>
            </button>
          ))}
        </div>
      </div>

      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault()
          props.onSubmit()
        }}
        className="space-y-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <h2 className="text-sm font-semibold text-slate-900">Khoản chi cần kiểm tra</h2>
        <Field
          name="accountId"
          label="Mã tài khoản"
          placeholder="A00000181"
          autoComplete="off"
          spellCheck={false}
          value={form.accountId}
          error={fieldErrors.accountId}
          onValue={props.onFieldChange}
        />
        <Field
          name="asOfDate"
          label="Ngày quyết định (D)"
          type="date"
          max={maxDate ?? undefined}
          hint="Khoản chi được trừ ngay sau khi ngày D kết thúc."
          value={form.asOfDate}
          error={fieldErrors.asOfDate}
          onValue={props.onFieldChange}
        />
        <Field
          name="paymentAmount"
          label="Số tiền định chi (USD)"
          type="number"
          inputMode="decimal"
          min={0}
          step="0.01"
          placeholder="500"
          hint="Khoản chi mới, chưa nằm trong các khoản định kỳ đã có."
          value={form.paymentAmount}
          error={fieldErrors.paymentAmount}
          onValue={props.onFieldChange}
        />
        <Field
          name="currentBalance"
          label="Số dư hiện tại (USD, tùy chọn)"
          type="number"
          inputMode="decimal"
          step="0.01"
          placeholder="Để trống: dùng số dư đã đối soát"
          hint={
            needsBalance
              ? 'Tài khoản này cần số dư bạn xác nhận để tính rủi ro.'
              : 'Số dư cuối ngày D. Để trống để dùng số dư đã đối soát trong dữ liệu (nếu có).'
          }
          highlight={needsBalance}
          inputRef={balanceRef}
          value={form.currentBalance}
          error={fieldErrors.currentBalance}
          onValue={props.onFieldChange}
        />
        <button
          type="submit"
          data-testid="submit-btn"
          disabled={isSubmitting}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-primary-hover focus:outline-none focus:ring-4 focus:ring-primary/30 disabled:cursor-wait disabled:opacity-70"
        >
          {isSubmitting && <Loader2 aria-hidden size={16} className="animate-spin" />}
          {isSubmitting ? 'Đang đánh giá…' : 'Đánh giá rủi ro'}
        </button>
      </form>
    </section>
  )
}
