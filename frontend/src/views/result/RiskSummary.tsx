import { ArrowRight, TrendingDown, TrendingUp } from 'lucide-react'
import type { RiskSummary as Summary } from '../../models/riskViewModel'

const INCREASE_STYLES = {
  up: 'bg-danger/10 text-danger',
  flat: 'bg-slate-100 text-slate-600',
  down: 'bg-success/10 text-success',
} as const

export function RiskSummary({ summary }: { summary: Summary }) {
  const TrendIcon = summary.increaseDirection === 'down' ? TrendingDown : TrendingUp
  return (
    <div data-testid="risk-summary" className="space-y-2">
      <div className="grid gap-3 md:grid-cols-3">
        <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-xs font-medium uppercase tracking-wide text-slate-500">
            Khả năng có ngày số dư âm (7 ngày)
          </h3>
          <div className="mt-3 flex items-end gap-3">
            <div>
              <p className="text-xs text-slate-500">Không chi</p>
              <p data-testid="prob-no-payment" className="text-xl font-semibold tabular-nums text-slate-700">
                {summary.probNoPayment}
              </p>
            </div>
            <ArrowRight aria-hidden size={18} className="mb-1.5 text-slate-400" />
            <div>
              <p className="text-xs text-slate-500">Nếu chi</p>
              <p data-testid="prob-with-payment" className="text-2xl font-bold tabular-nums text-primary">
                {summary.probWithPayment}
              </p>
            </div>
          </div>
          <p
            data-testid="risk-increase"
            className={`mt-3 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold ${
              INCREASE_STYLES[summary.increaseDirection]
            }`}
          >
            {summary.increaseDirection !== 'flat' && <TrendIcon aria-hidden size={13} />}
            {summary.increase}
          </p>
        </article>

        <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-xs font-medium uppercase tracking-wide text-slate-500">Số dư ngay sau khi chi</h3>
          <p
            data-testid="balance-after-payment"
            className={`mt-3 text-2xl font-bold tabular-nums ${summary.negativeAfterPayment ? 'text-danger' : 'text-slate-800'}`}
          >
            {summary.balanceAfterPayment}
          </p>
          {summary.negativeAfterPayment ? (
            <p className="mt-2 text-xs font-semibold text-danger">Âm ngay sau khi chi</p>
          ) : (
            <p className="mt-2 text-xs text-slate-500">
              {summary.projectedNegativeWithPayment
                ? 'Đường dự báo điểm có ngày xuống dưới 0 USD.'
                : 'Đường dự báo điểm không có ngày nào dưới 0 USD.'}
            </p>
          )}
        </article>

        <article className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-xs font-medium uppercase tracking-wide text-slate-500">
            Số dư thấp nhất 7 ngày (P05)
          </h3>
          <dl data-testid="min-balance-p05" className="mt-3 space-y-1 text-sm tabular-nums">
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Không chi</dt>
              <dd className="font-medium text-slate-700">{summary.minP05NoPayment}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-slate-500">Nếu chi</dt>
              <dd className={`font-semibold ${summary.minP05WithPaymentNegative ? 'text-danger' : 'text-slate-800'}`}>
                {summary.minP05WithPayment}
              </dd>
            </div>
          </dl>
          <p className="mt-2 text-xs text-slate-500">5% kịch bản xấu nhất xuống thấp hơn mức này.</p>
        </article>
      </div>
      <p className="text-xs text-slate-500">{summary.simulationNote}</p>
    </div>
  )
}
